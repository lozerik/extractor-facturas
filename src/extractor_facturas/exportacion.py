"""Exportación de las facturas guardadas a un libro de Excel (.xlsx) con openpyxl.

Hoja «Facturas»: una fila por factura. Hoja «Líneas IVA»: una fila por cada
línea del desglose. Los importes se escriben como Decimal, sin pasar por float.
"""

from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .db import FacturaDB
from .importes import desde_centimos, desde_puntos_basicos

FORMATO_EUROS = '#,##0.00 "€"'
FORMATO_FECHA = "DD/MM/YYYY"
FORMATO_FECHA_HORA = "DD/MM/YYYY HH:MM"
RELLENO_REVISAR = PatternFill(fill_type="solid", start_color="FCE4D6", end_color="FCE4D6")

# (cabecera, ancho de columna, formato de número)
COLUMNAS_FACTURAS = [
    ("Archivo", 18, None),
    ("Estado", 9, None),
    ("Motivos", 60, None),
    ("Nº factura", 16, None),
    ("Fecha", 12, FORMATO_FECHA),
    ("Emisor", 36, None),
    ("NIF emisor", 12, None),
    ("Base imponible", 15, FORMATO_EUROS),
    ("Cuota IVA", 13, FORMATO_EUROS),
    ("Tipo IRPF (%)", 13, None),
    ("Retención IRPF", 15, FORMATO_EUROS),
    ("Total", 14, FORMATO_EUROS),
    ("Posible duplicado de", 20, None),
    ("Procesada", 17, FORMATO_FECHA_HORA),
]
COLUMNAS_LINEAS = [
    ("Archivo", 18, None),
    ("Nº factura", 16, None),
    ("NIF emisor", 12, None),
    ("Línea", 7, None),
    ("Base imponible", 15, FORMATO_EUROS),
    ("Tipo IVA (%)", 12, None),
    ("Cuota IVA", 13, FORMATO_EUROS),
]


def exportar_excel(facturas: Sequence[FacturaDB], ruta: Path) -> None:
    libro = Workbook()
    hoja = libro.active
    assert hoja is not None  # un libro nuevo siempre tiene una hoja activa
    hoja.title = "Facturas"
    hoja_lineas = libro.create_sheet("Líneas IVA")
    _cabecera(hoja, COLUMNAS_FACTURAS)
    _cabecera(hoja_lineas, COLUMNAS_LINEAS)

    for factura in facturas:
        hoja.append(_fila_factura(factura))
        if factura.estado == "revisar":
            for celda in hoja[hoja.max_row]:
                celda.fill = RELLENO_REVISAR
        for linea in factura.lineas_iva:
            hoja_lineas.append(
                [
                    factura.archivo,
                    factura.numero_factura,
                    factura.emisor_nif,
                    linea.orden,
                    _euros(linea.base_cent),
                    _porcentaje(linea.tipo_pb),
                    _euros(linea.cuota_cent),
                ]
            )

    _formatos(hoja, COLUMNAS_FACTURAS)
    _formatos(hoja_lineas, COLUMNAS_LINEAS)
    libro.save(ruta)


def _fila_factura(factura: FacturaDB) -> list[object]:
    return [
        factura.archivo,
        factura.estado,
        "; ".join(factura.motivos),
        factura.numero_factura,
        factura.fecha,
        factura.emisor_nombre,
        factura.emisor_nif,
        _suma([linea.base_cent for linea in factura.lineas_iva]),
        _suma([linea.cuota_cent for linea in factura.lineas_iva]),
        _porcentaje(factura.retencion_tipo_pb),
        _euros(factura.retencion_cent),
        _euros(factura.total_cent),
        factura.duplicado_de.archivo if factura.duplicado_de else None,
        factura.procesada_en,
    ]


def _euros(centimos: int | None) -> Decimal | None:
    return desde_centimos(centimos) if centimos is not None else None


def _porcentaje(puntos: int | None) -> Decimal | None:
    return desde_puntos_basicos(puntos) if puntos is not None else None


def _suma(centimos: list[int | None]) -> Decimal | None:
    """Suma de las líneas; vacía si falta algún valor (la factura ya estará en «revisar»)."""
    if not centimos or any(valor is None for valor in centimos):
        return None
    return desde_centimos(sum(valor for valor in centimos if valor is not None))


def _cabecera(hoja: Worksheet, columnas: list[tuple[str, int, str | None]]) -> None:
    hoja.append([titulo for titulo, _, _ in columnas])
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    hoja.freeze_panes = "A2"


def _formatos(hoja: Worksheet, columnas: list[tuple[str, int, str | None]]) -> None:
    for indice, (_, ancho, formato) in enumerate(columnas, start=1):
        letra = get_column_letter(indice)
        hoja.column_dimensions[letra].width = ancho
        if formato:
            for (celda,) in hoja.iter_rows(min_row=2, min_col=indice, max_col=indice):
                celda.number_format = formato
    hoja.auto_filter.ref = hoja.dimensions
