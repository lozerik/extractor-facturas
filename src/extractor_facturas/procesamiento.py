"""Orquesta el proceso de cada PDF: leer, extraer, validar, detectar duplicados y guardar."""

import hashlib
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from . import config, db
from .extraccion import ErrorExtraccion, Extractor
from .lector_pdf import ErrorLecturaPDF, leer_texto
from .modelos import Codigo, FacturaExtraida, Incidencia
from .validacion import validar_factura

OK = "ok"
REVISAR = "revisar"


class ErrorEntrada(Exception):
    """Una de las rutas indicadas no existe o no es ni un PDF ni una carpeta."""


@dataclass
class Resultado:
    """Lo que ha pasado con un archivo en esta ejecución."""

    archivo: str
    omitida: bool = False  # ya estaba en la base de datos (mismo contenido)
    estado: str | None = None
    incidencias: list[Incidencia] = field(default_factory=list)
    factura: FacturaExtraida | None = None
    segundos: float = 0.0


def calcular_hash(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def listar_pdfs(carpeta: Path) -> list[Path]:
    return sorted(p for p in carpeta.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")


def reunir_pdfs(entradas: Iterable[Path]) -> list[Path]:
    """PDF que hay que procesar a partir de archivos y carpetas, en el orden indicado.

    De cada carpeta se toman sus PDF por orden alfabético, sin entrar en subcarpetas.
    Un archivo que aparece dos veces (suelto y dentro de su carpeta, por ejemplo) se
    procesa una sola vez. Si alguna ruta no vale, lanza ErrorEntrada antes de procesar nada.
    """
    pdfs: dict[Path, Path] = {}  # ruta absoluta -> ruta tal como se indicó
    for entrada in entradas:
        if entrada.is_dir():
            encontrados = listar_pdfs(entrada)
        elif not entrada.is_file():
            raise ErrorEntrada(f"no existe {entrada}")
        elif entrada.suffix.lower() != ".pdf":
            raise ErrorEntrada(f"{entrada} no es un archivo PDF")
        else:
            encontrados = [entrada]
        for ruta in encontrados:
            pdfs.setdefault(ruta.resolve(), ruta)
    return list(pdfs.values())


def analizar_pdf(
    ruta: Path, extractor: Extractor
) -> tuple[FacturaExtraida | None, list[Incidencia]]:
    """Lee, extrae y valida un PDF sin tocar la base de datos.

    Los problemas propios de este archivo (PDF ilegible, sin texto o respuesta
    del modelo no válida) se devuelven como incidencias. Si falla Ollama, el
    ErrorOllama se propaga porque afectaría a todas las facturas.
    """
    try:
        texto = leer_texto(ruta)
    except ErrorLecturaPDF as error:
        return None, [Incidencia(Codigo.PDF_ILEGIBLE, str(error))]
    if len("".join(texto.split())) < config.MIN_CARACTERES_TEXTO:
        mensaje = "El PDF no tiene texto seleccionable (haría falta OCR)"
        return None, [Incidencia(Codigo.PDF_SIN_TEXTO, mensaje)]
    if len(texto) > config.MAX_CARACTERES_TEXTO:
        mensaje = (
            f"El texto del PDF tiene {len(texto)} caracteres; "
            f"el máximo es {config.MAX_CARACTERES_TEXTO}"
        )
        return None, [Incidencia(Codigo.PDF_DEMASIADO_LARGO, mensaje)]
    try:
        factura = extractor.extraer(texto)
    except ErrorExtraccion as error:
        return None, [Incidencia(Codigo.EXTRACCION_FALLIDA, str(error))]
    return factura, validar_factura(factura)


def procesar_archivo(ruta: Path, session: Session, extractor: Extractor) -> Resultado:
    """Procesa un PDF y lo guarda. Si su contenido ya estaba guardado, lo omite."""
    inicio = time.perf_counter()
    huella = calcular_hash(ruta)
    if db.existe_hash(session, huella):
        return Resultado(archivo=ruta.name, omitida=True)

    factura, incidencias = analizar_pdf(ruta, extractor)
    duplicada = _buscar_duplicado(session, factura)
    if duplicada is not None:
        mensaje = (
            f"Posible duplicado de «{duplicada.archivo}» (mismo NIF emisor y número de factura)"
        )
        incidencias.append(Incidencia(Codigo.POSIBLE_DUPLICADO, mensaje))

    estado = REVISAR if incidencias else OK
    db.guardar_factura(
        session,
        hash_sha256=huella,
        archivo=ruta.name,
        estado=estado,
        motivos=[incidencia.mensaje for incidencia in incidencias],
        factura=factura,
        duplicado_de=duplicada,
    )
    session.commit()  # una transacción por factura: si algo falla después, esta queda guardada
    return Resultado(
        archivo=ruta.name,
        estado=estado,
        incidencias=incidencias,
        factura=factura,
        segundos=time.perf_counter() - inicio,
    )


def _buscar_duplicado(session: Session, factura: FacturaExtraida | None) -> db.FacturaDB | None:
    if factura is None or not factura.emisor_nif or not factura.numero_factura:
        return None
    return db.buscar_por_nif_y_numero(session, factura.emisor_nif, factura.numero_factura)
