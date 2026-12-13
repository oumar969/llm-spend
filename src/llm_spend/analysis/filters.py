"""Narrowing records down before analysis, e.g. `--project "Data pipeline"`."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..domain import CostRecord, Directory


@dataclass(frozen=True)
class ProjectFilter:
    """Keeps records of the projects/workspaces whose ID or name matches `query`
    (case-insensitive). Raw IDs match too, so it works without a directory."""

    query: str

    def matching_ids(self, records: Iterable[CostRecord], directory: Directory) -> set[str]:
        q = self.query.strip().casefold()
        raw = {r.project_id for r in records if r.project_id and r.project_id.casefold() == q}
        return raw | directory.matching_project_ids(self.query)

    def apply(self, records: list[CostRecord], directory: Directory) -> list[CostRecord]:
        ids = self.matching_ids(records, directory)
        return [r for r in records if r.project_id in ids]
