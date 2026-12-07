"""Validaciones de negocio. Todos los cálculos se hacen aquí, nunca en el LLM.

Ninguna función corrige datos: solo devuelven incidencias. Una factura con
incidencias se guarda igualmente, en estado «revisar».
"""

from decimal import ROUND_HALF_UP, Decimal

from .config import TOLERANCIA_EUROS
from .modelos import Codigo, FacturaExtraida, Incidencia
from .nif import ResultadoNIF, validar_nif


def validar_factura(factura: FacturaExtraida) -> list[Incidencia]:
    """Devuelve las incidencias encontradas; una lista vacía significa factura correcta."""
    return [
        *_campos_obligatorios(factura),
        *_nif_emisor(factura),
        *_cuotas(factura),
        *_total(factura),
    ]


def _vacio(valor: object) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _campos_obligatorios(factura: FacturaExtraida) -> list[Incidencia]:
    obligatorios = {
        "el número de factura": factura.numero_factura,
        "la fecha": factura.fecha,
        "el nombre del emisor": factura.emisor_nombre,
        "el NIF del emisor": factura.emisor_nif,
        "el total": factura.total,
    }
    incidencias = [
        Incidencia(Codigo.CAMPO_VACIO, f"Falta {nombre}")
        for nombre, valor in obligatorios.items()
        if _vacio(valor)
    ]
    if not factura.lineas_iva:
        incidencias.append(Incidencia(Codigo.CAMPO_VACIO, "Falta el desglose de IVA"))
    if factura.retencion_irpf is not None and factura.retencion_irpf.importe is None:
        incidencias.append(
            Incidencia(Codigo.CAMPO_VACIO, "Falta el importe de la retención de IRPF")
        )
    return incidencias


def _nif_emisor(factura: FacturaExtraida) -> list[Incidencia]:
    nif = factura.emisor_nif
    if nif is None or _vacio(nif):
        return []  # ya se avisa en _campos_obligatorios
    resultado = validar_nif(nif)
    if resultado is ResultadoNIF.FORMATO_INCORRECTO:
        mensaje = f"El NIF del emisor «{nif}» no tiene un formato válido"
        return [Incidencia(Codigo.NIF_FORMATO, mensaje)]
    if resultado is ResultadoNIF.CONTROL_INCORRECTO:
        mensaje = f"El NIF del emisor «{nif}» tiene mal la letra o el dígito de control"
        return [Incidencia(Codigo.NIF_CONTROL, mensaje)]
    return []


def _cuotas(factura: FacturaExtraida) -> list[Incidencia]:
    """Comprueba, línea a línea, que base × tipo = cuota (con tolerancia)."""
    incidencias = []
    for numero, linea in enumerate(factura.lineas_iva, start=1):
        if linea.base is None or linea.tipo is None or linea.cuota is None:
            mensaje = (
                f"La línea de IVA {numero} está incompleta (falta la base, el tipo o la cuota)"
            )
            incidencias.append(Incidencia(Codigo.LINEA_INCOMPLETA, mensaje))
            continue
        esperada = linea.base * linea.tipo / 100
        if abs(esperada - linea.cuota) > TOLERANCIA_EUROS:
            mensaje = (
                f"Línea de IVA {numero}: {euros(linea.base)} × {porcentaje(linea.tipo)} = "
                f"{euros(esperada)}, pero la cuota es {euros(linea.cuota)}"
            )
            incidencias.append(Incidencia(Codigo.CUOTA_INCORRECTA, mensaje))
    return incidencias


def _total(factura: FacturaExtraida) -> list[Incidencia]:
    """Comprueba que bases + cuotas - retención = total (con tolerancia).

    Si falta algún dato necesario no se comprueba: esa falta ya es una incidencia.
    """
    if factura.total is None or not factura.lineas_iva:
        return []
    bases = [linea.base for linea in factura.lineas_iva]
    cuotas = [linea.cuota for linea in factura.lineas_iva]
    if any(valor is None for valor in [*bases, *cuotas]):
        return []
    retencion = Decimal(0)
    if factura.retencion_irpf is not None:
        if factura.retencion_irpf.importe is None:
            return []
        retencion = factura.retencion_irpf.importe
    calculado = sum(bases, Decimal(0)) + sum(cuotas, Decimal(0)) - retencion
    if abs(calculado - factura.total) > TOLERANCIA_EUROS:
        mensaje = (
            f"El total no cuadra: bases + cuotas - retención = {euros(calculado)}, "
            f"pero el total es {euros(factura.total)}"
        )
        return [Incidencia(Codigo.TOTAL_INCORRECTO, mensaje)]
    return []


def euros(valor: Decimal) -> str:
    """Formato español para mensajes: Decimal("1234.5") -> «1.234,50 €»."""
    redondeado = valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{redondeado:,.2f} €".replace(",", "_").replace(".", ",").replace("_", ".")


def porcentaje(valor: Decimal) -> str:
    """Formato español para mensajes: Decimal("21.00") -> «21 %», Decimal("10.5") -> «10,5 %»."""
    texto = f"{valor:f}"
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return f"{texto.replace('.', ',')} %"
