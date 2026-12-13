from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from llm_spend.domain import CostKind, DateRange, MissingCredentialsError
from llm_spend.providers.anthropic import AnthropicCostProvider, normalize_kind, row_to_record


def row(
    day="2026-09-01T00:00:00Z",
    model="claude-opus-5-5",
    cost_type="tokens",
    token_type="output_tokens",
    cents="41280.000000",
    workspace_id="wrkspc_1",
    api_key_id="apikey_1",
):
    return SimpleNamespace(
        starting_at=day,
        group=SimpleNamespace(
            model=model, cost_type=cost_type, token_type=token_type, workspace_id=workspace_id, api_key_id=api_key_id
        ),
        cost=SimpleNamespace(amount=cents),
    )


class FakeCostAPI:
    """Mimics client.beta.organization.analytics.cost.list."""

    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def list(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self.rows)


class FakeListAPI:
    def __init__(self, items):
        self.items = items
        self.calls = []

    def list(self, **kwargs):
        self.calls.append(kwargs)
        return iter(self.items)


def fake_client(api, workspaces=(), api_keys=()):
    org = SimpleNamespace(
        analytics=SimpleNamespace(cost=api),
        workspaces=FakeListAPI(list(workspaces)),
        api_keys=FakeListAPI(list(api_keys)),
    )
    return SimpleNamespace(beta=SimpleNamespace(organization=org))


def test_row_converts_cents_to_dollars_exactly():
    r = row_to_record(row())
    assert r.usd == Decimal("412.80")
    assert r.kind is CostKind.OUTPUT
    assert r.day == date(2026, 9, 1)


@pytest.mark.parametrize(
    ("cost_type", "token_type", "kind"),
    [
        ("tokens", "uncached_input_tokens", CostKind.INPUT),
        ("tokens", "cache_read_input_tokens", CostKind.CACHE_READ),
        ("tokens", "cache_creation.ephemeral_5m_input_tokens", CostKind.CACHE_WRITE),
        ("web_search", None, CostKind.TOOLS),
        ("session_usage", None, CostKind.OTHER),
    ],
)
def test_normalize_kind(cost_type, token_type, kind):
    assert normalize_kind(cost_type, token_type) is kind


def test_long_range_is_split_into_31_day_requests(clock):
    api = FakeCostAPI([])
    provider = AnthropicCostProvider(None, clock, client=fake_client(api))
    provider.fetch(DateRange(date(2026, 9, 1), date(2026, 11, 30)))
    assert len(api.calls) == 3
    assert api.calls[0]["starting_at"] == "2026-09-01T00:00:00Z"
    assert api.calls[0]["ending_at"] == "2026-10-02T00:00:00Z"  # exclusive end
    assert api.calls[-1]["ending_at"] == "2026-12-01T00:00:00Z"


def test_range_is_clipped_to_what_the_api_serves(clock):
    provider = AnthropicCostProvider("k", clock)
    served = provider.available_range(DateRange(date(2025, 6, 1), date(2026, 1, 10)))
    assert served == DateRange(date(2026, 1, 1), date(2026, 1, 10))
    assert provider.available_range(DateRange(date(2025, 6, 1), date(2025, 7, 1))) is None


def test_missing_key_raises(clock):
    with pytest.raises(MissingCredentialsError):
        AnthropicCostProvider(None, clock).fetch(DateRange(date(2026, 9, 1), date(2026, 9, 2)))


def test_row_keeps_workspace_and_api_key():
    r = row_to_record(row())
    assert (r.project_id, r.api_key_id) == ("wrkspc_1", "apikey_1")


def test_fetch_groups_by_workspace_and_key(clock):
    api = FakeCostAPI([row()])
    AnthropicCostProvider(None, clock, client=fake_client(api)).fetch(DateRange(date(2026, 9, 1), date(2026, 9, 1)))
    assert {"model", "workspace_id", "api_key_id"} <= set(api.calls[0]["group_by"])


def test_directory_reads_workspaces_including_default_and_keys(clock):
    client = fake_client(
        FakeCostAPI([]),
        workspaces=[SimpleNamespace(id="wrkspc_1", name="Default"), SimpleNamespace(id="wrkspc_2", name="Data")],
        api_keys=[SimpleNamespace(id="apikey_1", name="prod")],
    )
    names = AnthropicCostProvider(None, clock, client=client).directory()
    assert names.project_name("wrkspc_2") == "Data"
    assert names.api_key_name("apikey_1") == "prod"
    assert client.beta.organization.workspaces.calls[0]["include_default"] is True
