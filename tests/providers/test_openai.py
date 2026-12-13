from datetime import date
from decimal import Decimal

import httpx
import pytest

from llm_spend.domain import CostKind, DateRange, MissingCredentialsError, ProviderError
from llm_spend.providers.openai import OpenAICostProvider, normalize_kind, parse_costs_page

DEC_2 = 1764633600  # 2025-12-02 00:00 UTC


def page(results, *, has_more=False, next_page=None):
    return {
        "object": "page",
        "data": [{"object": "bucket", "start_time": DEC_2, "end_time": DEC_2 + 86400, "results": results}],
        "has_more": has_more,
        "next_page": next_page,
    }


def result(value, line_item, project_id=None, api_key_id=None, **extra):
    return {
        "object": "organization.costs.result",
        "amount": {"value": value, "currency": "usd"},
        "line_item": line_item,
        "project_id": project_id,
        "api_key_id": api_key_id,
        **extra,
    }


def test_parse_maps_line_items_and_skips_zero():
    recs = parse_costs_page(page([result(1.5, "gpt-5-mini, input"), result(0, "gpt-5, output")]))
    assert len(recs) == 1
    r = recs[0]
    assert (r.day, r.model, r.kind, r.usd) == (date(2025, 12, 2), "gpt-5-mini", CostKind.INPUT, Decimal("1.5"))


@pytest.mark.parametrize(
    ("detail", "kind"),
    [
        ("input", CostKind.INPUT),
        ("output", CostKind.OUTPUT),
        ("cached input", CostKind.CACHE_READ),
        ("input_tokens", CostKind.INPUT),
        ("output_tokens", CostKind.OUTPUT),
        ("cached_input_tokens", CostKind.CACHE_READ),
        ("input_cache_write_tokens", CostKind.CACHE_WRITE),
        ("web search tool calls", CostKind.TOOLS),
        ("fine-tuning", CostKind.OTHER),
    ],
)
def test_normalize_kind(detail, kind):
    assert normalize_kind(detail) is kind


def test_fetch_follows_pagination_and_sends_key():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "page=p2" in str(request.url):
            return httpx.Response(200, json=page([result(2, "gpt-5, output")]))
        return httpx.Response(200, json=page([result(1, "gpt-5, input")], has_more=True, next_page="p2"))

    provider = OpenAICostProvider("sk-admin-x", client=httpx.Client(transport=httpx.MockTransport(handler)))
    recs = provider.fetch(DateRange(date(2025, 12, 2), date(2025, 12, 2)))

    assert [r.usd for r in recs] == [Decimal(1), Decimal(2)]
    assert len(seen) == 2
    assert seen[0].headers["authorization"] == "Bearer sk-admin-x"


def test_fetch_without_key_raises_missing_credentials():
    with pytest.raises(MissingCredentialsError):
        OpenAICostProvider(None).fetch(DateRange(date(2025, 12, 2), date(2025, 12, 2)))


def test_http_401_becomes_provider_error():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    with pytest.raises(ProviderError, match="admin key"):
        OpenAICostProvider("bad", client=client).fetch(DateRange(date(2025, 12, 2), date(2025, 12, 2)))


def test_parse_keeps_project_and_key():
    [r] = parse_costs_page(page([result(2, "gpt-5, output", "proj_a", "key_1")]))
    assert (r.project_id, r.api_key_id) == ("proj_a", "key_1")


def test_fetch_groups_by_project_and_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=page([]))

    provider = OpenAICostProvider("k", client=httpx.Client(transport=httpx.MockTransport(handler)))
    provider.fetch(DateRange(date(2025, 12, 2), date(2025, 12, 2)))
    assert seen[0].url.params.get_list("group_by") == ["line_item", "project_id", "api_key_id"]


def test_directory_walks_projects_and_their_keys_with_pagination():
    def handler(request):
        path, params = request.url.path, request.url.params
        if path.endswith("/projects") and "after" not in params:
            return httpx.Response(
                200, json={"data": [{"id": "proj_a", "name": "Alpha"}], "has_more": True, "last_id": "proj_a"}
            )
        if path.endswith("/projects"):
            return httpx.Response(200, json={"data": [{"id": "proj_b", "name": "Beta"}], "has_more": False})
        if path.endswith("/proj_a/api_keys"):
            return httpx.Response(200, json={"data": [{"id": "key_1", "name": "prod"}], "has_more": False})
        return httpx.Response(200, json={"data": [{"id": "key_2", "redacted_value": "sk-...abcd"}], "has_more": False})

    provider = OpenAICostProvider("k", client=httpx.Client(transport=httpx.MockTransport(handler)))
    names = provider.directory()
    assert names.projects == {"proj_a": "Alpha", "proj_b": "Beta"}
    assert names.api_keys == {"key_1": "prod", "key_2": "sk-...abcd"}


@pytest.mark.parametrize(
    ("token_type", "kind"),
    [
        ("input", CostKind.INPUT),
        ("output", CostKind.OUTPUT),
        ("input_cached", CostKind.CACHE_READ),
        ("input_cache_write_30m", CostKind.CACHE_WRITE),
        ("input_cache_write_12h", CostKind.CACHE_WRITE),
    ],
)
def test_token_type_field_wins_over_line_item(token_type, kind):
    assert normalize_kind("something unrelated", token_type) is kind


def test_parse_uses_documented_result_shape():
    # Shape from the API reference: model and token_type are their own fields.
    [r] = parse_costs_page(
        page([result(0.06, "gpt-6.3-astra, input_tokens", model="gpt-6.3-astra", token_type="input")])
    )
    assert (r.model, r.kind) == ("gpt-6.3-astra", CostKind.INPUT)


def test_directory_asks_for_revoked_keys_too():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path.endswith("/projects"):
            return httpx.Response(200, json={"data": [{"id": "proj_a", "name": "Alpha"}], "has_more": False})
        return httpx.Response(200, json={"data": [], "has_more": False})

    OpenAICostProvider("k", client=httpx.Client(transport=httpx.MockTransport(handler))).directory()
    keys_call = seen[1].url.params
    assert (keys_call["status"], keys_call["owner_project_access"]) == ("all", "any")
