from .anthropic import AnthropicCostProvider
from .base import CostProvider, DirectorySource, ProviderFactory, ProviderRegistry
from .demo import DemoCostProvider
from .openai import OpenAICostProvider


def default_registry() -> ProviderRegistry:
    """The real providers. `demo` is deliberately not here: `report --provider all`
    must never mix invented numbers into real ones."""
    registry = ProviderRegistry()
    registry.register(OpenAICostProvider.NAME, OpenAICostProvider.from_settings)
    registry.register(AnthropicCostProvider.NAME, AnthropicCostProvider.from_settings)
    return registry


__all__ = [
    "AnthropicCostProvider",
    "CostProvider",
    "DemoCostProvider",
    "DirectorySource",
    "OpenAICostProvider",
    "ProviderFactory",
    "ProviderRegistry",
    "default_registry",
]
