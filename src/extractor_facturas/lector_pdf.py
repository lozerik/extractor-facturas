"""Lectura del texto de un PDF con pdfplumber.

Solo funciona con PDF que tienen texto seleccionable: no hace OCR.
"""

import textwrap
from pathlib import Path

import pdfplumber


class ErrorLecturaPDF(Exception):
    """El archivo no se puede abrir o leer como PDF."""


def leer_texto(ruta: Path) -> str:
    """Devuelve el texto de todas las páginas conservando la disposición en columnas.

    Con layout=True, pdfplumber respeta la posición horizontal del texto. Así,
    dos bloques que están uno al lado del otro (emisor y cliente, por ejemplo)
    quedan separados por espacios en lugar de fundirse en una sola frase.
    """
    try:
        with pdfplumber.open(ruta) as pdf:
            paginas = [pagina.extract_text(layout=True) or "" for pagina in pdf.pages]
    except Exception as error:  # pdfminer lanza excepciones muy variadas con PDF dañados
        raise ErrorLecturaPDF(f"No se pudo leer el PDF: {error}") from error
    return "\n\n".join(_compactar(pagina) for pagina in paginas).strip()


def _compactar(texto: str) -> str:
    """Quita el margen izquierdo común, los espacios finales y las líneas en blanco repetidas."""
    lineas: list[str] = []
    for linea in textwrap.dedent(texto).splitlines():
        linea = linea.rstrip()
        if linea or (lineas and lineas[-1]):
            lineas.append(linea)
    return "\n".join(lineas).strip()
