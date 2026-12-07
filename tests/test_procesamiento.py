import shutil

import pytest
from sqlalchemy.orm import Session

from extractor_facturas import config, db
from extractor_facturas.extraccion import ErrorExtraccion, ErrorOllama
from extractor_facturas.modelos import Codigo
from extractor_facturas.procesamiento import ErrorEntrada, procesar_archivo, reunir_pdfs

from ayudas import TEXTO_RELLENO, ExtractorFalso, crear_pdf, crear_pdf_sin_texto, factura


@pytest.fixture
def motor(tmp_path):
    motor = db.crear_motor(tmp_path / "facturas.db")
    yield motor
    motor.dispose()


def procesar(ruta, motor, extractor):
    with Session(motor) as session:
        return procesar_archivo(ruta, session, extractor)


def test_procesar_dos_veces_la_misma_carpeta_no_duplica_filas(tmp_path, motor):
    carpeta = tmp_path / "pdf"
    carpeta.mkdir()
    crear_pdf(carpeta / "a.pdf", f"MARCA-A {TEXTO_RELLENO}")
    crear_pdf(carpeta / "b.pdf", f"MARCA-B {TEXTO_RELLENO}")
    extractor = ExtractorFalso(
        {"MARCA-A": factura(numero_factura="A-1"), "MARCA-B": factura(numero_factura="B-1")}
    )

    with Session(motor) as session:
        primera = [procesar_archivo(r, session, extractor) for r in reunir_pdfs([carpeta])]
    with Session(motor) as session:  # segunda ejecución, como si se relanzara la CLI
        segunda = [procesar_archivo(r, session, extractor) for r in reunir_pdfs([carpeta])]
        assert len(db.listar_facturas(session)) == 2

    assert [r.estado for r in primera] == ["ok", "ok"]
    assert all(r.omitida for r in segunda)
    assert extractor.llamadas == 2  # la segunda vez ni siquiera se llama al modelo


def test_reunir_pdfs_mezcla_archivos_y_carpetas_sin_repetir(tmp_path):
    carpeta = tmp_path / "enero"
    (carpeta / "subcarpeta").mkdir(parents=True)
    for nombre in ["b.PDF", "a.pdf", "notas.txt", "subcarpeta/c.pdf"]:
        (carpeta / nombre).write_bytes(b"%PDF")
    suelto = tmp_path / "suelto.pdf"
    suelto.write_bytes(b"%PDF")

    pdfs = reunir_pdfs([suelto, carpeta, carpeta / "a.pdf"])

    # Orden indicado y, dentro de la carpeta, alfabético. Se ignoran lo que no es PDF y
    # las subcarpetas, y a.pdf no se repite aunque se indique dos veces.
    assert [p.relative_to(tmp_path).as_posix() for p in pdfs] == [
        "suelto.pdf",
        "enero/a.pdf",
        "enero/b.PDF",
    ]


def test_reunir_pdfs_avisa_si_una_ruta_no_existe(tmp_path):
    with pytest.raises(ErrorEntrada, match="no existe"):
        reunir_pdfs([tmp_path / "no_existe.pdf"])


def test_reunir_pdfs_rechaza_archivos_que_no_son_pdf(tmp_path):
    notas = tmp_path / "notas.txt"
    notas.write_text("hola", encoding="utf-8")
    with pytest.raises(ErrorEntrada, match="no es un archivo PDF"):
        reunir_pdfs([notas])


def test_mismo_contenido_con_otro_nombre_tampoco_crea_fila(tmp_path, motor):
    original = crear_pdf(tmp_path / "a.pdf", f"MARCA-A {TEXTO_RELLENO}")
    copia = tmp_path / "copia de a.pdf"
    shutil.copy(original, copia)
    extractor = ExtractorFalso({"MARCA-A": factura()})
    procesar(original, motor, extractor)
    assert procesar(copia, motor, extractor).omitida


def test_otro_archivo_con_mismo_nif_y_numero_es_posible_duplicado(tmp_path, motor):
    original = crear_pdf(tmp_path / "original.pdf", f"MARCA-1 {TEXTO_RELLENO}")
    reenvio = crear_pdf(tmp_path / "reenvio.pdf", f"MARCA-2 {TEXTO_RELLENO}")
    extractor = ExtractorFalso(
        {
            "MARCA-1": factura(emisor_nif="B12345674", numero_factura="F-2026-0001"),
            # Mismos datos escritos de otra forma: deben reconocerse como iguales.
            "MARCA-2": factura(emisor_nif="b-12345674", numero_factura="f-2026-0001"),
        }
    )
    primero = procesar(original, motor, extractor)
    segundo = procesar(reenvio, motor, extractor)

    assert primero.estado == "ok"
    assert segundo.estado == "revisar"
    assert [i.codigo for i in segundo.incidencias] == [Codigo.POSIBLE_DUPLICADO]
    with Session(motor) as session:
        filas = db.listar_facturas(session)
        assert len(filas) == 2  # se marca, no se descarta
        assert filas[1].duplicado_de is not None
        assert filas[1].duplicado_de.archivo == "original.pdf"


def test_factura_con_errores_se_guarda_en_revisar_sin_corregir(tmp_path, motor):
    ruta = crear_pdf(tmp_path / "f.pdf", f"MARCA {TEXTO_RELLENO}")
    mala = factura(
        lineas_iva=[{"base": "1000.00", "tipo": "21", "cuota": "201.00"}], total="1201.00"
    )
    resultado = procesar(ruta, motor, ExtractorFalso({"MARCA": mala}))

    assert resultado.estado == "revisar"
    with Session(motor) as session:
        fila = db.listar_facturas(session)[0]
        assert fila.estado == "revisar"
        assert "pero la cuota es 201,00 €" in fila.motivos[0]
        assert fila.lineas_iva[0].cuota_cent == 20100  # se guarda lo que pone la factura
        assert fila.total_cent == 120100


def test_importes_en_centimos_y_tipos_en_puntos_basicos(tmp_path, motor):
    ruta = crear_pdf(tmp_path / "f.pdf", f"MARCA {TEXTO_RELLENO}")
    con_retencion = factura(
        emisor_nif="b-12345674",
        lineas_iva=[{"base": "2000.00", "tipo": "21", "cuota": "420.00"}],
        retencion_irpf={"tipo": "15", "importe": "300.00"},
        total="2120.00",
    )
    procesar(ruta, motor, ExtractorFalso({"MARCA": con_retencion}))

    with Session(motor) as session:
        fila = db.listar_facturas(session)[0]
        linea = fila.lineas_iva[0]
        assert (linea.base_cent, linea.tipo_pb, linea.cuota_cent) == (200000, 2100, 42000)
        assert (fila.retencion_tipo_pb, fila.retencion_cent, fila.total_cent) == (
            1500,
            30000,
            212000,
        )
        assert fila.emisor_nif == "B12345674"  # normalizado


def test_pdf_sin_texto_va_a_revisar_sin_llamar_al_modelo(tmp_path, motor):
    extractor = ExtractorFalso({})
    resultado = procesar(crear_pdf_sin_texto(tmp_path / "escaneado.pdf"), motor, extractor)
    assert [i.codigo for i in resultado.incidencias] == [Codigo.PDF_SIN_TEXTO]
    assert extractor.llamadas == 0


def test_pdf_ilegible_va_a_revisar(tmp_path, motor):
    ruta = tmp_path / "roto.pdf"
    ruta.write_bytes(b"esto no es un PDF")
    resultado = procesar(ruta, motor, ExtractorFalso({}))
    assert [i.codigo for i in resultado.incidencias] == [Codigo.PDF_ILEGIBLE]


def test_pdf_demasiado_largo_va_a_revisar(tmp_path, motor, monkeypatch):
    monkeypatch.setattr(config, "MAX_CARACTERES_TEXTO", 30)
    ruta = crear_pdf(tmp_path / "largo.pdf", f"MARCA {TEXTO_RELLENO}")
    resultado = procesar(ruta, motor, ExtractorFalso({}))
    assert [i.codigo for i in resultado.incidencias] == [Codigo.PDF_DEMASIADO_LARGO]


def test_respuesta_no_valida_del_modelo_va_a_revisar(tmp_path, motor):
    ruta = crear_pdf(tmp_path / "f.pdf", f"MARCA {TEXTO_RELLENO}")
    error = ErrorExtraccion("La respuesta del modelo no cumple el esquema: total")
    resultado = procesar(ruta, motor, ExtractorFalso({"MARCA": error}))
    assert [i.codigo for i in resultado.incidencias] == [Codigo.EXTRACCION_FALLIDA]
    with Session(motor) as session:
        assert len(db.listar_facturas(session)) == 1


def test_si_ollama_falla_no_se_guarda_nada(tmp_path, motor):
    ruta = crear_pdf(tmp_path / "f.pdf", f"MARCA {TEXTO_RELLENO}")
    extractor = ExtractorFalso({"MARCA": ErrorOllama("Ollama no responde")})
    with pytest.raises(ErrorOllama):
        procesar(ruta, motor, extractor)
    with Session(motor) as session:
        assert len(db.listar_facturas(session)) == 0  # se podrá procesar cuando Ollama vuelva
