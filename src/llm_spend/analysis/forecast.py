"""Month-end forecasting behind a Strategy interface, so a smarter model
(seasonality, regression...) can replace the run-rate one without touching
callers."""

from __future__ import annotations

import calendar
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from ..domain import DateRange
from .aggregation import sum_range


@dataclass(frozen=True)
class MonthForecast:
    month: date  # first day of the month
    month_to_date: Decimal
    projected: Decimal

    def exceeds(self, budget: Decimal | None) -> bool:
        return budget is not None and self.projected > budget


class Forecaster(Protocol):
    def forecast(self, daily: Mapping[date, Decimal], as_of: date) -> MonthForecast: ...


@dataclass(frozen=True)
class RunRateForecaster:
    """Month-to-date spend plus the recent daily average for each remaining day."""

    lookback_days: int = 7

    def forecast(self, daily: Mapping[date, Decimal], as_of: date) -> MonthForecast:
        month_start = as_of.replace(day=1)
        days_in_month = calendar.monthrange(as_of.year, as_of.month)[1]
        mtd = sum_range(daily, DateRange(month_start, as_of))
        run_rate = sum_range(daily, DateRange.last_n_days(self.lookback_days, as_of)) / self.lookback_days
        return MonthForecast(month_start, mtd, mtd + run_rate * (days_in_month - as_of.day))
