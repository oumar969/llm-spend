# llm-spend

See what you spend on OpenAI and Anthropic, per model, project and API key, in your terminal.

![Left: two separate consoles and a bill that jumped for no clear reason. Right: one dashboard that shows the spike, the model and API key behind it, spend per project, and the month's projection against the budget.](docs/problem-solution.png)

LLM bills have a habit of growing when nobody's looking. Someone changes a prompt, a batch job
gets stuck in a loop, or a new feature calls the biggest model for everything, and the invoice
doubles. OpenAI and Anthropic both show you the numbers, but in two different consoles, and
neither tells you what actually changed.

I wanted one command that answers "what did we spend, who spent it, and why is it higher than
last week?". So I wrote it.

`llm-spend` reads your spend from both providers' cost APIs and shows:

- total spend, the 7-day daily average and the change from last week
- where this month will probably end up, compared to your budget
- the most expensive models, and cost split into input, output and cache
- spend per OpenAI project / Anthropic workspace and per API key, with their real names
- a daily chart that flags spikes and tells you which model and key caused them
- short notes in plain English, like *"claude-opus-5-5 is 48% of all spend"*
- CSV/JSON export, and an exit code you can use in cron or CI

## Try it (no keys needed)

```bash
pip install llm-spend        # or: pipx install llm-spend
llm-spend demo
```

The demo runs on made-up data with a runaway job hidden in it, so you can see whether the tool
catches it.

## Using it with your real spend

The cost APIs only accept admin keys. A normal API key won't work.

| Provider | Key | Where to create it |
|---|---|---|
| OpenAI | `OPENAI_ADMIN_KEY` (`sk-admin-...`) | platform.openai.com → Organization settings → Admin keys |
| Anthropic | `ANTHROPIC_ADMIN_KEY` (`sk-ant-admin...`) | Claude Console → Settings → Admin keys |

```bash
export OPENAI_ADMIN_KEY=sk-admin-...
export ANTHROPIC_ADMIN_KEY=sk-ant-admin...

llm-spend report                       # both providers, last 30 days
llm-spend report --provider anthropic --days 14
llm-spend report --budget 1500         # warn if this month is heading over budget
llm-spend report --export costs.csv    # also save the raw daily rows (.csv or .json)
llm-spend report --project "Data pipeline"   # just one project/workspace (name or ID)
```

If you only set one of the keys, the other provider is skipped with a warning.

The names of projects, workspaces and keys come from each provider's admin endpoints. If those
calls fail, you still get all the numbers, just with shortened IDs instead of names.

### Budget alerts in cron or CI

```bash
llm-spend report --budget 1500 --fail-over-budget || notify "LLM spend is over budget"
```

Exit code `2` means this month is on track to go over the budget.

## How it works

| Provider | Endpoint |
|---|---|
| OpenAI | `GET /v1/organization/costs`, grouped by line item, project and API key. Names from `/v1/organization/projects` |
| Anthropic | Usage and Cost Analytics API (`/v1/organizations/analytics/cost`, beta) via the official SDK, grouped by model, workspace, API key, cost type and token type. Names from the workspaces and API keys endpoints |

A few things worth knowing:

- The dashboard stops at yesterday. Today isn't complete yet at either provider, and Anthropic's
  data can be up to 24 hours behind.
- Anthropic's analytics data starts on 2026-01-01 and only goes 365 days back. Anything longer
  than 31 days gets split into several requests for you.
- The month projection is simple on purpose: what you've spent so far this month, plus the last
  7 days' daily average for the days that are left.
- The numbers are costs after discounts but before credits. Your invoice is still the final word.
- Money is `Decimal` all the way through, so totals don't drift because of float rounding.

## Why not just use Langfuse, Helicone or Datadog?

Honestly, for a lot of teams those are the better choice. They do far more than this. `llm-spend`
is for a smaller question: what did we spend, who spent it, and why did it change? And you can
answer it without setting anything up.

| | Provider consoles | Langfuse / Helicone / LangSmith / Portkey | Datadog / Vantage / CloudZero | llm-spend |
|---|---|---|---|---|
| Setup | None | SDK changes or sending traffic through a proxy/gateway | Account and integration | `pip install`, one admin key |
| OpenAI + Anthropic together | No, one console each | Yes, for traffic that goes through them | Yes | Yes |
| Spend from before you installed it | Yes | No, only calls they saw | Yes | Yes, as far back as the provider allows |
| Tells you *why* spend changed | No | Partly, if you dig through traces | Partly, through dashboards and anomaly alerts | Yes: the spike, the model and the API key |
| Prompts, traces, latency, evals | No | Yes | Some | No |
| Where your data goes | Provider | Their cloud or your own server | Their cloud | Nowhere, it runs on your machine |
| Price | Free | Free tier or self-hosted, then paid | Mostly paid, some free tiers | Free, MIT |

Reach for `llm-spend` when you want a quick answer from the numbers you're actually billed on,
without touching your code. A weekly check, a budget gate in CI, or the first thing you run when
the invoice looks wrong.

Reach for an observability tool when you need to debug single requests, trace agents, measure
latency, run evals or see cost per feature inside your app. `llm-spend` can't see any of that.
The providers' cost APIs only give totals per day, model, project and key.

And if LLM spend needs to sit next to your AWS, Azure or GCP bill, with company budgets and
reports for finance, a FinOps platform is what you want.

You can also use them together: an observability tool for what happens inside each request, and
`llm-spend` to check what you were billed.

## Architecture

The code is split into layers (domain → analysis → service → CLI) and leans on a few classic
patterns: Adapter, Strategy, Registry/Factory and Facade. In practice that means adding a
provider, an insight or an export format is a new class, not edits all over the place. More in
[ARCHITECTURE.md](ARCHITECTURE.md).

## Development

```bash
git clone https://github.com/oumar969/llm-spend
cd llm-spend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

pytest --cov=llm_spend   # tests + coverage
ruff check . && ruff format --check .
```

CI runs lint, tests and the demo on Linux and Windows with Python 3.10 to 3.13.

## Roadmap

- [x] Cost per project / workspace / API key
- [ ] "What if" view: the same traffic on a cheaper model
- [ ] Google Gemini and Azure OpenAI
- [ ] Slack/Discord alert on spikes
- [ ] Small web dashboard (`llm-spend serve`)

If you have ideas or find a bug, open an issue. I'd like to hear how you use it.

## License

MIT
