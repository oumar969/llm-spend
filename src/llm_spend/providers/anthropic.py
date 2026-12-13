"""Anthropic adapter for the Usage and Cost Analytics API (beta), through the
official SDK (client.beta.organization.analytics.cost.list), plus the
workspaces and API keys endpoints for names.

Needs an Admin API key (sk-ant-admin...): Claude Console -> Settings -> Admin keys.

API rules handled here:
- data starts on 2026-01-01 and goes back at most 365 days -> the range is clipped
- one request spans at most 31 days -> longer ranges are split
- amounts are decimal strings in cents -> divided by 100
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import anthropic

from ..clock import Clock
from ..config import Settings
from ..domain import CostKind, CostRecord, DateRange, Directory, MissingCredentialsError, ProviderError

EARLIEST_DATA = date(2026, 1, 1)
MAX_LOOKBACK_DAYS = 365
MAX_SPAN_DAYS = 31
CENTS_PER_DOLLAR = Decimal(100)

_TOKEN_KINDS = {
    "uncached_input_tokens": CostKind.INPUT,
    "output_tokens": CostKind.OUTPUT,
    "cache_read_input_tokens": CostKind.CACHE_READ,
}


def normalize_kind(cost_type: str | None, token_type: str | None) -> CostKind:
    if token_type:
        if token_type in _TOKEN_KINDS:
            return _TOKEN_KINDS[token_type]
        if token_type.startswith("cache_creation"):
            return CostKind.CACHE_WRITE
    if cost_type in ("web_search", "code_execution"):
        return CostKind.TOOLS
    return CostKind.OTHER


def _iso(d: date) -> str:
    return f"{d.isoformat()}T00:00:00Z"


def _to_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()


def row_to_record(row: Any) -> CostRecord | None:
    usd = Decimal(str(row.cost.amount)) / CENTS_PER_DOLLAR
    if not usd:
        return None
    group = row.group
    cost_type = getattr(group, "cost_type", None)
    token_type = getattr(group, "token_type", None)
    return CostRecord(
        day=_to_date(row.starting_at),
        provider=AnthropicCostProvider.NAME,
        model=group.model or "other",
        kind=normalize_kind(cost_type, token_type),
        usd=usd,
        detail=" / ".join(x for x in (cost_type, token_type) if x),
        project_id=getattr(group, "workspace_id", None),
        api_key_id=getattr(group, "api_key_id", None),
    )


class AnthropicCostProvider:
    """Implements both `CostProvider` and `DirectorySource`."""

    NAME = "anthropic"

    def __init__(self, api_key: str | None, clock: Clock, client: Any | None = None) -> None:
        self._api_key = api_key
        self._clock = clock
        self._client = client  # injected in tests

    @classmethod
    def from_settings(cls, settings: Settings, clock: Clock) -> AnthropicCostProvider:
        return cls(settings.anthropic_admin_key, clock)

    @property
    def name(self) -> str:
        return self.NAME

    def available_range(self, period: DateRange) -> DateRange | None:
        """The part of `period` the API can serve, or None."""
        floor = max(EARLIEST_DATA, self._clock.today() - timedelta(days=MAX_LOOKBACK_DAYS - 1))
        start = max(period.start, floor)
        return DateRange(start, period.end) if start <= period.end else None

    # -- CostProvider -------------------------------------------------------

    def fetch(self, period: DateRange) -> list[CostRecord]:
        org = self._organization()
        served = self.available_range(period)
        if served is None:
            return []
        records: list[CostRecord] = []
        with self._translate_errors():
            for window in served.split(MAX_SPAN_DAYS):
                rows = org.analytics.cost.list(
                    starting_at=_iso(window.start),
                    ending_at=_iso(window.end + timedelta(days=1)),  # exclusive
                    time_bucket_width="1d",
                    group_by=["model", "workspace_id", "api_key_id", "cost_type", "token_type"],
                    limit=1000,
                )
                for row in rows:  # the SDK follows next_page for us
                    record = row_to_record(row)
                    if record:
                        records.append(record)
        return records

    # -- DirectorySource ----------------------------------------------------

    def directory(self) -> Directory:
        org = self._organization()
        with self._translate_errors():
            workspaces = {w.id: w.name for w in org.workspaces.list(include_default=True, include_archived=True)}
            keys = {k.id: k.name for k in org.api_keys.list()}
        return Directory(workspaces, keys)

    # -- SDK plumbing -------------------------------------------------------

    def _organization(self) -> Any:
        if self._client is None and not self._api_key:
            raise MissingCredentialsError(self.NAME, "ANTHROPIC_ADMIN_KEY is not set (needs an sk-ant-admin... key)")
        client = self._client or anthropic.Anthropic(api_key=self._api_key)
        return client.beta.organization

    @contextmanager
    def _translate_errors(self) -> Iterator[None]:
        """Turn SDK exceptions into ProviderError, most specific first."""
        try:
            yield
        except anthropic.AuthenticationError as exc:
            raise ProviderError(self.NAME, "Anthropic rejected the key (these endpoints need an Admin key)") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderError(self.NAME, f"no permission for this Admin API endpoint: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(self.NAME, f"Anthropic API returned {exc.status_code}: {exc}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(self.NAME, f"could not reach the Anthropic API: {exc}") from exc
