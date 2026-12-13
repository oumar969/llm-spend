# Architecture

`llm-spend` is a small tool, but I split it into layers anyway. Each part has one job, and I
can test it without the others.

```
cli.py                composition root: parses args, picks concrete classes, wires them
  │
services.py           use case: DashboardService (facade) + CostCollector
  │         │
  │         └── providers/      adapters to external APIs, behind CostProvider
  │                base.py      CostProvider + DirectorySource protocols, ProviderRegistry
  │                openai.py    OpenAI Costs API          -> CostRecord
  │                anthropic.py Anthropic Cost Analytics  -> CostRecord
  │                demo.py      invented data             -> CostRecord
  │
analysis/             pure functions and strategies, no I/O
  aggregation.py      CostSummary (by day/model/kind/project/API key), Trend
  filters.py          ProjectFilter (--project)
  forecast.py         Forecaster -> RunRateForecaster
  anomalies.py        SpikeDetector -> MedianSpikeDetector
  insights.py         InsightRule x7, InsightEngine
  │
presentation/         rich terminal output only
exporters.py          CSV / JSON
domain/               value objects (CostRecord, DateRange, CostKind, Directory) and errors
clock.py, config.py   time and environment, injected
```

Dependencies only point down. `domain` doesn't import anything, `analysis` only imports
`domain`, and `cli.py` is the only place that knows which concrete classes get used.

## SOLID

| Principle | Where |
|---|---|
| **S**ingle responsibility | Providers only fetch and translate. `analysis` only computes. `TerminalRenderer` only draws. Each insight is its own rule class. |
| **O**pen/closed | A new provider is one class plus `registry.register(...)`. A new insight is one class in `default_rules()`. A new export format is one entry in `EXPORTERS`. Existing code does not change. |
| **L**iskov substitution | `DemoCostProvider`, the real providers and the test `FakeProvider` are interchangeable anywhere a `CostProvider` is expected. |
| **I**nterface segregation | Name lookup is its own optional `DirectorySource` protocol, not part of `CostProvider`: a provider that can't resolve names just doesn't implement it. Interfaces are one method each: `CostProvider.fetch`, `DirectorySource.directory`, `Forecaster.forecast`, `SpikeDetector.detect`, `InsightRule.evaluate`, `Exporter.export`, `Clock.today`. |
| **D**ependency inversion | `DashboardService` depends on these protocols and gets implementations through its constructor. `os.environ` is read only in `Settings.from_env`, and the current date only comes from a `Clock`. |

## Design patterns

| Pattern | Where | Why |
|---|---|---|
| **Adapter** | `providers/openai.py`, `providers/anthropic.py` | Two very different APIs (dollars as floats vs cents as strings, line items vs token types) become one `CostRecord` shape with a shared `CostKind`. |
| **Strategy** | `CostProvider`, `Forecaster`, `SpikeDetector`, `InsightRule`, `Exporter` | Swap an algorithm without touching its callers. |
| **Registry + Factory** | `ProviderRegistry`, `exporter_for()` | Build objects from user input (`--provider anthropic`, `--export out.csv`) without `if/else` chains. |
| **Facade** | `DashboardService.build()` | One call hides collection, aggregation, forecasting, spike detection and insights. |
| **Dependency injection / Composition root** | `cli.main()` | All wiring is in one place; tests pass fakes through the same parameters. |
| **Value object** | `CostRecord`, `DateRange`, `MonthForecast`... (frozen dataclasses) | Immutable, compared by value, safe to share. |

I went with `typing.Protocol` instead of abstract base classes. Nothing has to inherit from
anything, so the fakes in the tests stay tiny.

## Decisions, and why

- Money is `Decimal`, never `float`. Anthropic sends cents as decimal strings, and in a tool
  about money `0.1 + 0.2` has to be `0.3`.
- One provider failing shouldn't take the other down. `CostCollector` notes the error and keeps
  going, so a missing OpenAI key never hides your Anthropic numbers.
- The dashboard ends yesterday (UTC). Both providers group by UTC day, and today is never
  complete.
- It fetches more than it shows: 14 days for the week-over-week trend and the whole month for
  the forecast, even if you ask for `--days 3`.
- To find what caused a spike, it compares each model and API key to its *own* median day,
  counting the days it cost nothing. My first version skipped those days and missed a brand-new
  runaway job completely, which is exactly the case you care about most.
- An OpenAI project and an Anthropic workspace are basically the same thing, so both end up in
  `CostRecord.project_id`. Names live in a separate `Directory`. If looking them up fails, you
  get shortened IDs and a warning, but the numbers are untouched.
- Names are only fetched when the data actually has IDs. No point spending API calls otherwise.

## Adding a provider (example: Gemini)

1. `providers/gemini.py`: a class with `name` and `fetch(period) -> list[CostRecord]`
   that maps Gemini's line items onto `CostKind` and raises `ProviderError` on failure.
2. `providers/__init__.py`: `registry.register("gemini", GeminiCostProvider.from_settings)`.
3. `config.py`: add `gemini_api_key`.
4. Tests with a fake HTTP transport, like `tests/providers/test_openai.py`.

You don't need to touch the analysis, the service, the renderer or the CLI.
