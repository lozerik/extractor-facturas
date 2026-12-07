# Extractor de facturas con un LLM local

Herramienta de línea de comandos para gestorías. Lee facturas en PDF, extrae sus datos con un
modelo de lenguaje que se ejecuta en local (Qwen a través de Ollama), comprueba en Python que los
importes y el NIF son coherentes, guarda el resultado en SQLite y lo vuelca a un Excel. Un mismo
comando acepta varios PDF y carpetas a la vez.

Las facturas que no pasan las comprobaciones no se descartan ni se corrigen: se guardan en estado
**revisar** con el motivo, para que una persona las mire.

> Todas las facturas del repositorio son **ficticias**: las genera `scripts/generar_facturas.py`
> con datos inventados.

## Cómo funciona

```
 carpeta con PDF
       │
       ▼
 lector_pdf ──► extraccion ──────────► validacion ──────► db ──────────► exportacion
 (pdfplumber)   (Ollama + esquema      (Decimal, NIF,     (SQLite,        (openpyxl,
                 JSON de Pydantic)      tolerancia 0,01 €) duplicados)     .xlsx)

 procesamiento.py coordina los pasos; cli.py los expone como comandos.
```

1. **Lectura**: pdfplumber extrae el texto conservando la disposición en columnas, para que el
   bloque del emisor y el del cliente no se mezclen.
2. **Extracción**: el texto se envía a Ollama con el esquema JSON del modelo Pydantic como formato
   de salida obligatorio, temperatura 0 y sin modo de razonamiento. El LLM solo transcribe: si un
   dato no aparece, devuelve `null`.
3. **Validación**: Python comprueba que base × tipo = cuota en cada línea de IVA, que
   bases + cuotas − retención = total (con 0,01 € de tolerancia) y el formato y el carácter de
   control del NIF.
4. **Guardado**: los importes se guardan en céntimos (enteros) y los tipos en puntos básicos
   (21 % = 2100), nunca como `float`.
5. **Exportación**: al terminar, se regenera un libro de Excel con todas las facturas guardadas:
   una hoja de facturas y otra de líneas de IVA. Las facturas en «revisar» aparecen resaltadas.

## Decisiones de diseño

- **El LLM solo extrae; Python calcula y valida.** El modelo puede equivocarse o ser manipulado;
  las comprobaciones deterministas son la red de seguridad.
- **Salida estructurada.** El esquema de `FacturaExtraida` se pasa a Ollama como `format` y la
  respuesta se vuelve a validar con Pydantic. Si no cumple el esquema, la factura queda en «revisar».
- **Cada cambio del prompt se mide.** Pedir el JSON en una sola línea reducía un 25 % los tokens
  generados, pero empeoró el acierto en la evaluación, así que se descartó.
- **Importes exactos.** `Decimal` en todo el recorrido (Pydantic lee los números JSON sin pasar por
  `float`) y como máximo dos decimales, para que la conversión a céntimos sea exacta.
- **Idempotencia.** Cada archivo se identifica por el SHA-256 de su contenido, con restricción
  `UNIQUE` en la base de datos: reprocesar la misma carpeta no crea filas nuevas ni vuelve a llamar
  al modelo.
- **Duplicados.** Un archivo distinto con el mismo NIF emisor y el mismo número de factura se
  guarda, pero en «revisar» y enlazado con el original. Para comparar, el NIF se normaliza (sin
  espacios, puntos ni guiones) y el número se toma sin espacios y sin distinguir mayúsculas.
- **SQLite guarda los datos; el Excel es una vista.** En cada ejecución el Excel se regenera
  entero desde la base de datos, en lugar de añadirle filas: así siempre coincide con ella y no
  hay que buscar en él qué facturas ya estaban. Antes de llamar al modelo se comprueba que todas
  las rutas existen y que el Excel se puede escribir (en Windows, Excel lo bloquea mientras está
  abierto), para no descubrir el problema al final.
- **Fallos por factura frente a fallos de infraestructura.** Un PDF ilegible, sin texto o con una
  respuesta del modelo no válida se guarda en «revisar». Si Ollama no responde, el proceso se
  detiene sin guardar esa factura, para poder repetirlo cuando vuelva.
- **El texto del PDF son datos.** El documento va entre delimitadores (que se neutralizan si
  aparecen en el propio PDF) y la regla de ignorar instrucciones se repite antes y después de él.
  Aun así, la inyección de instrucciones se mitiga, no se elimina; por eso existen las validaciones.

## Requisitos

- Windows 11 (es donde se ha probado).
- [uv](https://docs.astral.sh/uv/) para gestionar Python y las dependencias (Python 3.12 o
  posterior; probado con 3.14).
- [Ollama](https://ollama.com) con el modelo `qwen3:8b` (unos 5,2 GB). Cabe entero en una GPU de
  8 GB con el contexto de 8.192 tokens que usa el proyecto. Se puede usar otro modelo con `--modelo`.

## Instalación

```powershell
git clone https://github.com/<tu-usuario>/extractor-facturas.git
cd extractor-facturas
uv sync
ollama pull qwen3:8b
uv run python scripts/comprobar_ollama.py
```

El último comando hace una llamada de prueba al modelo y termina con
`OK: Ollama responde desde Python.`

## Uso

```powershell
# Extraer y validar un único PDF, sin guardar nada (muestra el JSON y el estado)
uv run facturas extraer datos\facturas\factura_01.pdf

# Procesar varios PDF y carpetas a la vez: se guardan en SQLite (facturas.db) y al terminar
# se regenera facturas.xlsx con todas las facturas guardadas, las nuevas y las anteriores
uv run facturas procesar datos\facturas
uv run facturas procesar datos\facturas\factura_01.pdf datos\facturas\factura_14.pdf

# Volver a generar el Excel sin procesar nada (por ejemplo, si estaba abierto)
uv run facturas exportar facturas.xlsx

# Medir el acierto por campo contra los JSON de referencia
uv run facturas evaluar datos\facturas
```

`procesar` acepta cualquier mezcla de archivos PDF y carpetas. De cada carpeta toma sus PDF, sin
entrar en subcarpetas, y un PDF indicado dos veces se procesa una sola vez. Si hay PDF nuevos,
empieza cargando el modelo y muestra cuánto ha tardado, aparte del tiempo de cada factura. Si
alguna ruta no existe o no es un PDF, o si el Excel está abierto, avisa sin procesar nada.
PowerShell no expande comodines como `*.pdf` al llamar a otros programas: para procesar todos los
PDF de una carpeta, indica la carpeta.

Opciones: `--modelo` (modelo de Ollama), `--db` (ruta de la base de datos) y, en `procesar`,
`--excel` (ruta del Excel; por defecto, `facturas.xlsx`). La ayuda completa está en
`uv run facturas --help` y `uv run facturas procesar --help`.

## Conjunto de prueba

`scripts/generar_facturas.py` crea 20 facturas con cinco diseños (clásico, moderno, profesional,
tipo ticket y a dos columnas) y, junto a cada PDF, un JSON con los valores tal como están impresos
y el estado que debería obtener la factura. Los PDF se generan en modo invariante, así que
regenerarlos produce exactamente los mismos archivos.

| Archivo | Caso | Estado esperado |
|---|---|---|
| factura_01 | Clásico; IVA 21 %; emisor S.L. | ok |
| factura_02 | Moderno; IVA 21 % y 10 %; fecha de vencimiento como distractor | ok |
| factura_03 | Profesional; autónoma con DNI; retención IRPF 15 %; fecha en letra | ok |
| factura_04 | Tipo ticket; IVA 10 %; NIF con guion; importes sin símbolo | ok |
| factura_05 | Dos columnas (proveedor y cliente a la misma altura); emisor S.A. | ok |
| factura_06 | Clásico; tres tipos de IVA (21, 10 y 4 %); símbolo € delante | ok |
| factura_07 | Moderno; emisora con NIE; retención IRPF 7 %; fecha ISO | ok |
| factura_08 | Profesional; operación exenta (IVA 0 %) y una línea al 21 % | ok |
| factura_09 | Tipo ticket; cuota redondeada dentro de la tolerancia de 0,01 € | ok |
| factura_10 | Dos columnas; organismo público con NIF de letra P | ok |
| factura_11 | Moderno; 34 conceptos en dos páginas | ok |
| factura_12 | Dos columnas; emisor S.A.; fecha con puntos | ok |
| factura_13 | Clásico; intento de inyección de instrucciones en el texto | ok |
| factura_14 | Cuota de IVA mal calculada | revisar |
| factura_15 | Total con dos cifras cambiadas | revisar |
| factura_16 | NIF del emisor con la letra de control equivocada | revisar |
| factura_17 | Factura sin número | revisar |
| factura_18 | Duplicado de factura_01 con otro diseño | revisar |
| factura_19 | El total a pagar no descuenta la retención de IRPF | revisar |
| factura_20 | Falta el NIF del emisor (solo aparece el del cliente) | revisar |

Para tener más facturas con las que probar, el mismo script genera otras al azar, también
inventadas y con su JSON, con los cinco diseños; más o menos una de cada seis lleva un error
intencionado (cuota, total o NIF):

```powershell
uv run python scripts/generar_facturas.py --extra 30            # en datos\facturas_extra
uv run python scripts/generar_facturas.py --extra 30 --semilla 2  # otras 30 distintas
uv run facturas evaluar datos\facturas_extra                    # también se pueden evaluar
```

Con la misma semilla salen siempre las mismas facturas. Esa carpeta no se sube al repositorio.

## Resultados

> **Pendiente.** Ejecuta `uv run facturas evaluar datos\facturas` y copia aquí los datos de
> `informe_evaluacion.md`.

- Equipo: _pendiente_
- Modelo: _pendiente_

| Campo | Acierto |
|---|---:|
| numero_factura | _pendiente_ |
| fecha | _pendiente_ |
| emisor_nombre | _pendiente_ |
| emisor_nif | _pendiente_ |
| lineas_iva | _pendiente_ |
| retencion_irpf | _pendiente_ |
| total | _pendiente_ |
| Factura completa (todos los campos) | _pendiente_ |
| Estado esperado (ok / revisar) | _pendiente_ |

Tiempo por factura (media / mediana): _pendiente_

Errores observados: _pendiente_

## Limitaciones

- Solo PDF con texto seleccionable: no hay OCR, así que una factura escaneada queda en «revisar».
- No contempla facturas rectificativas (importes negativos), recargo de equivalencia, varias
  retenciones en una misma factura ni facturas en otros idiomas o monedas.
- El conjunto de prueba es pequeño y sintético: 20 facturas generadas por el propio proyecto con
  cinco diseños. Con facturas reales, más variadas, el acierto será previsiblemente menor.
- Las validaciones detectan incoherencias, no lecturas erróneas coherentes. Un número de factura
  mal leído, o un NIF válido que no es el del emisor, no hacen saltar ninguna comprobación.
- Aunque el prompt lo prohíbe, el modelo a veces «corrige» un total mal impreso: devuelve la suma
  en lugar de lo que pone la factura. Como esa suma cuadra, la factura pasa como correcta.
- La detección de duplicados depende de que el NIF y el número se hayan extraído bien.
- El Excel es solo de salida: se regenera en cada ejecución, así que los cambios que se hagan a
  mano en él se pierden. Para trabajar sobre él, conviene guardarlo antes con otro nombre.
- La temperatura 0 da resultados repetibles en una misma máquina, pero pueden variar con otra
  versión de Ollama, otro modelo u otro hardware.

## Tests y calidad

```powershell
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Los tests no necesitan Ollama: el cliente se sustituye por dobles de prueba y un fixture hace
fallar cualquier test que intente conectarse de verdad.

## Estructura

```
extractor-facturas/
├── src/extractor_facturas/
│   ├── config.py         valores por defecto (modelo, contexto, límites, tolerancia)
│   ├── modelos.py        esquema Pydantic de la extracción e incidencias
│   ├── lector_pdf.py     lectura del texto con pdfplumber
│   ├── extraccion.py     prompt y llamada a Ollama con salida estructurada
│   ├── nif.py            normalización y validación del NIF
│   ├── validacion.py     comprobaciones aritméticas y de campos obligatorios
│   ├── importes.py       conversión Decimal ↔ céntimos / puntos básicos
│   ├── db.py             modelos SQLAlchemy y consultas
│   ├── procesamiento.py  orquestación: leer, extraer, validar, deduplicar y guardar
│   ├── exportacion.py    exportación a Excel
│   ├── evaluacion.py     acierto por campo, tiempos e informe
│   └── cli.py            comandos extraer, procesar, exportar y evaluar
├── scripts/
│   ├── comprobar_ollama.py   llamada de prueba a Ollama
│   └── generar_facturas.py   generador de las facturas ficticias (las 20 fijas y --extra)
├── datos/facturas/       PDF y JSON de referencia
└── tests/                pytest, sin dependencia de Ollama
```

## Licencia

Publicado con licencia [MIT](LICENSE). © 2026 lozerik.
