"""Valores por defecto del proyecto, reunidos en un solo sitio."""

from decimal import Decimal

# Modelo recomendado para una GPU de 8 GB (ver README). Se cambia con --modelo.
MODELO_POR_DEFECTO = "qwen3:8b"

# Llamada a Ollama. La dirección del servidor se lee de la variable OLLAMA_HOST
# (por defecto http://127.0.0.1:11434), como hace la librería oficial.
NUM_CTX = 8192  # ventana de contexto: instrucciones + esquema + texto de la factura + respuesta
MAX_TOKENS_RESPUESTA = 2048  # tope de seguridad; el JSON de una factura ocupa unos 150-400
TIMEOUT_SEGUNDOS = 300.0

# Límites del texto extraído del PDF.
MIN_CARACTERES_TEXTO = 20  # por debajo, el PDF se trata como escaneado (sin texto)
MAX_CARACTERES_TEXTO = 15_000  # por encima, el documento podría no caber en NUM_CTX

# Tolerancia de las comprobaciones aritméticas.
TOLERANCIA_EUROS = Decimal("0.01")

RUTA_DB_POR_DEFECTO = "facturas.db"
RUTA_EXCEL_POR_DEFECTO = "facturas.xlsx"
