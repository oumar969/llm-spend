from __future__ import annotations


class LlmSpendError(Exception):
    """Base class for every error this package raises on purpose."""


class ProviderError(LlmSpendError):
    """A provider could not be queried. Carries the provider name so one
    failing provider can be reported without stopping the others."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(message)
        self.provider = provider
        self.message = message


class MissingCredentialsError(ProviderError):
    """The admin key for a provider is not configured."""
