from datetime import date, timedelta
from decimal import Decimal

from conftest import flat, rec

from llm_spend.analysis import MedianSpikeDetector, RunRateForecaster, daily_totals, summarize, trend
from llm_spend.domain import CostKind, DateRange
from llm_spend.providers import DemoCostProvider

END = date(2026, 12, 9)
PERIOD = DateRange.last_n_days(30, END)


def test_summary_totals_groupings_and_order():
    records = flat(PERIOD, 10, model="small") + flat(PERIOD, 20, model="big", kind=CostKind.OUTPUT)
    s = summarize(records, PERIOD)
    assert s.total == Decimal(900)
    assert [m.model for m in s.by_model] == ["big", "small"]
    assert list(s.by_kind) == [CostKind.OUTPUT, CostKind.INPUT]
    assert len(s.by_day) == 30


def test_summary_ignores_records_outside_period():
    s = summarize([rec(PERIOD.start - timedelta(days=1), 999)], PERIOD)
    assert s.total == 0


def test_summary_uses_exact_decimal_arithmetic():
    s = summarize([rec(END, "0.1"), rec(END, "0.2")], PERIOD)
    assert s.total == Decimal("0.3")  # 0.1 + 0.2 != 0.3 with floats


def test_trend_week_over_week():
    records = flat(DateRange.last_n_days(7, END), 20) + flat(DateRange.last_n_days(7, END - timedelta(days=7)), 10)
    t = trend(daily_totals(records), END)
    assert t.last_7_days == 140
    assert t.week_over_week_pct == 100.0


def test_trend_without_previous_week_has_no_percentage():
    t = trend(daily_totals(flat(DateRange.last_n_days(7, END), 5)), END)
    assert t.week_over_week_pct is None


def test_run_rate_forecast():
    f = RunRateForecaster().forecast(daily_totals(flat(PERIOD, 10)), END)
    assert f.month == date(2026, 12, 1)
    assert f.month_to_date == 90  # Dec 1-9
    assert f.projected == 90 + 10 * 22
    assert f.exceeds(Decimal(200))
    assert not f.exceeds(None)


def test_spike_detector_finds_day_and_driver():
    spike_day = END - timedelta(days=3)
    records = [*flat(PERIOD, 10, model="steady"), rec(spike_day, 50, model="runaway")]
    s = summarize(records, PERIOD)
    spikes = MedianSpikeDetector().detect(records, s)
    assert [(sp.day, sp.driver) for sp in spikes] == [(spike_day, "runaway")]


def test_spike_detector_quiet_on_flat_spend():
    records = flat(PERIOD, 10)
    assert MedianSpikeDetector().detect(records, summarize(records, PERIOD)) == []


def test_demo_data_contains_a_detectable_spike():
    records = DemoCostProvider().fetch(PERIOD)
    s = summarize(records, PERIOD)
    spikes = MedianSpikeDetector().detect(records, s)
    assert spikes and spikes[0].driver == "claude-opus-5-5"
