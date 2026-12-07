"""Utilidades compartidas por los tests."""

from pathlib import Path
from types import SimpleNamespace

from reportlab.pdfgen.canvas import Canvas

from extractor_facturas.modelos import FacturaExtraida

TEXTO_RELLENO = "factura de prueba con texto suficiente para leerla"


def factura(**cambios) -> FacturaExtraida:
    """Factura correcta de ejemplo; los argumentos con nombre sustituyen campos."""
    datos = {
        "numero_factura": "F-2026-0001",
        "fecha": "2026-03-09",
        "emisor_nombre": "Suministros Ejemplo, S.L.",
        "emisor_nif": "B12345674",
        "lineas_iva": [{"base": "1000.00", "tipo": "21", "cuota": "210.00"}],
        "retencion_irpf": None,
        "total": "1210.00",
    }
    datos.update(cambios)
    return FacturaExtraida.model_validate(datos)


def crear_pdf(ruta: Path, *lineas: str) -> Path:
    """PDF de una página con texto seleccionable."""
    c = Canvas(str(ruta), invariant=True)
    y = 800
    for linea in lineas:
        c.drawString(50, y, linea)
        y -= 14
    c.showPage()
    c.save()
    return ruta


def crear_pdf_sin_texto(ruta: Path) -> Path:
    """PDF con solo un dibujo, como una factura escaneada."""
    c = Canvas(str(ruta), invariant=True)
    c.rect(100, 100, 300, 400, fill=1)
    c.showPage()
    c.save()
    return ruta


class ExtractorFalso:
    """Sustituye a ExtractorOllama: responde según la marca que aparezca en el texto."""

    modelo = "modelo-falso"

    def __init__(self, respuestas: dict[str, FacturaExtraida | Exception]):
        self.respuestas = respuestas
        self.llamadas = 0
        self.cargas = 0

    def cargar_modelo(self) -> None:
        self.cargas += 1

    def extraer(self, texto: str) -> FacturaExtraida:
        self.llamadas += 1
        for marca, respuesta in self.respuestas.items():
            if marca in texto:
                if isinstance(respuesta, Exception):
                    raise respuesta
                return respuesta
        raise AssertionError(f"Texto sin marca conocida: {texto[:60]!r}")


class ClienteOllamaFalso:
    """Imita ollama.Client: guarda las peticiones y devuelve un contenido fijo o lanza un error."""

    def __init__(self, contenido: str = "", error: Exception | None = None):
        self.contenido = contenido
        self.error = error
        self.peticiones: list[dict] = []

    def chat(self, **peticion):
        self.peticiones.append(peticion)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(message=SimpleNamespace(content=self.contenido))

    def show(self, modelo):
        detalles = SimpleNamespace(parameter_size="8.2B", quantization_level="Q4_K_M")
        return SimpleNamespace(details=detalles)
