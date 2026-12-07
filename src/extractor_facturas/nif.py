"""Normalización y validación del NIF español.

Formatos admitidos, ya normalizados:
- DNI: 8 dígitos + letra de control (12345678Z).
- NIE: X, Y o Z + 7 dígitos + letra de control (X1234567L).
- NIF especiales K, L y M: letra + 7 dígitos + letra (mismo algoritmo que el DNI).
- Entidades (antiguo CIF): letra + 7 dígitos + dígito o letra de control (B12345674).
"""

import re
from enum import StrEnum

LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"
LETRAS_CONTROL_ENTIDAD = "JABCDEFGHI"  # la letra equivalente a cada dígito 0-9

_DNI = re.compile(r"\d{8}[A-Z]")
_NIE = re.compile(r"[XYZ]\d{7}[A-Z]")
_KLM = re.compile(r"[KLM]\d{7}[A-Z]")
_ENTIDAD = re.compile(r"[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J]")


class ResultadoNIF(StrEnum):
    VALIDO = "valido"
    FORMATO_INCORRECTO = "formato_incorrecto"
    CONTROL_INCORRECTO = "control_incorrecto"


def normalizar_nif(nif: str) -> str:
    """Mayúsculas, sin espacios, puntos, guiones ni barras, y sin el prefijo ES del NIF-IVA."""
    limpio = re.sub(r"[\s.\-/]", "", nif).upper()
    if len(limpio) == 11 and limpio.startswith("ES"):
        limpio = limpio[2:]
    return limpio


def letra_dni(numero: int) -> str:
    """Letra de control de un DNI (o de un NIE una vez convertido a número)."""
    return LETRAS_DNI[numero % 23]


def control_entidad(digitos: str) -> tuple[str, str]:
    """Carácter de control de un NIF de entidad a partir de sus 7 dígitos centrales.

    Se suman los dígitos de las posiciones pares (2.ª, 4.ª y 6.ª). Los de las
    posiciones impares se multiplican por 2 y se suman las cifras del resultado.
    El control es lo que le falta a la suma total para llegar a la siguiente
    decena. Devuelve sus dos formas: (dígito, letra equivalente).
    """
    pares = sum(int(d) for d in digitos[1::2])
    impares = sum(sum(divmod(int(d) * 2, 10)) for d in digitos[0::2])
    control = (10 - (pares + impares) % 10) % 10
    return str(control), LETRAS_CONTROL_ENTIDAD[control]


def validar_nif(nif: str) -> ResultadoNIF:
    """Comprueba el formato y el carácter de control de un NIF."""
    n = normalizar_nif(nif)
    if _DNI.fullmatch(n):
        correcto = n[8] == letra_dni(int(n[:8]))
    elif _NIE.fullmatch(n):
        correcto = n[8] == letra_dni(int(str("XYZ".index(n[0])) + n[1:8]))
    elif _KLM.fullmatch(n):
        correcto = n[8] == letra_dni(int(n[1:8]))
    elif _ENTIDAD.fullmatch(n):
        # Las fuentes no coinciden en qué tipos de entidad llevan dígito y cuáles
        # letra, así que se acepta cualquiera de las dos formas (como hace la
        # librería python-stdnum). El cálculo del control detecta igualmente las erratas.
        correcto = n[8] in control_entidad(n[1:8])
    else:
        return ResultadoNIF.FORMATO_INCORRECTO
    return ResultadoNIF.VALIDO if correcto else ResultadoNIF.CONTROL_INCORRECTO
