"""Configuración común de pytest: ningún test puede conectarse a Ollama."""

import pytest

from extractor_facturas import extraccion


@pytest.fixture(autouse=True)
def sin_ollama(monkeypatch):
    """Si algún test intentara crear un cliente real de Ollama, fallaría aquí."""

    def cliente_prohibido(*args, **kwargs):
        raise AssertionError("Los tests no deben conectarse a Ollama")

    monkeypatch.setattr(extraccion, "Client", cliente_prohibido)
