import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from extractor_facturas.modelos import FacturaExtraida

from ayudas import factura

RESPUESTA_LLM = json.dumps(
    {
        "numero_factura": "F-1",
        "fecha": "2026-03-09",
        "emisor_nombre": "Ejemplo, S.L.",
        "emisor_nif": "B12345674",
        "lineas_iva": [{"base": 0.1, "tipo": 21, "cuota": 0.02}],
        "retencion_irpf": None,
        "total": 0.12,
    }
)


def test_esquema_que_recibe_el_llm():
    esquema = FacturaExtraida.model_json_schema()
    # Todos los campos son obligatorios (aunque admitan null) y no se admiten campos extra.
    assert set(esquema["required"]) == set(FacturaExtraida.model_fields)
    assert esquema["additionalProperties"] is False
    assert esquema["properties"]["total"]["anyOf"] == [{"type": "number"}, {"type": "null"}]


def test_numeros_json_se_leen_como_decimal_exacto():
    leida = FacturaExtraida.model_validate_json(RESPUESTA_LLM)
    # 0.1 no tiene representación exacta en float; aquí no pasa por float.
    assert leida.lineas_iva[0].base == Decimal("0.1")
    assert isinstance(leida.total, Decimal)


def test_mas_de_dos_decimales_no_cumple_el_esquema():
    with pytest.raises(ValidationError, match="decimal places"):
        FacturaExtraida.model_validate_json(RESPUESTA_LLM.replace("0.12", "0.125"))


def test_fecha_que_no_es_iso_no_cumple_el_esquema():
    with pytest.raises(ValidationError):
        FacturaExtraida.model_validate_json(RESPUESTA_LLM.replace("2026-03-09", "09/03/2026"))


def test_campo_ausente_no_cumple_el_esquema():
    datos = json.loads(RESPUESTA_LLM)
    del datos["total"]
    with pytest.raises(ValidationError):
        FacturaExtraida.model_validate(datos)


def test_retencion_negativa_se_guarda_en_positivo():
    leida = factura(retencion_irpf={"tipo": "15", "importe": "-150.00"})
    assert leida.retencion_irpf is not None
    assert leida.retencion_irpf.importe == Decimal("150.00")


def test_textos_sin_espacios_sobrantes():
    leida = factura(emisor_nombre="  Distribuciones  Gastronómicas    Alcor, S.L. ")
    assert leida.emisor_nombre == "Distribuciones Gastronómicas Alcor, S.L."
    assert factura(numero_factura="   ").numero_factura is None


def test_retencion_toda_nula_equivale_a_sin_retencion():
    assert factura(retencion_irpf={"tipo": None, "importe": None}).retencion_irpf is None
