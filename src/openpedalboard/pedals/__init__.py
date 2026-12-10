"""Pedais embutidos e loaders de plugins externos.

Importar este pacote registra tudo em ``openpedalboard.core.registry``.
"""

from openpedalboard.pedals import (  # noqa: F401  (registro por efeito colateral)
    amp,
    builtin,
    external,
    lv2,
    special,
)
