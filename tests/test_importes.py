from decimal import Decimal

import pytest

from extractor_facturas.importes import (
    a_centimos,
    a_puntos_basicos,
    desde_centimos,
    desde_puntos_basicos,
)


@pytest.mark.parametrize(
    ("importe", "centimos"),
    [("1234.56", 123456), ("0.1", 10), ("1210", 121000), ("-150.00", -15000)],
)
def test_a_centimos(importe, centimos):
    assert a_centimos(Decimal(importe)) == centimos


def test_desde_centimos_es_exacto():
    assert desde_centimos(123456) == Decimal("1234.56")
    assert str(desde_centimos(5)) == "0.05"


def test_fracciones_de_centimo_dan_error():
    with pytest.raises(ValueError, match="más de dos decimales"):
        a_centimos(Decimal("1.005"))


def test_puntos_basicos():
    assert a_puntos_basicos(Decimal("21")) == 2100
    assert a_puntos_basicos(Decimal("10.5")) == 1050
    assert desde_puntos_basicos(2100) == Decimal("21")


@pytest.mark.parametrize("texto", ["0.01", "0.10", "33.33", "999999.99"])
def test_ida_y_vuelta_sin_perdidas(texto):
    assert desde_centimos(a_centimos(Decimal(texto))) == Decimal(texto)
