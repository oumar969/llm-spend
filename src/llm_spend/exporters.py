"""Export formats as Strategies, chosen by file extension (Factory)."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

from .domain import CostRecord, Directory

FIELDS = (
    "day",
    "provider",
    "project_id",
    "project",
    "api_key_id",
    "api_key",
    "model",
    "kind",
    "detail",
    "usd",
)


def to_row(r: CostRecord, names: Directory | None = None) -> dict[str, str]:
    # usd as a string keeps full Decimal precision in both formats
    names = names or Directory()
    return {
        "day": r.day.isoformat(),
        "provider": r.provider,
        "project_id": r.project_id or "",
        "project": names.project_name(r.project_id) if r.project_id else "",
        "api_key_id": r.api_key_id or "",
        "api_key": names.api_key_name(r.api_key_id) if r.api_key_id else "",
        "model": r.model,
        "kind": r.kind.value,
        "detail": r.detail,
        "usd": str(r.usd),
    }


def _sorted(records: Iterable[CostRecord]) -> list[CostRecord]:
    return sorted(records, key=lambda r: (r.day, r.provider, r.model, r.kind.value))


class Exporter(Protocol):
    def export(self, records: Iterable[CostRecord], path: Path, names: Directory | None = None) -> None: ...


class CsvExporter:
    def export(self, records: Iterable[CostRecord], path: Path, names: Directory | None = None) -> None:
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(to_row(r, names) for r in _sorted(records))


class JsonExporter:
    def export(self, records: Iterable[CostRecord], path: Path, names: Directory | None = None) -> None:
        rows = [to_row(r, names) for r in _sorted(records)]
        path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


EXPORTERS: dict[str, Exporter] = {".csv": CsvExporter(), ".json": JsonExporter()}


def exporter_for(path: Path) -> Exporter:
    try:
        return EXPORTERS[path.suffix.lower()]
    except KeyError:
        raise ValueError(f"unsupported export format {path.suffix!r}; use {', '.join(EXPORTERS)}") from None
