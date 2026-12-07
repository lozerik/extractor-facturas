import stat
from pathlib import Path

import pytest
from openpyxl import load_workbook

from extractor_facturas import cli
from extractor_facturas.extraccion import ErrorOllama

from ayudas import TEXTO_RELLENO, ExtractorFalso, crear_pdf, factura


@pytest.fixture(autouse=True)
def en_carpeta_temporal(tmp_path, monkeypatch):
    """Por defecto, los comandos escriben facturas.db y facturas.xlsx en la carpeta actual."""
    monkeypatch.chdir(tmp_path)


def usar_extractor(monkeypatch, extractor):
    monkeypatch.setattr(cli, "ExtractorOllama", lambda modelo: extractor)


def archivos_en_excel(ruta="facturas.xlsx"):
    hoja = load_workbook(ruta)["Facturas"]
    return [fila[0] for fila in hoja.iter_rows(min_row=2, values_only=True)]


def test_procesar_varios_pdf_y_carpetas_a_la_vez_y_generar_el_excel(monkeypatch, capsys):
    Path("enero").mkdir()
    crear_pdf(Path("enero/a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    crear_pdf(Path("enero/b.pdf"), f"MARCA-B {TEXTO_RELLENO}")
    crear_pdf(Path("suelta.pdf"), f"MARCA-C {TEXTO_RELLENO}")
    usar_extractor(
        monkeypatch,
        ExtractorFalso(
            {
                "MARCA-A": factura(numero_factura="A-1"),
                "MARCA-B": factura(numero_factura="B-1"),
                "MARCA-C": factura(numero_factura="C-1"),
            }
        ),
    )

    assert cli.main(["procesar", "enero", "suelta.pdf"]) == 0

    salida = capsys.readouterr().out
    assert "Nuevas: 3 (3 ok, 0 revisar)" in salida
    assert "Excel actualizado: facturas.xlsx" in salida
    assert archivos_en_excel() == ["a.pdf", "b.pdf", "suelta.pdf"]


def test_procesar_dos_veces_no_duplica_y_el_excel_tiene_todas(monkeypatch, capsys):
    Path("pdf").mkdir()
    crear_pdf(Path("pdf/a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    extractor = ExtractorFalso(
        {"MARCA-A": factura(numero_factura="A-1"), "MARCA-B": factura(numero_factura="B-1")}
    )
    usar_extractor(monkeypatch, extractor)

    assert cli.main(["procesar", "pdf"]) == 0
    crear_pdf(Path("pdf/b.pdf"), f"MARCA-B {TEXTO_RELLENO}")  # llega una factura nueva
    assert cli.main(["procesar", "pdf"]) == 0

    salida = capsys.readouterr().out
    assert "a.pdf: ya procesada, se omite" in salida
    assert "Facturas en la base de datos: 2." in salida
    assert extractor.llamadas == 2  # a.pdf no se vuelve a enviar al modelo
    assert archivos_en_excel() == ["a.pdf", "b.pdf"]  # las anteriores y las nuevas


def test_el_modelo_solo_se_carga_si_hay_pdf_nuevos(monkeypatch, capsys):
    crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    extractor = ExtractorFalso({"MARCA-A": factura()})
    usar_extractor(monkeypatch, extractor)

    assert cli.main(["procesar", "a.pdf"]) == 0
    assert "Cargando modelo-falso en memoria..." in capsys.readouterr().out
    assert cli.main(["procesar", "a.pdf"]) == 0  # ya procesado: no hace falta el modelo
    assert "Cargando" not in capsys.readouterr().out
    assert extractor.cargas == 1


def test_procesar_no_empieza_si_una_ruta_no_existe(monkeypatch, capsys):
    crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    extractor = ExtractorFalso({"MARCA-A": factura()})
    usar_extractor(monkeypatch, extractor)

    assert cli.main(["procesar", "a.pdf", "no_existe.pdf"]) == 1
    assert "no existe no_existe.pdf" in capsys.readouterr().err
    assert extractor.llamadas == 0
    assert not Path("facturas.db").exists()


def test_procesar_carpeta_sin_pdf(capsys):
    Path("vacia").mkdir()
    assert cli.main(["procesar", "vacia"]) == 1
    assert "no hay archivos PDF" in capsys.readouterr().err


def test_con_el_excel_abierto_avisa_antes_de_procesar(monkeypatch, capsys):
    crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    extractor = ExtractorFalso({"MARCA-A": factura()})
    usar_extractor(monkeypatch, extractor)
    excel = Path("facturas.xlsx")
    excel.write_bytes(b"")
    excel.chmod(stat.S_IREAD)  # sin permiso de escritura, como cuando Excel lo tiene abierto
    try:
        assert cli.main(["procesar", "a.pdf"]) == 1
    finally:
        excel.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert "¿está abierto en Excel?" in capsys.readouterr().err
    assert extractor.llamadas == 0


def test_si_el_excel_no_se_puede_guardar_al_final_las_facturas_quedan_guardadas(
    monkeypatch, capsys
):
    crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    usar_extractor(monkeypatch, ExtractorFalso({"MARCA-A": factura()}))

    def excel_abierto_durante_el_proceso(facturas, ruta):
        raise PermissionError(13, "Permission denied", str(ruta))

    monkeypatch.setattr(cli, "exportar_excel", excel_abierto_durante_el_proceso)

    assert cli.main(["procesar", "a.pdf"]) == 1
    capturado = capsys.readouterr()
    assert "Facturas en la base de datos: 1." in capturado.out
    assert "«facturas exportar facturas.xlsx»" in capturado.err


def test_exportar_regenera_el_excel_desde_la_base_de_datos(monkeypatch):
    crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    usar_extractor(monkeypatch, ExtractorFalso({"MARCA-A": factura()}))
    assert cli.main(["procesar", "a.pdf"]) == 0

    assert cli.main(["exportar", "copia.xlsx"]) == 0
    assert archivos_en_excel("copia.xlsx") == ["a.pdf"]


def test_extraer_muestra_json_y_estado(monkeypatch, capsys):
    ruta = crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    usar_extractor(monkeypatch, ExtractorFalso({"MARCA-A": factura(emisor_nif="B12345675")}))
    assert cli.main(["extraer", str(ruta)]) == 0
    salida = capsys.readouterr().out
    assert '"numero_factura": "F-2026-0001"' in salida
    assert "Estado: REVISAR" in salida
    assert "mal la letra o el dígito de control" in salida


def test_ollama_caido_termina_con_error(monkeypatch, capsys):
    crear_pdf(Path("a.pdf"), f"MARCA-A {TEXTO_RELLENO}")
    caido = ErrorOllama("No se pudo comunicar con Ollama")
    usar_extractor(monkeypatch, ExtractorFalso({"MARCA-A": caido}))
    assert cli.main(["procesar", "a.pdf"]) == 1
    assert "No se pudo comunicar con Ollama" in capsys.readouterr().err


def test_exportar_sin_base_de_datos(capsys):
    assert cli.main(["exportar", "x.xlsx", "--db", "no.db"]) == 1
    assert "no existe la base de datos" in capsys.readouterr().err
