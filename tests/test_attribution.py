"""Spend per project/workspace and API key: domain, analysis, service, CLI."""

from datetime import timedelta
from decimal import Decimal

from conftest import TODAY, FakeNamedProvider, FakeProvider, flat, rec
from test_cli import run

from llm_spend.analysis import InsightContext, MedianSpikeDetector, MonthForecast, ProjectFilter, Trend, summarize
from llm_spend.analysis.insights import SpikeRule, TopApiKeyRule
from llm_spend.domain import NO_API_KEY, NO_PROJECT, DateRange, Directory, ProviderError
from llm_spend.services import CostCollector, DashboardService

YESTERDAY = TODAY - timedelta(days=1)
PERIOD = DateRange.last_n_days(30, YESTERDAY)
NAMES = Directory({"proj_a": "Alpha", "proj_b": "Beta"}, {"key_1": "prod", "key_2": "batch"})


# -- Directory --------------------------------------------------------------


def test_directory_labels_and_fallbacks():
    assert NAMES.project_name("proj_a") == "Alpha"
    assert NAMES.project_name(None) == NO_PROJECT
    assert NAMES.api_key_name(None) == NO_API_KEY
    assert NAMES.api_key_name("apikey_0123456789abcdef").startswith("apikey_0123456")  # unknown: shortened ID


def test_directory_merge_and_matching():
    merged = NAMES.merge(Directory({"wrkspc_x": "Gamma"}))
    assert merged.project_name("wrkspc_x") == "Gamma"
    assert merged.matching_project_ids("alpha") == {"proj_a"}
    assert merged.matching_project_ids("PROJ_B") == {"proj_b"}


# -- aggregation ------------------------------------------------------------


def test_summary_ranks_projects_and_keys():
    records = flat(PERIOD, 10, project="proj_a", key="key_1") + flat(PERIOD, 30, project="proj_b", key="key_2")
    s = summarize(records, PERIOD)
    assert [p.project_id for p in s.by_project] == ["proj_b", "proj_a"]
    assert s.by_api_key[0].api_key_id == "key_2"
    assert s.by_api_key[0].project_id == "proj_b"
    assert s.has_attribution


def test_key_used_in_two_projects_is_shown_under_the_larger_one():
    records = flat(PERIOD, 1, project="proj_a", key="key_1") + flat(PERIOD, 5, project="proj_b", key="key_1")
    assert summarize(records, PERIOD).by_api_key[0].project_id == "proj_b"


def test_no_attribution_without_ids():
    assert not summarize(flat(PERIOD, 10), PERIOD).has_attribution


# -- spikes and insights ----------------------------------------------------


def test_spike_names_the_api_key_behind_it():
    day = YESTERDAY - timedelta(days=4)
    records = [*flat(PERIOD, 10, model="m", key="key_1"), rec(day, 80, model="m", key="key_2")]
    [spike] = MedianSpikeDetector().detect(records, summarize(records, PERIOD))
    assert spike.driver_api_key == "key_2"

    ctx = _ctx(records, spikes=[spike])
    [insight] = SpikeRule().evaluate(ctx)
    assert "via key batch" in insight.message


def test_top_api_key_rule():
    records = flat(PERIOD, 60, project="proj_a", key="key_1") + flat(PERIOD, 40, project="proj_b", key="key_2")
    [insight] = TopApiKeyRule().evaluate(_ctx(records))
    assert insight.message == "API key prod (Alpha) is 60% of all spend."


def test_top_api_key_rule_silent_for_a_single_key():
    assert list(TopApiKeyRule().evaluate(_ctx(flat(PERIOD, 10, key="key_1")))) == []


def _ctx(records, spikes=()):
    return InsightContext(
        summarize(records, PERIOD),
        Trend(Decimal(0), Decimal(0)),
        MonthForecast(YESTERDAY.replace(day=1), Decimal(0), Decimal(0)),
        list(spikes),
        directory=NAMES,
    )


# -- filter -----------------------------------------------------------------


def test_project_filter_by_name_or_raw_id():
    records = [rec(YESTERDAY, 1, project="proj_a"), rec(YESTERDAY, 2, project="proj_b"), rec(YESTERDAY, 3)]
    assert [r.usd for r in ProjectFilter("alpha").apply(records, NAMES)] == [1]
    assert [r.usd for r in ProjectFilter("proj_b").apply(records, Directory())] == [2]
    assert ProjectFilter("nope").apply(records, NAMES) == []


# -- service ----------------------------------------------------------------


def test_collector_loads_names_only_when_data_has_ids():
    with_ids = FakeNamedProvider("a", flat(PERIOD, 1, project="proj_a"), NAMES)
    without_ids = FakeNamedProvider("b", flat(PERIOD, 1), Directory({"x": "X"}))
    result = CostCollector([with_ids, without_ids]).collect(PERIOD)
    assert result.directory.project_name("proj_a") == "Alpha"
    assert (with_ids.directory_calls, without_ids.directory_calls) == (1, 0)


def test_failed_name_lookup_is_a_warning_not_an_error():
    provider = FakeNamedProvider(
        "a", flat(PERIOD, 1, project="proj_a"), directory_error=ProviderError("a", "403 forbidden")
    )
    result = CostCollector([provider]).collect(PERIOD)
    assert result.sources == ["a"] and not result.errors
    assert "could not load project/key names" in result.warnings[0]


def test_plain_cost_provider_needs_no_directory():
    result = CostCollector([FakeProvider("p", flat(PERIOD, 1, project="proj_a"))]).collect(PERIOD)
    assert result.directory == Directory()


def test_dashboard_project_filter(clock):
    records = flat(PERIOD, 10, project="proj_a") + flat(PERIOD, 90, project="proj_b")
    service = DashboardService(CostCollector([FakeNamedProvider("p", records, NAMES)]), clock)
    d = service.build(days=30, project="Alpha")
    assert d.summary.total == 300
    assert d.project_filter == "Alpha"

    missing = service.build(days=30, project="Nope")
    assert missing.summary.total == 0
    assert "no project or workspace matched" in missing.warnings[0]


# -- CLI ----------------------------------------------------------------------


def test_cli_demo_shows_attribution(clock):
    _, out = run(["demo"], clock)
    assert "By project / workspace" in out and "Top API keys" in out
    assert "via key backfill-job" in out


def test_cli_project_filter(clock):
    _, out = run(["demo", "--project", "Search"], clock)
    assert "project: Search" in out
    assert "claude-opus" not in out  # Search is an OpenAI project
