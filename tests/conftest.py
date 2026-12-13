from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from llm_spend.clock import FixedClock
from llm_spend.domain import CostKind, CostRecord, DateRange, Directory

TODAY = date(2026, 12, 10)


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(TODAY)


def rec(
    day: date,
    usd: str | int,
    model: str = "m",
    provider: str = "p",
    kind: CostKind = CostKind.INPUT,
    project: str | None = None,
    key: str | None = None,
) -> CostRecord:
    return CostRecord(day, provider, model, kind, Decimal(str(usd)), project_id=project, api_key_id=key)


def flat(period: DateRange, usd: str | int = 10, **kw) -> list[CostRecord]:
    return [rec(d, usd, **kw) for d in period]


class FakeProvider:
    """Test double for CostProvider."""

    def __init__(self, name: str, records: list[CostRecord] | None = None, error: Exception | None = None):
        self._name = name
        self._records = records or []
        self._error = error
        self.calls: list[DateRange] = []

    @property
    def name(self) -> str:
        return self._name

    def fetch(self, period: DateRange) -> list[CostRecord]:
        self.calls.append(period)
        if self._error:
            raise self._error
        return [r for r in self._records if r.day in period]


class FakeNamedProvider(FakeProvider):
    """Test double that also implements DirectorySource."""

    def __init__(self, name: str, records=None, directory: Directory | None = None, directory_error=None):
        super().__init__(name, records)
        self._directory = directory or Directory()
        self._directory_error = directory_error
        self.directory_calls = 0

    def directory(self) -> Directory:
        self.directory_calls += 1
        if self._directory_error:
            raise self._directory_error
        return self._directory
