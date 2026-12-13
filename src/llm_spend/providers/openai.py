"""OpenAI adapter for the Costs API (GET /v1/organization/costs), plus the
Projects API for project and API key names.

Needs an admin key (sk-admin-...): Organization settings -> Admin keys.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from ..clock import Clock
from ..config import Settings
from ..domain import CostKind, CostRecord, DateRange, Directory, MissingCredentialsError, ProviderError

BASE_URL = "https://api.openai.com/v1/organization"
COSTS_URL = f"{BASE_URL}/costs"
PROJECTS_URL = f"{BASE_URL}/projects"
MAX_BUCKETS_PER_PAGE = 180
LIST_PAGE_SIZE = 100

# The `token_type` field on each cost result (input, output, input_cached,
# input_cache_write_30m, input_cache_write_12h, total).
_KIND_BY_TOKEN_TYPE = {
    "input": CostKind.INPUT,
    "output": CostKind.OUTPUT,
    "input_cached": CostKind.CACHE_READ,
}


def normalize_kind(detail: str, token_type: str | None = None) -> CostKind:
    """Map a cost result to a CostKind.

    Prefers the `token_type` field. Falls back to the text after the comma in
    `line_item`, e.g. "input_tokens", "cached input", "web search tool calls".
    """
    if token_type:
        t = token_type.strip().lower()
        if t in _KIND_BY_TOKEN_TYPE:
            return _KIND_BY_TOKEN_TYPE[t]
        if t.startswith("input_cache_write"):
            return CostKind.CACHE_WRITE
    d = detail.strip().lower().replace("_", " ")
    if "cache" in d or "cached" in d:
        return CostKind.CACHE_WRITE if "write" in d else CostKind.CACHE_READ
    if "search" in d or "tool" in d or "interpreter" in d:
        return CostKind.TOOLS
    words = d.removesuffix(" tokens")
    if words == "input":
        return CostKind.INPUT
    if words == "output":
        return CostKind.OUTPUT
    return CostKind.OTHER


def split_line_item(line_item: str | None) -> tuple[str, str]:
    """'gpt-5-mini-2026-03-01, input' -> ('gpt-5-mini-2026-03-01', 'input')."""
    if not line_item:
        return "unknown", ""
    model, _, detail = line_item.partition(",")
    return model.strip() or "unknown", detail.strip()


def _to_decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except InvalidOperation:
        return Decimal(0)


def parse_costs_page(payload: dict[str, Any]) -> list[CostRecord]:
    records: list[CostRecord] = []
    for bucket in payload.get("data", []):
        day = datetime.fromtimestamp(bucket["start_time"], tz=timezone.utc).date()
        for result in bucket.get("results", []):
            usd = _to_decimal((result.get("amount") or {}).get("value"))
            if not usd:
                continue
            model, detail = split_line_item(result.get("line_item"))
            records.append(
                CostRecord(
                    day=day,
                    provider=OpenAICostProvider.NAME,
                    model=result.get("model") or model,
                    kind=normalize_kind(detail, result.get("token_type")),
                    usd=usd,
                    detail=result.get("line_item") or "",
                    project_id=result.get("project_id"),
                    api_key_id=result.get("api_key_id"),
                )
            )
    return records


def _unix(d: date) -> int:
    return int(datetime.combine(d, time.min, tzinfo=timezone.utc).timestamp())


class OpenAICostProvider:
    """Implements both `CostProvider` and `DirectorySource`."""

    NAME = "openai"

    def __init__(self, api_key: str | None, client: httpx.Client | None = None) -> None:
        self._api_key = api_key
        self._client = client  # injected in tests; created per call otherwise

    @classmethod
    def from_settings(cls, settings: Settings, _clock: Clock) -> OpenAICostProvider:
        return cls(settings.openai_admin_key)

    @property
    def name(self) -> str:
        return self.NAME

    # -- CostProvider -------------------------------------------------------

    def fetch(self, period: DateRange) -> list[CostRecord]:
        params: dict[str, Any] = {
            "start_time": _unix(period.start),
            "end_time": _unix(period.end + timedelta(days=1)),  # exclusive
            "bucket_width": "1d",
            "group_by": ["line_item", "project_id", "api_key_id"],
            "limit": MAX_BUCKETS_PER_PAGE,
        }
        records: list[CostRecord] = []
        with self._session() as client:
            while True:
                payload = self._get(client, COSTS_URL, params)
                records.extend(parse_costs_page(payload))
                if not payload.get("has_more") or not payload.get("next_page"):
                    return records
                params["page"] = payload["next_page"]

    # -- DirectorySource ----------------------------------------------------

    def directory(self) -> Directory:
        projects: dict[str, str] = {}
        keys: dict[str, str] = {}
        with self._session() as client:
            for project in self._list(client, PROJECTS_URL, {"include_archived": "true"}):
                projects[project["id"]] = project.get("name") or project["id"]
                # status=all and owner_project_access=any: revoked keys and keys of people
                # who left still have spend in the history, and should keep their names.
                key_params = {"status": "all", "owner_project_access": "any"}
                for key in self._list(client, f"{PROJECTS_URL}/{project['id']}/api_keys", key_params):
                    keys[key["id"]] = key.get("name") or key.get("redacted_value") or key["id"]
        return Directory(projects, keys)

    # -- HTTP plumbing ------------------------------------------------------

    @contextmanager
    def _session(self) -> Iterator[httpx.Client]:
        if not self._api_key:
            raise MissingCredentialsError(self.NAME, "OPENAI_ADMIN_KEY is not set (needs an sk-admin-... key)")
        if self._client is not None:
            yield self._client
            return
        with httpx.Client(timeout=30, transport=httpx.HTTPTransport(retries=2)) as client:
            yield client

    def _list(self, client: httpx.Client, url: str, params: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """Walk a cursor-paginated list endpoint (`after` / `last_id`)."""
        query = {**params, "limit": LIST_PAGE_SIZE}
        while True:
            payload = self._get(client, url, query)
            yield from payload.get("data", [])
            if not payload.get("has_more") or not payload.get("last_id"):
                return
            query["after"] = payload["last_id"]

    def _get(self, client: httpx.Client, url: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = client.get(url, params=params, headers={"Authorization": f"Bearer {self._api_key}"})
        except httpx.HTTPError as exc:
            raise ProviderError(self.NAME, f"could not reach the OpenAI API: {exc}") from exc
        if resp.status_code in (401, 403):
            raise ProviderError(self.NAME, "OpenAI rejected the key (these endpoints need an admin key)")
        if resp.status_code != 200:
            raise ProviderError(self.NAME, f"OpenAI API returned {resp.status_code}: {resp.text[:200]}")
        return resp.json()
