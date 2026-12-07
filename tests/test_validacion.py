from decimal import Decimal

import pytest

from extractor_facturas.modelos import Codigo
from extractor_facturas.validacion import euros, porcentaje, validar_factura

from ayudas import factura


def codigos(f):
    return [incidencia.codigo for incidencia in validar_factura(f)]


def test_factura_correcta_no_tiene_incidencias():
    assert validar_factura(factura()) == []


def test_cuota_incorrecta():
    mala = factura(
        lineas_iva=[{"base": "1000.00", "tipo": "21", "cuota": "201.00"}], total="1201.00"
    )
    incidencias = validar_factura(mala)
    assert [i.codigo for i in incidencias] == [Codigo.CUOTA_INCORRECTA]
    assert "1.000,00 € × 21 % = 210,00 €, pero la cuota es 201,00 €" in incidencias[0].mensaje


@pytest.mark.parametrize(
    ("cuota", "valida"), [("20.99", True), ("21.01", True), ("20.98", False), ("21.02", False)]
)
def test_tolerancia_de_un_centimo_en_la_cuota(cuota, valida):
    total = str(Decimal("100.00") + Decimal(cuota))
    f = factura(lineas_iva=[{"base": "100.00", "tipo": "21", "cuota": cuota}], total=total)
    assert (Codigo.CUOTA_INCORRECTA not in codigos(f)) is valida


def test_redondeo_del_emisor_dentro_de_la_tolerancia():
    # 33,33 × 21 % = 6,9993 y el emisor imprime 6,99: la diferencia (0,0093) no llega a 0,01.
    f = factura(lineas_iva=[{"base": "33.33", "tipo": "21", "cuota": "6.99"}], total="40.32")
    assert validar_factura(f) == []


@pytest.mark.parametrize(
    ("total", "valido"),
    [("1210.01", True), ("1209.99", True), ("1210.02", False), ("1201.00", False)],
)
def test_tolerancia_de_un_centimo_en_el_total(total, valido):
    assert (Codigo.TOTAL_INCORRECTO not in codigos(factura(total=total))) is valido


def test_varios_tipos_de_iva():
    f = factura(
        lineas_iva=[
            {"base": "146.50", "tipo": "21", "cuota": "30.77"},
            {"base": "190.00", "tipo": "10", "cuota": "19.00"},
            {"base": "258.00", "tipo": "4", "cuota": "10.32"},
        ],
        total="654.59",
    )
    assert validar_factura(f) == []


def test_operacion_exenta_al_cero_por_ciento():
    f = factura(
        lineas_iva=[
            {"base": "600.00", "tipo": "0", "cuota": "0.00"},
            {"base": "85.00", "tipo": "21", "cuota": "17.85"},
        ],
        total="702.85",
    )
    assert validar_factura(f) == []


def test_la_retencion_se_resta_del_total():
    f = factura(
        lineas_iva=[{"base": "2000.00", "tipo": "21", "cuota": "420.00"}],
        retencion_irpf={"tipo": "15", "importe": "300.00"},
        total="2120.00",
    )
    assert validar_factura(f) == []


def test_total_que_no_descuenta_la_retencion():
    f = factura(
        lineas_iva=[{"base": "1500.00", "tipo": "21", "cuota": "315.00"}],
        retencion_irpf={"tipo": "15", "importe": "-225.00"},  # el signo impreso da igual
        total="1815.00",
    )
    assert codigos(f) == [Codigo.TOTAL_INCORRECTO]


@pytest.mark.parametrize(
    "campo", ["numero_factura", "fecha", "emisor_nombre", "emisor_nif", "total"]
)
def test_campo_obligatorio_vacio(campo):
    assert codigos(factura(**{campo: None})) == [Codigo.CAMPO_VACIO]


def test_texto_en_blanco_cuenta_como_vacio():
    assert codigos(factura(numero_factura="   ")) == [Codigo.CAMPO_VACIO]


def test_sin_desglose_de_iva():
    assert codigos(factura(lineas_iva=[])) == [Codigo.CAMPO_VACIO]


def test_linea_incompleta_no_se_usa_para_comprobar_el_total():
    f = factura(lineas_iva=[{"base": "1000.00", "tipo": "21", "cuota": None}])
    assert codigos(f) == [Codigo.LINEA_INCOMPLETA]


def test_retencion_sin_importe():
    assert codigos(factura(retencion_irpf={"tipo": "15", "importe": None})) == [Codigo.CAMPO_VACIO]


@pytest.mark.parametrize(
    ("nif", "codigo"), [("B12345675", Codigo.NIF_CONTROL), ("B1234567", Codigo.NIF_FORMATO)]
)
def test_nif_del_emisor_no_valido(nif, codigo):
    assert codigos(factura(emisor_nif=nif)) == [codigo]


def test_nif_con_guion_es_valido():
    assert validar_factura(factura(emisor_nif="B-12345674")) == []


def test_formato_de_los_mensajes():
    assert euros(Decimal("1234.5")) == "1.234,50 €"
    assert euros(Decimal("6.9993")) == "7,00 €"
    assert porcentaje(Decimal("21.00")) == "21 %"
    assert porcentaje(Decimal("10.5")) == "10,5 %"
