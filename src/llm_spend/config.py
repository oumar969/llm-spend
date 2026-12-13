"""Configuration is read once, at the edge, and passed in. Nothing else
in the package touches environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    openai_admin_key: str | None = None
    anthropic_admin_key: str | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        return cls(
            openai_admin_key=env.get("OPENAI_ADMIN_KEY") or None,
            anthropic_admin_key=env.get("ANTHROPIC_ADMIN_KEY") or None,
        )
