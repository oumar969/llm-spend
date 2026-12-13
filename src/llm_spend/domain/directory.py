"""ID -> human name lookups for projects/workspaces and API keys."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

NO_PROJECT = "(no project)"
NO_API_KEY = "(no API key)"


def _short(raw_id: str, keep: int = 14) -> str:
    return raw_id if len(raw_id) <= keep else f"{raw_id[:keep]}…"


@dataclass(frozen=True)
class Directory:
    """Immutable name book. Unknown IDs fall back to a shortened ID, so a
    failed lookup degrades the labels, never the numbers."""

    projects: Mapping[str, str] = field(default_factory=dict)
    api_keys: Mapping[str, str] = field(default_factory=dict)

    def merge(self, other: Directory) -> Directory:
        return Directory({**self.projects, **other.projects}, {**self.api_keys, **other.api_keys})

    def project_name(self, project_id: str | None) -> str:
        if project_id is None:
            return NO_PROJECT
        return self.projects.get(project_id) or _short(project_id)

    def api_key_name(self, api_key_id: str | None) -> str:
        if api_key_id is None:
            return NO_API_KEY
        return self.api_keys.get(api_key_id) or _short(api_key_id)

    def matching_project_ids(self, query: str) -> set[str]:
        """IDs whose ID or name equals `query`, ignoring case."""
        q = query.strip().casefold()
        return {pid for pid, name in self.projects.items() if q in (pid.casefold(), name.casefold())}
