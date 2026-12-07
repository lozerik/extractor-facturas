"""Esquemas de datos del proyecto.

`FacturaExtraida` es el contrato con el LLM: su esquema JSON se envía a Ollama
como formato de salida obligatorio y la respuesta se valida con él.
`Incidencia` explica por qué una factura queda en estado «revisar».
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, field_validator

# En el esquema que ve el LLM, importes y porcentajes son números JSON.
# En Python se validan como Decimal (sin pasar por float) con dos decimales
# como máximo, de modo que la conversión a céntimos siempre es exacta.
Importe = Annotated[Decimal, Field(decimal_places=2), WithJsonSchema({"type": "number"})]
Porcentaje = Annotated[Decimal, Field(decimal_places=2), WithJsonSchema({"type": "number"})]


class _Esquema(BaseModel):
    # extra="forbid" añade "additionalProperties": false al esquema JSON,
    # así el modelo no puede devolver campos que no existen.
    model_config = ConfigDict(extra="forbid")


class LineaIVA(_Esquema):
    """Una línea del desglose de IVA."""

    base: Importe | None = Field(description="Base imponible de este tipo de IVA, en euros.")
    tipo: Porcentaje | None = Field(description="Tipo de IVA en porcentaje: 21 % se escribe 21.")
    cuota: Importe | None = Field(description="Cuota de IVA de este tipo, en euros.")


class RetencionIRPF(_Esquema):
    """Retención de IRPF aplicada en la factura."""

    tipo: Porcentaje | None = Field(
        description="Tipo de retención en porcentaje: 15 % se escribe 15."
    )
    importe: Importe | None = Field(description="Importe retenido en euros, en positivo.")

    @field_validator("importe")
    @classmethod
    def _en_positivo(cls, importe: Decimal | None) -> Decimal | None:
        # Las facturas suelen imprimir la retención con signo menos («-150,00 €»).
        # Es un descuento por definición, así que se guarda su valor absoluto.
        return abs(importe) if importe is not None else None


class FacturaExtraida(_Esquema):
    """Datos de una factura tal como aparecen en el documento, sin cálculos.

    Todos los campos son obligatorios en el JSON pero admiten null: el modelo
    tiene que pronunciarse sobre cada uno y, si el dato no aparece, decirlo.
    """

    numero_factura: str | None = Field(description="Número o código de la factura.")
    fecha: date | None = Field(
        description="Fecha de expedición de la factura, en formato AAAA-MM-DD."
    )
    emisor_nombre: str | None = Field(
        description="Nombre o razón social de quien emite la factura (el proveedor)."
    )
    emisor_nif: str | None = Field(
        description="NIF de quien emite la factura, tal como aparece en el documento."
    )
    lineas_iva: list[LineaIVA] = Field(
        description="Desglose de IVA: una entrada por cada tipo de IVA de la factura."
    )
    retencion_irpf: RetencionIRPF | None = Field(
        description="Retención de IRPF, o null si la factura no tiene."
    )
    total: Importe | None = Field(
        description="Importe total a pagar, después de restar la retención si la hay."
    )

    @field_validator("numero_factura", "emisor_nombre", "emisor_nif")
    @classmethod
    def _espacios_normalizados(cls, valor: str | None) -> str | None:
        # pdfplumber, en modo layout, puede dejar espacios de más entre palabras
        # (sobre todo con letra grande) y el modelo los copia. Se deja uno solo.
        if valor is None:
            return None
        return " ".join(valor.split()) or None

    @field_validator("retencion_irpf")
    @classmethod
    def _retencion_vacia_es_nula(cls, retencion: RetencionIRPF | None) -> RetencionIRPF | None:
        # {"tipo": null, "importe": null} significa lo mismo que null.
        if retencion is not None and retencion.tipo is None and retencion.importe is None:
            return None
        return retencion


class Codigo(StrEnum):
    """Motivos por los que una factura queda en estado «revisar»."""

    PDF_ILEGIBLE = "pdf_ilegible"
    PDF_SIN_TEXTO = "pdf_sin_texto"
    PDF_DEMASIADO_LARGO = "pdf_demasiado_largo"
    EXTRACCION_FALLIDA = "extraccion_fallida"
    CAMPO_VACIO = "campo_vacio"
    LINEA_INCOMPLETA = "linea_incompleta"
    CUOTA_INCORRECTA = "cuota_incorrecta"
    TOTAL_INCORRECTO = "total_incorrecto"
    NIF_FORMATO = "nif_formato"
    NIF_CONTROL = "nif_control"
    POSIBLE_DUPLICADO = "posible_duplicado"


@dataclass(frozen=True)
class Incidencia:
    """Un problema detectado en una factura: código para programas y mensaje para personas."""

    codigo: Codigo
    mensaje: str
