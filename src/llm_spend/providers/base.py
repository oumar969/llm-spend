"""The provider abstraction (Strategy) and how providers are created (Registry + Factory).

High-level code depends on `CostProvider`, never on a concrete provider
(Dependency Inversion). Adding a provider means writing one new class and
registering it: nothing else changes (Open/Closed).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from ..clock import Clock
from ..config import Settings
from ..domain import CostRecord, DateRange, Directory


@runtime_checkable
class CostProvider(Protocol):
    """Fetches daily costs and adapts them to provider-neutral `CostRecord`s.

    Implementations raise `ProviderError` (or `MissingCredentialsError`) for
    anything that goes wrong, never a library-specific exception.
    """

    @property
    def name(self) -> str: ...

    def fetch(self, period: DateRange) -> list[CostRecord]: ...


@runtime_checkable
class DirectorySource(Protocol):
    """Optional capability: look up names for project and API key IDs.

    Kept apart from `CostProvider` (Interface Segregation): a provider that
    can't resolve names simply doesn't implement it, and its IDs are shown
    shortened instead. Raises `ProviderError` on failure.
    """

    def directory(self) -> Directory: ...


ProviderFactory = Callable[[Settings, Clock], CostProvider]


class ProviderRegistry:
    """Maps provider names to factories, so the CLI can build providers from
    user input without knowing their classes or constructor arguments."""

    def __init__(self) -> None:
        self._factories: dict[str, ProviderFactory] = {}

    def register(self, name: str, factory: ProviderFactory) -> None:
        if name in self._factories:
            raise ValueError(f"provider {name!r} is already registered")
        self._factories[name] = factory

    def names(self) -> list[str]:
        return list(self._factories)

    def create(self, name: str, settings: Settings, clock: Clock) -> CostProvider:
        try:
            factory = self._factories[name]
        except KeyError:
            raise ValueError(f"unknown provider {name!r}; known: {', '.join(self._factories)}") from None
        return factory(settings, clock)

    def create_many(self, names: list[str], settings: Settings, clock: Clock) -> list[CostProvider]:
        return [self.create(n, settings, clock) for n in names]
