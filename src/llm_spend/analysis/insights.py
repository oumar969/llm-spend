"""Insights as a set of small, independent rules (Strategy + Single
Responsibility). The engine runs every rule; a new insight is a new class
added to `default_rules()`, with no edits to the others (Open/Closed).

Insights are plain text with a severity. How they look is the renderer's job.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import IntEnum
from typing import Protocol

from ..domain import CostKind, Directory
from .aggregation import CostSummary, Trend
from .anomalies import Spike
from .forecast import MonthForecast


class Severity(IntEnum):
    OK = 0
    INFO = 1
    WARNING = 2
    CRITICAL = 3


@dataclass(frozen=True)
class Insight:
    severity: Severity
    message: str


@dataclass(frozen=True)
class InsightContext:
    summary: CostSummary
    trend: Trend
    forecast: MonthForecast
    spikes: Sequence[Spike]
    budget: Decimal | None = None
    directory: Directory = field(default_factory=Directory)


class InsightRule(Protocol):
    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]: ...


def usd(v: Decimal) -> str:
    return f"${v:,.2f}"


@dataclass(frozen=True)
class DominantModelRule:
    threshold: float = 0.40

    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        if not ctx.summary.by_model:
            return
        top = ctx.summary.by_model[0]
        share = ctx.summary.share(top.usd)
        if share >= self.threshold:
            yield Insight(
                Severity.INFO,
                f"{top.model} is {share:.0%} of all spend. Check whether every call really needs it.",
            )


@dataclass(frozen=True)
class WeekOverWeekRule:
    threshold_pct: float = 15.0

    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        pct = ctx.trend.week_over_week_pct
        if pct is None or abs(pct) < self.threshold_pct:
            return
        direction = "up" if pct > 0 else "down"
        yield Insight(
            Severity.WARNING if pct > 0 else Severity.OK,
            f"Spend is {direction} {abs(pct):.0f}% week over week "
            f"({usd(ctx.trend.last_7_days)} vs {usd(ctx.trend.previous_7_days)}).",
        )


@dataclass(frozen=True)
class SpikeRule:
    max_reported: int = 2

    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        for s in ctx.spikes[: self.max_reported]:
            via = f" via key {ctx.directory.api_key_name(s.driver_api_key)}" if s.driver_api_key else ""
            yield Insight(
                Severity.WARNING,
                f"Spike on {s.day:%a %d %b}: {usd(s.usd)} vs a typical {usd(s.typical)}/day, mostly {s.driver}{via}.",
            )


@dataclass(frozen=True)
class TopApiKeyRule:
    """One key behind most of the bill is a single point of cost risk, and the
    first place to look when spend jumps."""

    threshold: float = 0.40

    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        keys = [k for k in ctx.summary.by_api_key if k.api_key_id]
        if len(keys) < 2:
            return
        top = keys[0]
        share = ctx.summary.share(top.usd)
        if share >= self.threshold:
            yield Insight(
                Severity.INFO,
                f"API key {ctx.directory.api_key_name(top.api_key_id)} "
                f"({ctx.directory.project_name(top.project_id)}) is {share:.0%} of all spend.",
            )


@dataclass(frozen=True)
class OutputHeavyRule:
    threshold: float = 0.50

    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        share = ctx.summary.share(ctx.summary.by_kind.get(CostKind.OUTPUT, Decimal(0)))
        if share >= self.threshold:
            yield Insight(
                Severity.INFO,
                f"Output tokens are {share:.0%} of spend. Shorter answers or a lower max_tokens cut it fastest.",
            )


@dataclass(frozen=True)
class LowCacheUsageRule:
    threshold: float = 0.15

    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        share = ctx.summary.share(ctx.summary.by_kind.get(CostKind.CACHE_READ, Decimal(0)))
        if 0 < share < self.threshold:
            yield Insight(Severity.INFO, f"Cache reads are only {share:.0%} of spend. Prompt caching may be underused.")


class BudgetRule:
    def evaluate(self, ctx: InsightContext) -> Iterable[Insight]:
        if ctx.budget is None:
            return
        month = f"{ctx.forecast.month:%B %Y}"
        projected = usd(ctx.forecast.projected)
        if ctx.forecast.exceeds(ctx.budget):
            yield Insight(
                Severity.CRITICAL,
                f"Over budget: {month} is on track for {projected}, above your {usd(ctx.budget)} budget.",
            )
        else:
            yield Insight(
                Severity.OK, f"On track: {month} is projected at {projected} of your {usd(ctx.budget)} budget."
            )


def default_rules() -> list[InsightRule]:
    return [
        BudgetRule(),
        SpikeRule(),
        WeekOverWeekRule(),
        DominantModelRule(),
        TopApiKeyRule(),
        OutputHeavyRule(),
        LowCacheUsageRule(),
    ]


class InsightEngine:
    def __init__(self, rules: Sequence[InsightRule] | None = None) -> None:
        self._rules = list(rules) if rules is not None else default_rules()

    def run(self, ctx: InsightContext) -> list[Insight]:
        if not ctx.summary.total:
            return [Insight(Severity.INFO, "No spend found in this period.")]
        found = [insight for rule in self._rules for insight in rule.evaluate(ctx)]
        found.sort(key=lambda i: i.severity, reverse=True)  # stable: rule order within a severity
        return found or [Insight(Severity.OK, "Spend looks steady. Nothing stands out.")]
