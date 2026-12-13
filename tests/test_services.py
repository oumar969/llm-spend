from datetime import date, timedelta
from decimal import Decimal

from conftest import TODAY, FakeProvider, flat

from llm_spend.domain import DateRange, MissingCredentialsError
from llm_spend.services import CostCollector, DashboardService

YESTERDAY = TODAY - timedelta(days=1)


def test_collector_keeps_going_when_one_provider_fails():
    ok = FakeProvider("ok", flat(DateRange.last_n_days(3, YESTERDAY), 5))
    broken = FakeProvider("broken", error=MissingCredentialsError("broken", "no key"))
    result = CostCollector([broken, ok]).collect(DateRange.last_n_days(3, YESTERDAY))
    assert result.sources == ["ok"]
    assert result.errors == {"broken": "no key"}
    assert len(result.records) == 3


def test_dashboard_ends_yesterday_and_fetches_enough_history(clock):
    provider = FakeProvider("p", flat(DateRange.last_n_days(60, YESTERDAY), 10))
    d = DashboardService(CostCollector([provider]), clock).build(days=3, budget=Decimal(100))

    assert d.period == DateRange.last_n_days(3, YESTERDAY)
    assert d.summary.total == 30
    # fetched 14 days for the trend (more than the 3 shown, and more than Dec 1-9)
    assert provider.calls[0].start == YESTERDAY - timedelta(days=13)
    assert d.trend.previous_7_days == 70
    assert d.over_budget  # 90 so far + 10/day * 22 days > 100
    assert all(r.day in d.period for r in d.records)


def test_dashboard_without_any_working_provider(clock):
    broken = FakeProvider("x", error=MissingCredentialsError("x", "no key"))
    d = DashboardService(CostCollector([broken]), clock).build(days=7)
    assert not d.has_data_source
    assert d.errors == {"x": "no key"}


def test_forecast_covers_whole_month_even_for_short_periods(clock):
    provider = FakeProvider("p", flat(DateRange(date(2026, 12, 1), YESTERDAY), 10))
    d = DashboardService(CostCollector([provider]), clock).build(days=2)
    assert d.forecast.month_to_date == 90
