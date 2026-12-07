import pytest

from extractor_facturas.nif import (
    ResultadoNIF,
    control_entidad,
    letra_dni,
    normalizar_nif,
    validar_nif,
)


@pytest.mark.parametrize(
    "nif",
    [
        "12345678Z",  # DNI: 12345678 mod 23 = 14 -> Z
        "X1234567L",  # NIE: la X equivale a 0
        "Y1234567X",  # NIE: la Y equivale a 1
        "Z1234567R",  # NIE: la Z equivale a 2
        "K1234567L",  # NIF especial K: algoritmo del DNI con 7 dígitos
        "B12345674",  # entidad con dígito de control
        "B1234567D",  # la misma entidad con la letra equivalente (4 -> D)
        "P9912345G",  # entidad con letra de control
    ],
)
def test_nif_valido(nif):
    assert validar_nif(nif) is ResultadoNIF.VALIDO


@pytest.mark.parametrize("nif", ["12345678A", "X1234567T", "B12345675", "B1234567E", "P9912345H"])
def test_caracter_de_control_incorrecto(nif):
    assert validar_nif(nif) is ResultadoNIF.CONTROL_INCORRECTO


@pytest.mark.parametrize(
    "nif", ["", "1234567Z", "123456789", "B1234567", "I12345674", "12345678ZZ", "ABCDEFGHI"]
)
def test_formato_incorrecto(nif):
    assert validar_nif(nif) is ResultadoNIF.FORMATO_INCORRECTO


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        (" b-12.345.674 ", "B12345674"),
        ("12.345.678-z", "12345678Z"),
        ("ESB12345674", "B12345674"),
        ("ES 12345678Z", "12345678Z"),
        ("X-1234567-L", "X1234567L"),
    ],
)
def test_normalizar(entrada, esperado):
    assert normalizar_nif(entrada) == esperado


def test_se_valida_despues_de_normalizar():
    assert validar_nif("b-12345674") is ResultadoNIF.VALIDO


def test_control_de_entidad_paso_a_paso():
    # Dígitos 1234567. Pares: 2 + 4 + 6 = 12. Impares por 2: 2, 6, 10, 14 -> 2 + 6 + 1 + 5 = 14.
    # Suma 26: faltan 4 para llegar a 30 -> dígito 4, letra D.
    assert control_entidad("1234567") == ("4", "D")


def test_letra_dni():
    assert letra_dni(12345678) == "Z"
