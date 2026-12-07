"""Conversión entre Decimal y enteros, para guardar sin usar float.

- Importes en céntimos: 1234,56 € -> 123456.
- Porcentajes en puntos básicos (centésimas de punto): 21 % -> 2100.
"""

from decimal import Decimal


def _a_centesimas(valor: Decimal) -> int:
    centesimas = valor * 100
    if centesimas != centesimas.to_integral_value():
        raise ValueError(f"{valor} tiene más de dos decimales")
    return int(centesimas)


def _desde_centesimas(entero: int) -> Decimal:
    return Decimal(entero).scaleb(-2)  # 123456 -> Decimal("1234.56"), exacto


def a_centimos(importe: Decimal) -> int:
    return _a_centesimas(importe)


def desde_centimos(centimos: int) -> Decimal:
    return _desde_centesimas(centimos)


def a_puntos_basicos(porcentaje: Decimal) -> int:
    return _a_centesimas(porcentaje)


def desde_puntos_basicos(puntos: int) -> Decimal:
    return _desde_centesimas(puntos)
