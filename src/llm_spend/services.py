"""Application layer: the use case "build a cost dashboard".

`DashboardService` is a Facade over collection and analysis. It receives
every collaborator through its constructor (Dependency Injection), so tests
can pass fakes and the CLI stays a thin composition root.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from .analysis import (
    CostSummary,
    Forecaster,
    Insight,
    InsightContext,
    InsightEngine,
    MedianSpikeDetector,
    MonthForecast,
    ProjectFilter,
    RunRateForecaster,
    Spike,
    SpikeDetector,
    Trend,
    daily_totals,
    summarize,
    trend,
)
from .clock import Clock
from .domain import CostRecord, DateRange, Directory, ProviderError
from .providers import CostProvider, DirectorySource

TREND_LOOKBACK_DAYS = 14


@dataclass(frozen=True)
class Collection:
    records: list[CostRecord]
    sources: list[str]  # providers that answered
    errors: dict[str, str] = field(default_factory=dict)  # provider -> message
    directory: Directory = field(default_factory=Directory)
    warnings: list[str] = field(default_factory=list)  # non-fatal problems, e.g. names unavailable


class CostCollector:
    """Asks every provider for costs, and for names when it can (`DirectorySource`).

    One failing provider is recorded and skipped; it never hides the others'
    data. A failed name lookup only costs readable labels, never numbers.
    """

    def __init__(self, providers: Sequence[CostProvider]) -> None:
        self._providers = list(providers)

    def collect(self, period: DateRange) -> Collection:
        records: list[CostRecord] = []
        sources: list[str] = []
        errors: dict[str, str] = {}
        warnings: list[str] = []
        directory = Directory()
        for provider in self._providers:
            try:
                fetched = provider.fetch(period)
            except ProviderError as exc:
                errors[exc.provider] = exc.message
                continue
            records.extend(fetched)
            sources.append(provider.name)
            if isinstance(provider, DirectorySource) and _has_ids(fetched):
                try:
                    directory = directory.merge(provider.directory())
                except ProviderError as exc:
                    warnings.append(f"{exc.provider}: could not load project/key names ({exc.message}); showing IDs")
        return Collection(records, sources, errors, directory, warnings)


def _has_ids(records: list[CostRecord]) -> bool:
    return any(r.project_id or r.api_key_id for r in records)


@dataclass(frozen=True)
class Dashboard:
    period: DateRange
    summary: CostSummary
    trend: Trend
    forecast: MonthForecast
    spikes: list[Spike]
    insights: list[Insight]
    records: list[CostRecord]  # raw rows inside `period`, for export
    sources: list[str]
    errors: dict[str, str]
    budget: Decimal | None = None
    directory: Directory = field(default_factory=Directory)
    warnings: list[str] = field(default_factory=list)
    project_filter: str | None = None

    @property
    def has_data_source(self) -> bool:
        return bool(self.sources)

    @property
    def over_budget(self) -> bool:
        return self.forecast.exceeds(self.budget)


class DashboardService:
    def __init__(
        self,
        collector: CostCollector,
        clock: Clock,
        forecaster: Forecaster | None = None,
        spike_detector: SpikeDetector | None = None,
        insight_engine: InsightEngine | None = None,
    ) -> None:
        self._collector = collector
        self._clock = clock
        self._forecaster = forecaster or RunRateForecaster()
        self._spikes = spike_detector or MedianSpikeDetector()
        self._insights = insight_engine or InsightEngine()

    def build(self, days: int, budget: Decimal | None = None, project: str | None = None) -> Dashboard:
        # Today is still incomplete at every provider, so the dashboard ends yesterday.
        end = self._clock.today() - timedelta(days=1)
        period = DateRange.last_n_days(days, end)
        # Fetch a little more than shown: trend needs 14 days, the forecast the whole month.
        fetch_period = period.union(DateRange.last_n_days(TREND_LOOKBACK_DAYS, end)).union(
            DateRange(end.replace(day=1), end)
        )

        collection = self._collector.collect(fetch_period)
        records = collection.records
        warnings = list(collection.warnings)
        if project:
            records = ProjectFilter(project).apply(records, collection.directory)
            if collection.records and not records:
                warnings.append(f"no project or workspace matched {project!r}")

        daily = daily_totals(records)
        summary = summarize(records, period)
        window_records = [r for r in records if r.day in period]
        spikes = self._spikes.detect(window_records, summary)
        month = self._forecaster.forecast(daily, end)
        recent = trend(daily, end)
        insights = self._insights.run(InsightContext(summary, recent, month, spikes, budget, collection.directory))

        return Dashboard(
            period=period,
            summary=summary,
            trend=recent,
            forecast=month,
            spikes=spikes,
            insights=insights,
            records=window_records,
            sources=collection.sources,
            errors=collection.errors,
            budget=budget,
            directory=collection.directory,
            warnings=warnings,
            project_filter=project,
        )
