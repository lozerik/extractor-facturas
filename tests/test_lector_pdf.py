import re

import pytest
from reportlab.pdfgen.canvas import Canvas

from extractor_facturas.lector_pdf import ErrorLecturaPDF, leer_texto

from ayudas import crear_pdf, crear_pdf_sin_texto


def test_lee_el_texto_con_simbolos(tmp_path):
    ruta = crear_pdf(tmp_path / "f.pdf", "Factura nº F-1", "Total: 1.210,00 €")
    texto = leer_texto(ruta)
    assert "Factura nº F-1" in texto
    assert "1.210,00 €" in texto


def test_conserva_las_columnas(tmp_path):
    ruta = tmp_path / "columnas.pdf"
    c = Canvas(str(ruta), invariant=True)
    c.drawString(50, 800, "Emisor: Ejemplo S.L.")
    c.drawString(350, 800, "Cliente: Otro S.L.")
    c.showPage()
    c.save()
    primera_linea = leer_texto(ruta).splitlines()[0]
    assert re.search(r"Emisor: Ejemplo S\.L\.\s{3,}Cliente: Otro S\.L\.", primera_linea)


def test_lee_todas_las_paginas(tmp_path):
    ruta = tmp_path / "dos_paginas.pdf"
    c = Canvas(str(ruta), invariant=True)
    for texto in ("Primera pagina", "Segunda pagina"):
        c.drawString(50, 800, texto)
        c.showPage()
    c.save()
    texto = leer_texto(ruta)
    assert "Primera pagina" in texto
    assert "Segunda pagina" in texto


def test_pdf_sin_texto_devuelve_cadena_vacia(tmp_path):
    assert leer_texto(crear_pdf_sin_texto(tmp_path / "escaneado.pdf")) == ""


def test_archivo_que_no_es_pdf(tmp_path):
    ruta = tmp_path / "falso.pdf"
    ruta.write_bytes(b"esto no es un PDF")
    with pytest.raises(ErrorLecturaPDF):
        leer_texto(ruta)
