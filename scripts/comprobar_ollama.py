"""Fase 0: comprueba que Ollama responde desde Python con el modelo configurado.

Uso: uv run python scripts/comprobar_ollama.py [modelo]
"""

import sys
import time

from ollama import Client, ResponseError

from extractor_facturas.config import MODELO_POR_DEFECTO


def main() -> int:
    modelo = sys.argv[1] if len(sys.argv) > 1 else MODELO_POR_DEFECTO
    cliente = Client(timeout=300)
    inicio = time.perf_counter()
    try:
        respuesta = cliente.chat(
            model=modelo,
            messages=[{"role": "user", "content": "Responde solo con la palabra: pong"}],
            options={"temperature": 0},
            think=False,
        )
        cargados = cliente.ps().models
    except ConnectionError:
        print("ERROR: no se pudo conectar con Ollama. Arráncalo (app de Ollama u «ollama serve»).")
        return 1
    except ResponseError as error:
        print(f"ERROR: Ollama respondió: {error}")
        print(f"Si el modelo no está descargado: ollama pull {modelo}")
        return 1
    segundos = time.perf_counter() - inicio

    print(f"Modelo: {modelo}")
    print(f"Respuesta: {(respuesta.message.content or '').strip()}")
    print(f"Tiempo: {segundos:.1f} s (la primera llamada incluye cargar el modelo en memoria)")
    for cargado in cargados:
        if cargado.model == modelo and cargado.size:
            en_gpu = 100 * (cargado.size_vram or 0) / cargado.size
            print(f"Memoria del modelo en GPU: {en_gpu:.0f} %")
    print("OK: Ollama responde desde Python.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
