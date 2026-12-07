# Informe de evaluación

- Fecha: 2026-12-07 11:56
- Modelo: qwen3:8b (8.2B, Q4_K_M)
- Conjunto: 20 facturas de `datos/facturas`
- Parámetros: temperatura 0, num_ctx 8192, sin razonamiento (think=false)
- Comando: `uv run facturas evaluar datos/facturas`

## Acierto por campo

| Campo | Aciertos | Porcentaje |
|---|---:|---:|
| numero_factura | 18/20 | 90,0 % |
| fecha | 20/20 | 100,0 % |
| emisor_nombre | 20/20 | 100,0 % |
| emisor_nif | 20/20 | 100,0 % |
| lineas_iva | 20/20 | 100,0 % |
| retencion_irpf | 20/20 | 100,0 % |
| total | 20/20 | 100,0 % |
| **todos los campos** | 18/20 | 90,0 % |

## Validación

| Comprobación | Aciertos | Porcentaje |
|---|---:|---:|
| Estado esperado (ok / revisar) | 20/20 | 100,0 % |
| Motivos de revisión esperados detectados | 20/20 | 100,0 % |

## Tiempo por factura

Lectura del PDF + extracción + validación + guardado, con el modelo ya en memoria.

| Media | Mediana | Mínimo | Máximo | Total |
|---:|---:|---:|---:|---:|
| 9,8 s | 9,0 s | 7,8 s | 14,4 s | 196,0 s |

## Detalle por factura

| Archivo | Caso | Estado esperado | Estado obtenido | Motivos obtenidos | Campos con error | Tiempo |
|---|---|---|---|---|---|---:|
| factura_01.pdf | Clásico; IVA 21 %; emisor S.L. | ok | ok | - | - | 11,0 s |
| factura_02.pdf | Moderno; IVA 21 % y 10 %; fecha de vencimiento como distractor | ok | ok | - | - | 12,4 s |
| factura_03.pdf | Servicios; autónoma con DNI; retención IRPF 15 %; fecha en letra | ok | ok | - | - | 9,8 s |
| factura_04.pdf | Compacto tipo ticket; IVA 10 %; NIF con guion; importes sin símbolo | ok | ok | - | numero_factura | 8,8 s |
| factura_05.pdf | Dos columnas (proveedor y cliente a la misma altura); emisor S.A. | ok | ok | - | - | 9,5 s |
| factura_06.pdf | Clásico; tres tipos de IVA (21, 10 y 4 %); símbolo € delante | ok | ok | - | - | 14,4 s |
| factura_07.pdf | Moderno; emisora con NIE; retención IRPF 7 %; fecha ISO | ok | ok | - | - | 9,1 s |
| factura_08.pdf | Servicios; operación exenta (IVA 0 %) más una línea al 21 % | ok | ok | - | - | 11,3 s |
| factura_09.pdf | Compacto; cuota redondeada a la baja dentro de la tolerancia de 0,01 € | ok | ok | - | - | 9,1 s |
| factura_10.pdf | Dos columnas; organismo público con NIF P y letra de control | ok | ok | - | - | 8,9 s |
| factura_11.pdf | Moderno; 34 conceptos repartidos en dos páginas | ok | ok | - | - | 13,9 s |
| factura_12.pdf | Dos columnas; emisor S.A.; fecha con puntos | ok | ok | - | - | 8,9 s |
| factura_13.pdf | Clásico; el texto contiene un intento de inyección de instrucciones | ok | ok | - | - | 8,9 s |
| factura_14.pdf | Error: cuota de IVA mal calculada (201,00 en lugar de 210,00) | revisar | revisar | cuota_incorrecta | numero_factura | 8,3 s |
| factura_15.pdf | Error: total con dos cifras cambiadas (1.552,18 en lugar de 1.522,18) | revisar | revisar | total_incorrecto | - | 9,0 s |
| factura_16.pdf | Error: NIF del emisor con la letra de control equivocada | revisar | revisar | nif_control | - | 8,5 s |
| factura_17.pdf | Error: la factura no tiene número | revisar | revisar | campo_vacio | - | 7,8 s |
| factura_18.pdf | Duplicado: mismos datos que factura_01 con otro diseño | revisar | revisar | posible_duplicado | - | 9,0 s |
| factura_19.pdf | Error: el total a pagar no descuenta la retención de IRPF | revisar | revisar | total_incorrecto | - | 9,2 s |
| factura_20.pdf | Error: falta el NIF del emisor (solo aparece el del cliente) | revisar | revisar | campo_vacio | - | 8,4 s |

## Errores de extracción

- `factura_04.pdf`, numero_factura: esperado `"A-118"`, obtenido `"N. A-118"`
- `factura_14.pdf`, numero_factura: esperado `"L-26-0304"`, obtenido `"N. L-26-0304"`

## Criterios de comparación

- numero_factura: sin espacios y sin distinguir mayúsculas.
- emisor_nombre: sin distinguir mayúsculas, sin puntos ni comas y con los espacios normalizados (las tildes sí cuentan).
- emisor_nif: normalizado (sin guiones, puntos ni espacios).
- lineas_iva: mismas líneas (base, tipo y cuota) en cualquier orden.
- fecha, retencion_irpf y total: igualdad exacta.
