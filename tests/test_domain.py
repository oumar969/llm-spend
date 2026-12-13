from datetime import date

import pytest

from llm_spend.config import Settings
from llm_spend.domain import DateRange


def test_last_n_days_is_inclusive():
    r = DateRange.last_n_days(7, date(2026, 12, 9))
    assert r.start == date(2026, 12, 3)
    assert r.days == 7
    assert date(2026, 12, 9) in r
    assert date(2026, 12, 2) not in r


def test_rejects_reversed_range():
    with pytest.raises(ValueError):
        DateRange(date(2026, 1, 2), date(2026, 1, 1))


def test_split_covers_range_without_gaps_or_overlap():
    r = DateRange(date(2026, 1, 1), date(2026, 3, 15))
    parts = list(r.split(31))
    assert parts[0] == DateRange(date(2026, 1, 1), date(2026, 1, 31))
    assert parts[-1].end == r.end
    assert all(p.days <= 31 for p in parts)
    assert sum(p.days for p in parts) == r.days


def test_union():
    a = DateRange(date(2026, 1, 5), date(2026, 1, 10))
    b = DateRange(date(2026, 1, 1), date(2026, 1, 7))
    assert a.union(b) == DateRange(date(2026, 1, 1), date(2026, 1, 10))


def test_settings_from_env_ignores_empty_values():
    s = Settings.from_env({"OPENAI_ADMIN_KEY": "", "ANTHROPIC_ADMIN_KEY": "k"})
    assert s.openai_admin_key is None
    assert s.anthropic_admin_key == "k"
