"""Terminal presentation with rich. The only module that knows about colours
and layout; it reads a finished `Dashboard` and computes nothing new."""

from __future__ import annotations

import math
from decimal import Decimal

from rich.columns import Columns
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ..analysis import Severity
from ..domain import CostKind
from ..services import Dashboard

PROVIDER_STYLE = {"openai": "bright_green", "anthropic": "orange1", "demo": "cyan"}
KIND_LABEL = {
    CostKind.INPUT: "Input tokens",
    CostKind.OUTPUT: "Output tokens",
    CostKind.CACHE_READ: "Cache reads",
    CostKind.CACHE_WRITE: "Cache writes",
    CostKind.TOOLS: "Tools (search, code)",
    CostKind.OTHER: "Other",
}
SEVERITY_STYLE = {
    Severity.CRITICAL: ("✗", "bold red"),
    Severity.WARNING: ("!", "yellow"),
    Severity.INFO: ("•", "cyan"),
    Severity.OK: ("✓", "green"),
}
BLOCKS = "▁▂▃▄▅▆▇█"
KPI_WIDTH = 26


def money(v: Decimal) -> str:
    return f"${v:,.2f}"


def bar(share: float, width: int = 20, style: str = "cyan") -> Text:
    filled = round(share * width)
    return Text("█" * filled, style=style) + Text("░" * (width - filled), style="grey35")


class TerminalRenderer:
    def __init__(self, console: Console, top_models: int = 8, top_scopes: int = 6) -> None:
        self._console = console
        self._top = top_models
        self._top_scopes = top_scopes

    def render(self, d: Dashboard) -> None:
        c = self._console
        c.print()
        scope = f"  ·  project: {d.project_filter}" if d.project_filter else ""
        c.print(
            Text.assemble(
                ("LLM Spend", "bold"),
                (f"  {d.period.start:%d %b %Y} → {d.period.end:%d %b %Y}  ·  {' + '.join(d.sources)}", "grey62"),
                (scope, "bold cyan"),
            )
        )
        for provider, message in d.errors.items():
            c.print(Text(f"⚠ {provider}: {message}", style="yellow"))
        for warning in d.warnings:
            c.print(Text(f"⚠ {warning}", style="yellow"))
        if not d.summary.total:
            c.print("\nNo spend found for this period.")
            return
        c.print(self._kpis(d))
        c.print(self._sparkline(d))
        c.print(self._model_table(d))
        c.print(self._side_tables(d))
        if d.summary.has_attribution:
            c.print(self._attribution_tables(d))
        c.print(self._insights(d))

    # -- sections ---------------------------------------------------------

    def _kpis(self, d: Dashboard) -> Columns:
        def card(title: str, value: str, sub: str, style: str = "white") -> Panel:
            body = Text(value, style=f"bold {style}")
            body.append(f"\n{sub}", style="grey62")
            return Panel(body, title=title, title_align="left", border_style="grey42", width=KPI_WIDTH)

        wow = d.trend.week_over_week_pct
        wow_style = "white" if wow is None else "red" if wow > 15 else "green" if wow < -5 else "white"
        budget_sub = (
            f"budget {money(d.budget)}" if d.budget is not None else f"{money(d.forecast.month_to_date)} so far"
        )
        return Columns(
            [
                card(f"Total · {d.period.days} days", money(d.summary.total), f"{len(d.summary.by_model)} models"),
                card("Daily average (7d)", money(d.trend.daily_average), f"last 7 days {money(d.trend.last_7_days)}"),
                card(
                    "Week over week",
                    "n/a" if wow is None else f"{wow:+.0f}%",
                    f"prev 7 days {money(d.trend.previous_7_days)}",
                    wow_style,
                ),
                card(
                    f"Projected · {d.forecast.month:%b}",
                    money(d.forecast.projected),
                    budget_sub,
                    "red" if d.over_budget else "white",
                ),
            ]
        )

    def _sparkline(self, d: Dashboard) -> Panel:
        days = list(d.summary.by_day.items())
        spike_days = {s.day for s in d.spikes}
        room = max(10, self._console.width - 6)
        # Long periods: several days per column. Short periods: several columns per day.
        days_per_col = max(1, math.ceil(len(days) / room))
        cols_per_day = max(1, room // len(days)) if days_per_col == 1 else 1
        buckets = [days[i : i + days_per_col] for i in range(0, len(days), days_per_col)]
        values = [sum((v for _, v in b), Decimal(0)) for b in buckets]
        hi = max(values) or Decimal(1)

        line = Text()
        for bucket, v in zip(buckets, values, strict=False):
            level = int(v / hi * (len(BLOCKS) - 1)) if v > 0 else -1
            ch = BLOCKS[level] if level >= 0 else " "
            spiky = any(day in spike_days for day, _ in bucket)
            line.append(ch * cols_per_day, style="bold red" if spiky else "cyan")

        first, last = f"{d.period.start:%d %b}", f"{d.period.end:%d %b}"
        width = len(buckets) * cols_per_day
        labels = Text(first + " " * max(1, width - len(first) - len(last)) + last, style="grey62")
        unit = "day" if days_per_col == 1 else f"{days_per_col} days"
        legend = Text(f"max {money(hi)}/{unit}   ", style="grey62")
        if spike_days:
            legend.append("█ spike", style="bold red")
        return Panel(Group(line, labels, legend), title="Daily spend", title_align="left", border_style="grey42")

    def _model_table(self, d: Dashboard) -> Table:
        s = d.summary
        t = Table(title="Top models", title_justify="left", header_style="bold", expand=True)
        for name, justify in (("Model", "left"), ("Provider", "left"), ("Cost", "right"), ("Share", "right")):
            t.add_column(name, justify=justify)
        t.add_column("", no_wrap=True)
        for mc in s.by_model[: self._top]:
            share = s.share(mc.usd)
            style = PROVIDER_STYLE.get(mc.provider, "cyan")
            t.add_row(mc.model, Text(mc.provider, style=style), money(mc.usd), f"{share:.1%}", bar(share, style=style))
        rest = s.by_model[self._top :]
        if rest:
            usd = sum((mc.usd for mc in rest), Decimal(0))
            t.add_row(f"[grey62]{len(rest)} more[/]", "", money(usd), f"{s.share(usd):.1%}", "")
        return t

    def _side_tables(self, d: Dashboard) -> Table:
        s = d.summary

        def table(title: str, label: str, rows: list[tuple[Text | str, Decimal]]) -> Table:
            t = Table(title=title, title_justify="left", header_style="bold", expand=True)
            t.add_column(label)
            t.add_column("Cost", justify="right")
            t.add_column("Share", justify="right")
            for name, usd in rows:
                t.add_row(name, money(usd), f"{s.share(usd):.1%}")
            return t

        providers = [(Text(p, style=PROVIDER_STYLE.get(p, "cyan")), v) for p, v in s.by_provider.items()]
        kinds = [(KIND_LABEL[k], v) for k, v in s.by_kind.items()]
        grid = Table.grid(expand=True, padding=(0, 2))
        grid.add_column(ratio=1)
        grid.add_column(ratio=1)
        grid.add_row(table("By provider", "Provider", providers), table("By cost type", "Type", kinds))
        return grid

    def _attribution_tables(self, d: Dashboard) -> Table:
        """Who spends the money: projects/workspaces and API keys."""
        s, names, top = d.summary, d.directory, self._top_scopes

        projects = Table(title="By project / workspace", title_justify="left", header_style="bold", expand=True)
        for col, justify in (("Project", "left"), ("Provider", "left"), ("Cost", "right"), ("Share", "right")):
            projects.add_column(col, justify=justify)
        for pc in s.by_project[:top]:
            style = PROVIDER_STYLE.get(pc.provider, "cyan")
            projects.add_row(
                names.project_name(pc.project_id),
                Text(pc.provider, style=style),
                money(pc.usd),
                f"{s.share(pc.usd):.1%}",
            )
        self._add_rest_row(projects, s.by_project[top:], s, columns=4)

        keys = Table(title="Top API keys", title_justify="left", header_style="bold", expand=True)
        for col, justify in (("API key", "left"), ("Project", "left"), ("Cost", "right"), ("Share", "right")):
            keys.add_column(col, justify=justify)
        for kc in s.by_api_key[:top]:
            keys.add_row(
                names.api_key_name(kc.api_key_id),
                Text(names.project_name(kc.project_id), style="grey62"),
                money(kc.usd),
                f"{s.share(kc.usd):.1%}",
            )
        self._add_rest_row(keys, s.by_api_key[top:], s, columns=4)

        grid = Table.grid(expand=True, padding=(0, 2))
        grid.add_column(ratio=1)
        grid.add_column(ratio=1)
        grid.add_row(projects, keys)
        return grid

    @staticmethod
    def _add_rest_row(table: Table, rest, summary, columns: int) -> None:
        if not rest:
            return
        usd = sum((x.usd for x in rest), Decimal(0))
        blanks = [""] * (columns - 3)
        table.add_row(f"[grey62]{len(rest)} more[/]", *blanks, money(usd), f"{summary.share(usd):.1%}")

    def _insights(self, d: Dashboard) -> Panel:
        body = Text()
        for i, insight in enumerate(d.insights):
            icon, style = SEVERITY_STYLE[insight.severity]
            if i:
                body.append("\n")
            body.append(f"{icon} ", style=style)
            body.append(insight.message, style="bold red" if insight.severity is Severity.CRITICAL else "")
        return Panel(body, title="Insights", title_align="left", border_style="yellow")
