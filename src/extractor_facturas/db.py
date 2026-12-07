"""Persistencia en SQLite con SQLAlchemy 2.x.

- Importes en céntimos y porcentajes en puntos básicos (enteros): nunca float.
- Cada archivo se identifica por el SHA-256 de su contenido. La columna es
  UNIQUE, así que reprocesar el mismo archivo no puede crear otra fila.
"""

from datetime import date, datetime
from pathlib import Path

from sqlalchemy import JSON, URL, Engine, ForeignKey, String, create_engine, select
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    selectinload,
)

from .importes import a_centimos, a_puntos_basicos
from .modelos import FacturaExtraida
from .nif import normalizar_nif


class Base(DeclarativeBase):
    pass


class FacturaDB(Base):
    __tablename__ = "facturas"

    id: Mapped[int] = mapped_column(primary_key=True)
    hash_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    archivo: Mapped[str]
    estado: Mapped[str] = mapped_column(String(10))  # "ok" o "revisar"
    motivos: Mapped[list[str]] = mapped_column(JSON)
    numero_factura: Mapped[str | None]
    fecha: Mapped[date | None]
    emisor_nombre: Mapped[str | None]
    emisor_nif: Mapped[str | None] = mapped_column(index=True)  # normalizado
    retencion_tipo_pb: Mapped[int | None]
    retencion_cent: Mapped[int | None]
    total_cent: Mapped[int | None]
    duplicado_de_id: Mapped[int | None] = mapped_column(ForeignKey("facturas.id"))
    procesada_en: Mapped[datetime] = mapped_column(default=datetime.now)

    lineas_iva: Mapped[list["LineaIVADB"]] = relationship(
        back_populates="factura", cascade="all, delete-orphan", order_by="LineaIVADB.orden"
    )
    duplicado_de: Mapped["FacturaDB | None"] = relationship(remote_side="FacturaDB.id")


class LineaIVADB(Base):
    __tablename__ = "lineas_iva"

    id: Mapped[int] = mapped_column(primary_key=True)
    factura_id: Mapped[int] = mapped_column(ForeignKey("facturas.id"))
    orden: Mapped[int]
    base_cent: Mapped[int | None]
    tipo_pb: Mapped[int | None]
    cuota_cent: Mapped[int | None]

    factura: Mapped[FacturaDB] = relationship(back_populates="lineas_iva")


def crear_motor(ruta: str | Path) -> Engine:
    """Abre (o crea) la base de datos y sus tablas. Con ":memory:" se crea en memoria."""
    memoria = str(ruta) == ":memory:"
    motor = create_engine(URL.create("sqlite", database=None if memoria else str(ruta)))
    Base.metadata.create_all(motor)
    return motor


def existe_hash(session: Session, hash_sha256: str) -> bool:
    consulta = select(FacturaDB.id).where(FacturaDB.hash_sha256 == hash_sha256)
    return session.scalar(consulta) is not None


def clave_numero(numero: str) -> str:
    """Número de factura normalizado para comparar: sin espacios y en mayúsculas."""
    return "".join(numero.split()).upper()


def buscar_por_nif_y_numero(session: Session, nif: str, numero: str) -> FacturaDB | None:
    """Primera factura guardada con el mismo NIF emisor y el mismo número."""
    clave = clave_numero(numero)
    consulta = (
        select(FacturaDB).where(FacturaDB.emisor_nif == normalizar_nif(nif)).order_by(FacturaDB.id)
    )
    for candidata in session.scalars(consulta):
        if candidata.numero_factura and clave_numero(candidata.numero_factura) == clave:
            return candidata
    return None


def guardar_factura(
    session: Session,
    *,
    hash_sha256: str,
    archivo: str,
    estado: str,
    motivos: list[str],
    factura: FacturaExtraida | None,
    duplicado_de: FacturaDB | None = None,
) -> FacturaDB:
    """Añade la factura a la sesión. El commit lo hace quien llama."""
    fila = FacturaDB(
        hash_sha256=hash_sha256,
        archivo=archivo,
        estado=estado,
        motivos=motivos,
        duplicado_de=duplicado_de,
    )
    if factura is not None:
        _copiar_datos(fila, factura)
    session.add(fila)
    session.flush()
    return fila


def _copiar_datos(fila: FacturaDB, factura: FacturaExtraida) -> None:
    # Los textos ya llegan sin espacios sobrantes (validador de FacturaExtraida).
    fila.numero_factura = factura.numero_factura
    fila.fecha = factura.fecha
    fila.emisor_nombre = factura.emisor_nombre
    fila.emisor_nif = normalizar_nif(factura.emisor_nif) if factura.emisor_nif else None
    fila.total_cent = a_centimos(factura.total) if factura.total is not None else None
    retencion = factura.retencion_irpf
    if retencion is not None:
        tipo, importe = retencion.tipo, retencion.importe
        fila.retencion_tipo_pb = a_puntos_basicos(tipo) if tipo is not None else None
        fila.retencion_cent = a_centimos(importe) if importe is not None else None
    fila.lineas_iva = [
        LineaIVADB(
            orden=orden,
            base_cent=a_centimos(linea.base) if linea.base is not None else None,
            tipo_pb=a_puntos_basicos(linea.tipo) if linea.tipo is not None else None,
            cuota_cent=a_centimos(linea.cuota) if linea.cuota is not None else None,
        )
        for orden, linea in enumerate(factura.lineas_iva, start=1)
    ]


def listar_facturas(session: Session) -> list[FacturaDB]:
    """Todas las facturas con sus líneas, cargadas en dos consultas en lugar de N+1."""
    consulta = (
        select(FacturaDB)
        .options(selectinload(FacturaDB.lineas_iva), selectinload(FacturaDB.duplicado_de))
        .order_by(FacturaDB.id)
    )
    return list(session.scalars(consulta))
