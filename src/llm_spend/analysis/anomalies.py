"""Spike detection behind a Strategy interface."""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from ..domain import CostRecord, DateRange
from .aggregation import CostSummary


@dataclass(frozen=True)
class Spike:
    day: date
    usd: Decimal
    typical: Decimal
    driver: str  # the model whose cost rose the most above its own normal that day
    driver_api_key: str | None = None  # likewise for API keys, when the data has them


class SpikeDetector(Protocol):
    def detect(self, records: Iterable[CostRecord], summary: CostSummary) -> list[Spike]: ...


class _DriverFinder:
    """Finds which group (model, API key...) rose most above its own median day.

    A group's normal day counts the days it cost nothing, so a group that only
    appears on the spike day is still recognised as the cause.
    """

    def __init__(self, records: list[CostRecord], period: DateRange, key: Callable[[CostRecord], str | None]):
        self._per_day: dict[tuple[date, str | None], Decimal] = defaultdict(Decimal)
        for r in records:
            if r.day in period:
                self._per_day[(r.day, key(r))] += r.usd
        groups = {g for _, g in self._per_day}
        self._typical = {g: statistics.median(self._per_day.get((d, g), Decimal(0)) for d in period) for g in groups}

    def driver(self, day: date) -> str | None:
        if not self._typical:
            return None
        rise = {g: self._per_day.get((day, g), Decimal(0)) - t for g, t in self._typical.items()}
        return max(rise, key=lambda g: rise[g])


@dataclass(frozen=True)
class MedianSpikeDetector:
    """A day is a spike when it costs more than `factor` x the median day
    and at least `min_increase_usd` more. Medians ignore the spike itself,
    which an average would not."""

    factor: Decimal = Decimal(2)
    min_increase_usd: Decimal = Decimal(1)
    min_days: int = 5

    def detect(self, records: Iterable[CostRecord], summary: CostSummary) -> list[Spike]:
        active_days = [v for v in summary.by_day.values() if v > 0]
        if len(active_days) < self.min_days:
            return []
        typical = statistics.median(active_days)

        records = list(records)
        by_model = _DriverFinder(records, summary.period, lambda r: r.model)
        by_key = _DriverFinder(records, summary.period, lambda r: r.api_key_id)

        spikes = []
        for day, usd in summary.by_day.items():
            if usd > typical * self.factor and usd - typical >= self.min_increase_usd:
                spikes.append(Spike(day, usd, typical, by_model.driver(day) or "unknown", by_key.driver(day)))
        return sorted(spikes, key=lambda s: s.usd, reverse=True)
