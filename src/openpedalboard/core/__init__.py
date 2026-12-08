"""Núcleo independente de interface: parâmetros, pedais, cadeia, registro e presets."""

from openpedalboard.core.chain import PedalChain
from openpedalboard.core.parameters import Parameter
from openpedalboard.core.pedal import Pedal
from openpedalboard.core.registry import PluginLoader, registry

__all__ = ["Parameter", "Pedal", "PedalChain", "PluginLoader", "registry"]
