"""Domain value objects. Pure data: no I/O, no presentation."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import Enum


class CostKind(str, Enum):
    """Provider-neutral cost categories. Each provider adapter maps its own
    line items onto these, so the analysis never needs provider knowledge."""

    INPUT = "input"
    OUTPUT = "output"
    CACHE_READ = "cache_read"
    CACHE_WRITE = "cache_write"
    TOOLS = "tools"
    OTHER = "other"


@dataclass(frozen=True)
class DateRange:
    """An inclusive range of whole UTC days."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"end {self.end} is before start {self.start}")

    @classmethod
    def last_n_days(cls, n: int, ending: date) -> DateRange:
        if n < 1:
            raise ValueError("n must be at least 1")
        return cls(ending - timedelta(days=n - 1), ending)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def __contains__(self, day: object) -> bool:
        return isinstance(day, date) and self.start <= day <= self.end

    def __iter__(self) -> Iterator[date]:
        for i in range(self.days):
            yield self.start + timedelta(days=i)

    def union(self, other: DateRange) -> DateRange:
        return DateRange(min(self.start, other.start), max(self.end, other.end))

    def split(self, max_days: int) -> Iterator[DateRange]:
        """Consecutive sub-ranges of at most `max_days` days each."""
        cur = self.start
        while cur <= self.end:
            stop = min(cur + timedelta(days=max_days - 1), self.end)
            yield DateRange(cur, stop)
            cur = stop + timedelta(days=1)


@dataclass(frozen=True)
class CostRecord:
    """One day of spend for one provider / model / cost kind / project / key, in USD.

    `usd` is a Decimal: money must not accumulate float rounding errors.
    `detail` keeps the provider's original line-item name for exports.
    `project_id` is an OpenAI project or an Anthropic workspace: the same idea
    under two names. `api_key_id` is the key that made the requests. Both are
    raw IDs; a `Directory` turns them into names.
    """

    day: date
    provider: str
    model: str
    kind: CostKind
    usd: Decimal
    detail: str = ""
    project_id: str | None = None
    api_key_id: str | None = None
