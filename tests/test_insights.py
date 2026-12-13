from datetime import date
from decimal import Decimal

from conftest import flat

from llm_spend.analysis import (
    Insight,
    InsightContext,
    InsightEngine,
    MonthForecast,
    Severity,
    Spike,
    Trend,
    summarize,
)
from llm_spend.analysis.insights import (
    BudgetRule,
    DominantModelRule,
    LowCacheUsageRule,
    OutputHeavyRule,
    SpikeRule,
    WeekOverWeekRule,
)
from llm_spend.domain import CostKind, DateRange

PERIOD = DateRange.last_n_days(30, date(2026, 12, 9))


def ctx(records=None, *, last=70, prev=70, projected=1000, budget=None, spikes=()):
    records = records if records is not None else flat(PERIOD, 10)
    return InsightContext(
        summary=summarize(records, PERIOD),
        trend=Trend(Decimal(last), Decimal(prev)),
        forecast=MonthForecast(date(2026, 12, 1), Decimal(500), Decimal(projected)),
        spikes=list(spikes),
        budget=None if budget is None else Decimal(budget),
    )


def messages(rule, c):
    return [i.message for i in rule.evaluate(c)]


def test_budget_rule_critical_when_over():
    [insight] = BudgetRule().evaluate(ctx(projected=1200, budget=1000))
    assert insight.severity is Severity.CRITICAL


def test_budget_rule_ok_when_under_and_silent_without_budget():
    assert [i.severity for i in BudgetRule().evaluate(ctx(projected=800, budget=1000))] == [Severity.OK]
    assert messages(BudgetRule(), ctx()) == []


def test_week_over_week_rule_threshold():
    assert messages(WeekOverWeekRule(), ctx(last=110, prev=100)) == []
    [up] = WeekOverWeekRule().evaluate(ctx(last=150, prev=100))
    assert up.severity is Severity.WARNING and "up 50%" in up.message


def test_dominant_model_rule():
    records = flat(PERIOD, 90, model="big") + flat(PERIOD, 10, model="small")
    assert "big is 90%" in messages(DominantModelRule(), ctx(records))[0]


def test_output_heavy_and_low_cache_rules():
    records = flat(PERIOD, 60, kind=CostKind.OUTPUT) + flat(PERIOD, 35) + flat(PERIOD, 5, kind=CostKind.CACHE_READ)
    c = ctx(records)
    assert messages(OutputHeavyRule(), c)
    assert "5%" in messages(LowCacheUsageRule(), c)[0]


def test_spike_rule_limits_count():
    spikes = [Spike(date(2026, 12, d), Decimal(100), Decimal(10), "m") for d in (1, 2, 3)]
    assert len(messages(SpikeRule(max_reported=2), ctx(spikes=spikes))) == 2


def test_engine_orders_by_severity_and_accepts_custom_rules():
    class Always:
        def __init__(self, severity):
            self.severity = severity

        def evaluate(self, _ctx):
            yield Insight(self.severity, self.severity.name)

    engine = InsightEngine([Always(Severity.INFO), Always(Severity.CRITICAL), Always(Severity.OK)])
    assert [i.message for i in engine.run(ctx())] == ["CRITICAL", "INFO", "OK"]


def test_engine_handles_no_spend_and_nothing_found():
    assert "No spend" in InsightEngine().run(ctx([]))[0].message
    assert "steady" in InsightEngine([]).run(ctx())[0].message
