from datetime import datetime

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from extractor_facturas import db
from extractor_facturas.exportacion import FORMATO_EUROS, exportar_excel

from ayudas import factura


def test_exporta_facturas_y_lineas_de_iva(tmp_path):
    ruta = tmp_path / "facturas.xlsx"
    motor = db.crear_motor(":memory:")
    with Session(motor) as session:
        db.guardar_factura(
            session,
            hash_sha256="a" * 64,
            archivo="a.pdf",
            estado="ok",
            motivos=[],
            factura=factura(),
        )
        db.guardar_factura(
            session,
            hash_sha256="b" * 64,
            archivo="b.pdf",
            estado="revisar",
            motivos=["Falta la fecha", "El total no cuadra"],
            factura=factura(
                fecha=None,
                lineas_iva=[
                    {"base": "100.00", "tipo": "21", "cuota": "21.00"},
                    {"base": "50.00", "tipo": "10", "cuota": "5.00"},
                ],
                retencion_irpf={"tipo": "15", "importe": "22.50"},
                total="153.50",
            ),
        )
        session.commit()
        exportar_excel(db.listar_facturas(session), ruta)
    motor.dispose()

    libro = load_workbook(ruta)
    assert libro.sheetnames == ["Facturas", "Líneas IVA"]
    hoja = libro["Facturas"]
    cabecera = [celda.value for celda in hoja[1]]
    correcta = dict(zip(cabecera, hoja[2], strict=True))
    revisar = dict(zip(cabecera, hoja[3], strict=True))

    assert correcta["Estado"].value == "ok"
    assert correcta["Total"].value == 1210
    assert correcta["Total"].number_format == FORMATO_EUROS
    assert correcta["Fecha"].value == datetime(2026, 3, 9)
    assert correcta["NIF emisor"].value == "B12345674"

    assert revisar["Motivos"].value == "Falta la fecha; El total no cuadra"
    assert revisar["Base imponible"].value == 150
    assert revisar["Cuota IVA"].value == 26
    assert revisar["Tipo IRPF (%)"].value == 15
    assert revisar["Retención IRPF"].value == 22.5
    assert revisar["Estado"].fill.start_color.rgb.endswith("FCE4D6")  # resaltada

    lineas = libro["Líneas IVA"]
    assert lineas.max_row == 4  # cabecera + 1 línea de a.pdf + 2 de b.pdf
    assert [celda.value for celda in lineas[4]][3:] == [2, 50, 10, 5]
