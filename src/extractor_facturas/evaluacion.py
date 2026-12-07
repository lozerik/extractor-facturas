"""Evaluación (fase 5): acierto por campo y tiempo por factura.

Cada PDF del conjunto de referencia tiene un JSON con lo que debería extraerse
(los valores tal como están impresos, aunque sean erróneos a propósito) y el
estado que debería obtener la factura. Las facturas se procesan con una base
de datos temporal en memoria, así que la evaluación incluye la detección de
duplicados y no toca la base de datos real.
"""

import json
import re
import statistics
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session

from . import config, db
from .extraccion import Extractor
from .modelos import FacturaExtraida
from .nif import normalizar_nif
from .procesamiento import procesar_archivo

CAMPOS = (
    "numero_factura",
    "fecha",
    "emisor_nombre",
    "emisor_nif",
    "lineas_iva",
    "retencion_irpf",
    "total",
)


@dataclass
class Caso:
    pdf: Path
    descripcion: str
    esperado: FacturaExtraida
    estado_esperado: str
    motivos_esperados: list[str]


@dataclass
class ResultadoCaso:
    caso: Caso
    obtenido: FacturaExtraida | None
    estado: str
    codigos: list[str]
    segundos: float
    aciertos: dict[str, bool]

    @property
    def campos_fallados(self) -> list[str]:
        return [campo for campo, acierto in self.aciertos.items() if not acierto]

    @property
    def estado_correcto(self) -> bool:
        return self.estado == self.caso.estado_esperado

    @property
    def motivos_detectados(self) -> bool:
        return set(self.caso.motivos_esperados) <= set(self.codigos)


def cargar_casos(carpeta: Path) -> list[Caso]:
    """Lee los JSON de referencia de la carpeta, en orden alfabético."""
    casos = []
    for ruta in sorted(carpeta.glob("*.json")):
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        casos.append(
            Caso(
                pdf=carpeta / datos["archivo"],
                descripcion=datos["descripcion"],
                esperado=FacturaExtraida.model_validate(datos["esperado"]),
                estado_esperado=datos["estado_esperado"],
                motivos_esperados=list(datos["motivos_esperados"]),
            )
        )
    return casos


def evaluar(casos: list[Caso], extractor: Extractor) -> Iterator[ResultadoCaso]:
    """Procesa cada caso y lo compara con lo esperado; devuelve los resultados uno a uno."""
    motor = db.crear_motor(":memory:")
    try:
        with Session(motor) as session:
            for caso in casos:
                resultado = procesar_archivo(caso.pdf, session, extractor)
                if resultado.omitida:
                    raise ValueError(f"{caso.pdf.name} tiene el mismo contenido que otro PDF")
                yield ResultadoCaso(
                    caso=caso,
                    obtenido=resultado.factura,
                    estado=resultado.estado or "",
                    codigos=[str(incidencia.codigo) for incidencia in resultado.incidencias],
                    segundos=resultado.segundos,
                    aciertos={
                        campo: campo_correcto(campo, caso.esperado, resultado.factura)
                        for campo in CAMPOS
                    },
                )
    finally:
        motor.dispose()


def campo_correcto(campo: str, esperado: FacturaExtraida, obtenido: FacturaExtraida | None) -> bool:
    if obtenido is None:
        return False
    return _normalizar(campo, getattr(esperado, campo)) == _normalizar(
        campo, getattr(obtenido, campo)
    )


def _normalizar(campo: str, valor):
    """Forma comparable de cada campo (ver «Criterios de comparación» en el informe)."""
    if valor is None:
        return None
    if campo == "numero_factura":
        return db.clave_numero(valor)
    if campo == "emisor_nombre":
        return " ".join(re.sub(r"[.,]", "", valor).casefold().split())
    if campo == "emisor_nif":
        return normalizar_nif(valor)
    if campo == "lineas_iva":
        return sorted(
            (_ordenable(linea.base), _ordenable(linea.tipo), _ordenable(linea.cuota))
            for linea in valor
        )
    if campo == "retencion_irpf":
        return (valor.tipo, valor.importe)
    return valor  # fecha y total: igualdad exacta (Decimal("21") == Decimal("21.00"))


def _ordenable(valor: Decimal | None) -> tuple[bool, Decimal]:
    return (valor is None, valor if valor is not None else Decimal(0))


def informe_markdown(resultados: list[ResultadoCaso], modelo: str, carpeta: Path) -> str:
    """Informe reproducible en Markdown."""
    n = len(resultados)
    tiempos = [r.segundos for r in resultados] or [0.0]
    lineas = [
        "# Informe de evaluación",
        "",
        f"- Fecha: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Modelo: {modelo}",
        f"- Conjunto: {n} facturas de `{carpeta.as_posix()}`",
        f"- Parámetros: temperatura 0, num_ctx {config.NUM_CTX}, sin razonamiento (think=false)",
        f"- Comando: `uv run facturas evaluar {carpeta.as_posix()}`",
        "",
        "## Acierto por campo",
        "",
        "| Campo | Aciertos | Porcentaje |",
        "|---|---:|---:|",
    ]
    for campo in CAMPOS:
        aciertos = sum(r.aciertos[campo] for r in resultados)
        lineas.append(f"| {campo} | {aciertos}/{n} | {_pct(aciertos, n)} |")
    completas = sum(not r.campos_fallados for r in resultados)
    lineas.append(f"| **todos los campos** | {completas}/{n} | {_pct(completas, n)} |")

    estados = sum(r.estado_correcto for r in resultados)
    motivos = sum(r.motivos_detectados for r in resultados)
    lineas += [
        "",
        "## Validación",
        "",
        "| Comprobación | Aciertos | Porcentaje |",
        "|---|---:|---:|",
        f"| Estado esperado (ok / revisar) | {estados}/{n} | {_pct(estados, n)} |",
        f"| Motivos de revisión esperados detectados | {motivos}/{n} | {_pct(motivos, n)} |",
        "",
        "## Tiempo por factura",
        "",
        "Lectura del PDF + extracción + validación + guardado, con el modelo ya en memoria.",
        "",
        "| Media | Mediana | Mínimo | Máximo | Total |",
        "|---:|---:|---:|---:|---:|",
        f"| {_seg(statistics.mean(tiempos))} | {_seg(statistics.median(tiempos))} "
        f"| {_seg(min(tiempos))} | {_seg(max(tiempos))} | {_seg(sum(tiempos))} |",
        "",
        "## Detalle por factura",
        "",
        "| Archivo | Caso | Estado esperado | Estado obtenido | Motivos obtenidos "
        "| Campos con error | Tiempo |",
        "|---|---|---|---|---|---|---:|",
    ]
    for r in resultados:
        lineas.append(
            f"| {r.caso.pdf.name} | {r.caso.descripcion} | {r.caso.estado_esperado} "
            f"| {r.estado} | {', '.join(r.codigos) or '-'} "
            f"| {', '.join(r.campos_fallados) or '-'} | {_seg(r.segundos)} |"
        )

    lineas += ["", "## Errores de extracción", ""]
    errores = [
        f"- `{r.caso.pdf.name}`, {campo}: esperado `{_mostrar(campo, r.caso.esperado)}`, "
        f"obtenido `{_mostrar(campo, r.obtenido)}`"
        for r in resultados
        for campo in r.campos_fallados
    ]
    lineas += errores or ["Ninguno."]
    lineas += [
        "",
        "## Criterios de comparación",
        "",
        "- numero_factura: sin espacios y sin distinguir mayúsculas.",
        "- emisor_nombre: sin distinguir mayúsculas, sin puntos ni comas y con los espacios "
        "normalizados (las tildes sí cuentan).",
        "- emisor_nif: normalizado (sin guiones, puntos ni espacios).",
        "- lineas_iva: mismas líneas (base, tipo y cuota) en cualquier orden.",
        "- fecha, retencion_irpf y total: igualdad exacta.",
    ]
    return "\n".join(lineas) + "\n"


def _mostrar(campo: str, factura: FacturaExtraida | None) -> str:
    if factura is None:
        return "sin extracción"
    return json.dumps(factura.model_dump(mode="json")[campo], ensure_ascii=False)


def _pct(aciertos: int, total: int) -> str:
    return f"{100 * aciertos / total:.1f} %".replace(".", ",") if total else "-"


def _seg(segundos: float) -> str:
    return f"{segundos:.1f} s".replace(".", ",")
