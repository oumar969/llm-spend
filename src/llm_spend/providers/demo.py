"""A provider that invents realistic data, so anyone can try the tool without
keys. It implements the same interfaces as the real providers (Liskov: it
can stand in for them anywhere)."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from ..domain import CostKind, CostRecord, DateRange, Directory


@dataclass(frozen=True)
class _Allocation:
    project_id: str
    api_key_id: str
    share: float


@dataclass(frozen=True)
class _ModelProfile:
    provider: str
    model: str
    base_usd_per_day: float
    weekday_heavy: bool
    daily_growth: float
    allocations: tuple[_Allocation, ...]


def _a(project_id: str, api_key_id: str, share: float) -> _Allocation:
    return _Allocation(project_id, api_key_id, share)


PROJECTS = {
    "wrkspc_support": "Customer support",
    "wrkspc_data": "Data pipeline",
    "wrkspc_default": "Default",
    "proj_search": "Search",
    "proj_onboarding": "Onboarding emails",
}
API_KEYS = {
    "apikey_support_prod": "support-prod",
    "apikey_support_staging": "support-staging",
    "apikey_backfill": "backfill-job",
    "apikey_internal": "internal-tools",
    "key_search_prod": "search-prod",
    "key_embed": "embeddings-indexer",
    "key_onboarding": "onboarding-prod",
}

PROFILES = (
    _ModelProfile(
        "anthropic", "claude-opus-5-5", 38.0, True, 0.012,
        (_a("wrkspc_support", "apikey_support_prod", 0.75),
         _a("wrkspc_support", "apikey_support_staging", 0.10),
         _a("wrkspc_data", "apikey_backfill", 0.15)),
    ),
    _ModelProfile(
        "anthropic", "claude-sonnet-5-5", 22.0, True, 0.004,
        (_a("wrkspc_support", "apikey_support_prod", 0.5), _a("wrkspc_default", "apikey_internal", 0.5)),
    ),
    _ModelProfile("anthropic", "claude-haiku-5-5", 3.5, False, 0.0, (_a("wrkspc_data", "apikey_backfill", 1.0),)),
    _ModelProfile(
        "openai", "gpt-5", 27.0, True, -0.003,
        (_a("proj_search", "key_search_prod", 0.8), _a("proj_onboarding", "key_onboarding", 0.2)),
    ),
    _ModelProfile("openai", "gpt-5-mini", 6.0, False, 0.006, (_a("proj_onboarding", "key_onboarding", 1.0),)),
    _ModelProfile("openai", "text-embedding-3-small", 1.2, False, 0.0, (_a("proj_search", "key_embed", 1.0),)),
)  # fmt: skip

KIND_SPLIT = (
    (CostKind.OUTPUT, 0.52),
    (CostKind.INPUT, 0.30),
    (CostKind.CACHE_READ, 0.10),
    (CostKind.CACHE_WRITE, 0.08),
)

# A runaway backfill job: the kind of thing this tool exists to catch.
SPIKE_MODEL = "claude-opus-5-5"
SPIKE_API_KEY = "apikey_backfill"
SPIKE_DAYS_BEFORE_END = 8
SPIKE_FACTOR = 20.0


class DemoCostProvider:
    NAME = "demo"

    def __init__(self, seed: int = 42) -> None:
        self._seed = seed

    @property
    def name(self) -> str:
        return self.NAME

    def directory(self) -> Directory:
        return Directory(PROJECTS, API_KEYS)

    def fetch(self, period: DateRange) -> list[CostRecord]:
        rng = random.Random(self._seed)
        spike_day = period.end - timedelta(days=SPIKE_DAYS_BEFORE_END)
        records: list[CostRecord] = []
        for i, day in enumerate(period):
            weekend = day.weekday() >= 5
            for p in PROFILES:
                usd = p.base_usd_per_day * math.exp(p.daily_growth * i)
                if p.weekday_heavy and weekend:
                    usd *= 0.35
                usd *= rng.uniform(0.8, 1.2)
                split = ((CostKind.INPUT, 1.0),) if "embedding" in p.model else KIND_SPLIT
                for alloc in p.allocations:
                    alloc_usd = usd * alloc.share
                    if day == spike_day and p.model == SPIKE_MODEL and alloc.api_key_id == SPIKE_API_KEY:
                        alloc_usd *= SPIKE_FACTOR
                    for kind, share in split:
                        records.append(
                            CostRecord(
                                day=day,
                                provider=p.provider,
                                model=p.model,
                                kind=kind,
                                usd=Decimal(f"{alloc_usd * share:.4f}"),
                                detail=kind.value,
                                project_id=alloc.project_id,
                                api_key_id=alloc.api_key_id,
                            )
                        )
        return records
