import json

from extractor_facturas.evaluacion import (
    campo_correcto,
    cargar_casos,
    evaluar,
    informe_markdown,
)

from ayudas import TEXTO_RELLENO, ExtractorFalso, crear_pdf, factura


def test_criterios_de_comparacion():
    esperado = factura(
        emisor_nombre="Suministros Ébano, S.L.", emisor_nif="B-12345674", numero_factura="F-2026 1"
    )
    obtenido = factura(
        emisor_nombre="SUMINISTROS ÉBANO SL", emisor_nif="b12345674", numero_factura="f-20261"
    )
    for campo in ("numero_factura", "emisor_nombre", "emisor_nif"):
        assert campo_correcto(campo, esperado, obtenido)
    sin_tilde = factura(emisor_nombre="Suministros Ebano, S.L.")
    assert not campo_correcto("emisor_nombre", esperado, sin_tilde)  # las tildes cuentan


def test_lineas_de_iva_en_cualquier_orden():
    l21 = {"base": "100.00", "tipo": "21", "cuota": "21.00"}
    l10 = {"base": "50.00", "tipo": "10", "cuota": "5.00"}
    assert campo_correcto(
        "lineas_iva", factura(lineas_iva=[l21, l10]), factura(lineas_iva=[l10, l21])
    )
    assert not campo_correcto(
        "lineas_iva", factura(lineas_iva=[l21, l10]), factura(lineas_iva=[l21])
    )


def test_sin_extraccion_ningun_campo_es_correcto():
    assert not campo_correcto("total", factura(), None)


def escribir_caso(carpeta, nombre, esperado, estado, motivos):
    crear_pdf(carpeta / f"{nombre}.pdf", f"MARCA-{nombre} {TEXTO_RELLENO}")
    datos = {
        "archivo": f"{nombre}.pdf",
        "descripcion": f"Caso {nombre}",
        "esperado": esperado.model_dump(mode="json"),
        "estado_esperado": estado,
        "motivos_esperados": motivos,
    }
    (carpeta / f"{nombre}.json").write_text(json.dumps(datos), encoding="utf-8")


def test_evaluacion_completa_e_informe(tmp_path):
    bien = factura(numero_factura="F-1")
    total_erroneo = factura(numero_factura="F-2", total="1201.00")
    escribir_caso(tmp_path, "f1", bien, "ok", [])
    escribir_caso(tmp_path, "f2", total_erroneo, "revisar", ["total_incorrecto"])
    extractor = ExtractorFalso(
        {
            "MARCA-f1": bien,
            # El modelo se equivoca de NIF (coge un NIF válido que no es el del emisor).
            "MARCA-f2": factura(numero_factura="F-2", total="1201.00", emisor_nif="12345678Z"),
        }
    )

    resultados = list(evaluar(cargar_casos(tmp_path), extractor))

    assert resultados[0].campos_fallados == []
    assert resultados[1].campos_fallados == ["emisor_nif"]
    assert resultados[1].estado_correcto
    assert resultados[1].motivos_detectados
    informe = informe_markdown(resultados, "modelo-prueba (8B)", tmp_path)
    assert "| emisor_nif | 1/2 | 50,0 % |" in informe
    assert "| **todos los campos** | 1/2 | 50,0 % |" in informe
    assert "| Estado esperado (ok / revisar) | 2/2 | 100,0 % |" in informe
    assert 'esperado `"B12345674"`, obtenido `"12345678Z"`' in informe
