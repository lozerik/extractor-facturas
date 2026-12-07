"""Línea de comandos: facturas {extraer, procesar, exportar, evaluar}."""

import argparse
import sys
import time
from pathlib import Path

from sqlalchemy.orm import Session

from . import config, db
from .evaluacion import cargar_casos, evaluar, informe_markdown
from .exportacion import exportar_excel
from .extraccion import ErrorOllama, ExtractorOllama
from .procesamiento import (
    REVISAR,
    ErrorEntrada,
    analizar_pdf,
    calcular_hash,
    procesar_archivo,
    reunir_pdfs,
)


def main(argv: list[str] | None = None) -> int:
    args = _crear_parser().parse_args(argv)
    try:
        return args.comando(args)
    except ErrorOllama as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


def _crear_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="facturas",
        description="Extrae datos de facturas PDF con un LLM local, los valida y los exporta.",
    )
    comandos = parser.add_subparsers(required=True, metavar="COMANDO")

    p = comandos.add_parser("extraer", help="extrae y valida un PDF sin guardar nada")
    p.add_argument("pdf", type=Path)
    _opcion_modelo(p)
    p.set_defaults(comando=_cmd_extraer)

    p = comandos.add_parser("procesar", help="procesa PDF y carpetas, los guarda y genera el Excel")
    p.add_argument(
        "entradas",
        nargs="+",
        type=Path,
        metavar="PDF_O_CARPETA",
        help="uno o varios archivos PDF o carpetas con PDF",
    )
    p.add_argument(
        "--excel",
        type=Path,
        default=Path(config.RUTA_EXCEL_POR_DEFECTO),
        help="Excel que se regenera al terminar con todas las facturas guardadas "
        f"(por defecto {config.RUTA_EXCEL_POR_DEFECTO})",
    )
    _opcion_db(p)
    _opcion_modelo(p)
    p.set_defaults(comando=_cmd_procesar)

    p = comandos.add_parser("exportar", help="exporta las facturas guardadas a Excel")
    p.add_argument("salida", type=Path, help="ruta del archivo .xlsx")
    _opcion_db(p)
    p.set_defaults(comando=_cmd_exportar)

    p = comandos.add_parser("evaluar", help="mide el acierto contra los JSON de referencia")
    p.add_argument("carpeta", type=Path)
    p.add_argument("--salida", type=Path, default=Path("informe_evaluacion.md"))
    _opcion_modelo(p)
    p.set_defaults(comando=_cmd_evaluar)
    return parser


def _opcion_modelo(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--modelo",
        default=config.MODELO_POR_DEFECTO,
        help=f"modelo de Ollama (por defecto {config.MODELO_POR_DEFECTO})",
    )


def _opcion_db(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--db",
        type=Path,
        default=Path(config.RUTA_DB_POR_DEFECTO),
        help=f"base de datos SQLite (por defecto {config.RUTA_DB_POR_DEFECTO})",
    )


def _cmd_extraer(args: argparse.Namespace) -> int:
    if not args.pdf.is_file():
        return _error(f"no existe el archivo {args.pdf}")
    factura, incidencias = analizar_pdf(args.pdf, ExtractorOllama(args.modelo))
    if factura is not None:
        print(factura.model_dump_json(indent=2))
    print(f"\nEstado: {'REVISAR' if incidencias else 'OK'}")
    for incidencia in incidencias:
        print(f"  - {incidencia.mensaje}")
    return 0


def _cmd_procesar(args: argparse.Namespace) -> int:
    # Todo lo que puede fallar por las rutas se comprueba antes de llamar al modelo.
    try:
        pdfs = reunir_pdfs(args.entradas)
    except ErrorEntrada as error:
        return _error(str(error))
    if not pdfs:
        return _error("no hay archivos PDF en las carpetas indicadas")
    problema = _problema_con_excel(args.excel)
    if problema:
        return _error(problema)

    extractor = ExtractorOllama(args.modelo)
    motor = db.crear_motor(args.db)
    nuevas = revisar = omitidas = 0
    try:
        with Session(motor) as session:
            if any(not db.existe_hash(session, calcular_hash(ruta)) for ruta in pdfs):
                _cargar_modelo(extractor)  # solo si hay algún PDF nuevo que extraer
            for ruta in pdfs:
                resultado = procesar_archivo(ruta, session, extractor)
                if resultado.omitida:
                    omitidas += 1
                    print(f"{resultado.archivo}: ya procesada, se omite")
                    continue
                nuevas += 1
                print(
                    f"{resultado.archivo}: {resultado.estado.upper()} ({resultado.segundos:.1f} s)"
                )
                if resultado.estado == REVISAR:
                    revisar += 1
                    for incidencia in resultado.incidencias:
                        print(f"    - {incidencia.mensaje}")
            facturas = db.listar_facturas(session)
            print(
                f"\nNuevas: {nuevas} ({nuevas - revisar} ok, {revisar} revisar). "
                f"Omitidas: {omitidas}. Facturas en la base de datos: {len(facturas)}."
            )
            # El Excel se regenera entero desde la base de datos: así contiene las
            # facturas de esta ejecución y las anteriores, sin buscar filas repetidas.
            try:
                exportar_excel(facturas, args.excel)
            except PermissionError:  # se abrió en Excel mientras se procesaba
                return _error(
                    f"no se pudo escribir {args.excel}: ¿está abierto en Excel? Las facturas sí "
                    f"están guardadas; ciérralo y ejecuta «facturas exportar {args.excel}»."
                )
    finally:
        motor.dispose()
    print(f"Excel actualizado: {args.excel}")
    return 0


def _cargar_modelo(extractor: ExtractorOllama) -> None:
    """Carga el modelo antes de la primera factura, para que ese tiempo no se sume a ella.

    Si ya estaba cargado (Ollama lo mantiene unos minutos tras usarlo), tarda una fracción
    de segundo.
    """
    print(f"Cargando {extractor.modelo} en memoria...", end=" ", flush=True)
    inicio = time.perf_counter()
    extractor.cargar_modelo()
    print(f"{time.perf_counter() - inicio:.1f} s")


def _problema_con_excel(ruta: Path) -> str | None:
    """Motivo por el que no se podrá guardar el Excel al terminar, o None si se puede.

    Se comprueba antes de procesar para no descubrirlo después de esperar al modelo.
    En Windows, Excel bloquea el archivo mientras lo tiene abierto.
    """
    if not ruta.parent.is_dir():
        return f"no existe la carpeta {ruta.parent} para guardar el Excel"
    try:
        with ruta.open("r+b"):  # abrir para escritura sin cambiar el contenido
            pass
    except FileNotFoundError:
        pass  # todavía no existe: se creará al terminar
    except PermissionError:
        return (
            f"no se puede escribir {ruta}: ¿está abierto en Excel? "
            "Ciérralo y vuelve a ejecutar el comando."
        )
    return None


def _cmd_exportar(args: argparse.Namespace) -> int:
    if not args.db.is_file():
        return _error(f"no existe la base de datos {args.db}; ejecuta antes «facturas procesar»")
    motor = db.crear_motor(args.db)
    try:
        with Session(motor) as session:
            facturas = db.listar_facturas(session)
            try:
                exportar_excel(facturas, args.salida)
            except PermissionError:
                return _error(f"no se pudo escribir {args.salida}. ¿Está abierto en Excel?")
    finally:
        motor.dispose()
    print(f"Exportadas {len(facturas)} facturas a {args.salida}")
    return 0


def _cmd_evaluar(args: argparse.Namespace) -> int:
    casos = cargar_casos(args.carpeta) if args.carpeta.is_dir() else []
    if not casos:
        return _error(f"no hay JSON de referencia en {args.carpeta}")
    extractor = ExtractorOllama(args.modelo)
    _cargar_modelo(extractor)
    resultados = []
    for resultado in evaluar(casos, extractor):
        resultados.append(resultado)
        fallos = ", ".join(resultado.campos_fallados) or "todos los campos correctos"
        print(
            f"{resultado.caso.pdf.name}: {resultado.segundos:.1f} s | estado {resultado.estado} "
            f"(esperado {resultado.caso.estado_esperado}) | {fallos}"
        )
    informe = informe_markdown(resultados, extractor.describir_modelo(), args.carpeta)
    args.salida.write_text(informe, encoding="utf-8")
    completas = sum(not resultado.campos_fallados for resultado in resultados)
    print(f"\nFacturas con todos los campos correctos: {completas}/{len(resultados)}")
    print(f"Informe guardado en {args.salida}")
    return 0


def _error(mensaje: str) -> int:
    print(f"Error: {mensaje}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
