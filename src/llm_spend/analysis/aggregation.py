"""Pure aggregation: records in, totals out."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from ..domain import CostKind, CostRecord, DateRange

ZERO = Decimal(0)


@dataclass(frozen=True)
class ModelCost:
    provider: str
    model: str
    usd: Decimal


@dataclass(frozen=True)
class ProjectCost:
    """Spend of one OpenAI project or Anthropic workspace."""

    provider: str
    project_id: str | None
    usd: Decimal


@dataclass(frozen=True)
class ApiKeyCost:
    provider: str
    api_key_id: str | None
    project_id: str | None  # the project the key's spend landed in (the largest, if several)
    usd: Decimal


@dataclass(frozen=True)
class CostSummary:
    period: DateRange
    total: Decimal
    by_day: Mapping[date, Decimal]  # every day in the period, zeros included
    by_provider: Mapping[str, Decimal]  # largest first
    by_model: tuple[ModelCost, ...]  # largest first
    by_kind: Mapping[CostKind, Decimal]  # largest first
    by_project: tuple[ProjectCost, ...] = ()  # largest first
    by_api_key: tuple[ApiKeyCost, ...] = ()  # largest first

    @property
    def has_attribution(self) -> bool:
        """True when the data says which project or key spent the money."""
        return any(p.project_id for p in self.by_project) or any(k.api_key_id for k in self.by_api_key)

    def share(self, usd: Decimal) -> float:
        return float(usd / self.total) if self.total else 0.0


@dataclass(frozen=True)
class Trend:
    last_7_days: Decimal
    previous_7_days: Decimal

    @property
    def daily_average(self) -> Decimal:
        return self.last_7_days / 7

    @property
    def week_over_week_pct(self) -> float | None:
        if not self.previous_7_days:
            return None
        return float((self.last_7_days - self.previous_7_days) / self.previous_7_days * 100)


def _sorted_desc(d: Mapping) -> dict:
    return dict(sorted(d.items(), key=lambda kv: kv[1], reverse=True))


def daily_totals(records: Iterable[CostRecord]) -> dict[date, Decimal]:
    totals: dict[date, Decimal] = defaultdict(lambda: ZERO)
    for r in records:
        totals[r.day] += r.usd
    return dict(totals)


def sum_range(daily: Mapping[date, Decimal], period: DateRange) -> Decimal:
    return sum((v for d, v in daily.items() if d in period), ZERO)


def summarize(records: Iterable[CostRecord], period: DateRange) -> CostSummary:
    by_day = {d: ZERO for d in period}
    by_provider: dict[str, Decimal] = defaultdict(lambda: ZERO)
    by_model: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    by_kind: dict[CostKind, Decimal] = defaultdict(lambda: ZERO)
    by_project: dict[tuple[str, str | None], Decimal] = defaultdict(lambda: ZERO)
    by_key: dict[tuple[str, str | None], Decimal] = defaultdict(lambda: ZERO)
    key_projects: dict[tuple[str, str | None], dict[str | None, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for r in records:
        if r.day not in period:
            continue
        by_day[r.day] += r.usd
        by_provider[r.provider] += r.usd
        by_model[(r.provider, r.model)] += r.usd
        by_kind[r.kind] += r.usd
        by_project[(r.provider, r.project_id)] += r.usd
        by_key[(r.provider, r.api_key_id)] += r.usd
        key_projects[(r.provider, r.api_key_id)][r.project_id] += r.usd

    def ranked(items):
        return tuple(sorted(items, key=lambda x: x.usd, reverse=True))

    def main_project(key: tuple[str, str | None]) -> str | None:
        projects = key_projects[key]
        return max(projects, key=lambda pid: projects[pid])

    return CostSummary(
        period=period,
        total=sum(by_day.values(), ZERO),
        by_day=by_day,
        by_provider=_sorted_desc(by_provider),
        by_model=ranked(ModelCost(p, m, v) for (p, m), v in by_model.items()),
        by_kind=_sorted_desc(by_kind),
        by_project=ranked(ProjectCost(p, pid, v) for (p, pid), v in by_project.items()),
        by_api_key=ranked(ApiKeyCost(p, kid, main_project((p, kid)), v) for (p, kid), v in by_key.items()),
    )


def trend(daily: Mapping[date, Decimal], as_of: date) -> Trend:
    last = DateRange.last_n_days(7, as_of)
    prev = DateRange.last_n_days(7, as_of - timedelta(days=7))
    return Trend(sum_range(daily, last), sum_range(daily, prev))
