"""Command-line entry point and composition root.

This is the only place that picks concrete classes and wires them together.
Everything below it depends on interfaces and receives its collaborators.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from enum import IntEnum
from pathlib import Path

from rich.console import Console

from . import __version__
from .clock import Clock, SystemClock
from .config import Settings
from .exporters import exporter_for
from .presentation import TerminalRenderer
from .providers import CostProvider, DemoCostProvider, ProviderRegistry, default_registry
from .services import CostCollector, DashboardService


class ExitCode(IntEnum):
    OK = 0
    ERROR = 1
    OVER_BUDGET = 2


# -- argument types: validate input at the boundary ------------------------


def positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def positive_money(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a number: {value!r}") from None
    if amount <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return amount


def export_path(value: str) -> Path:
    path = Path(value)
    try:
        exporter_for(path)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    return path


def _ensure_utf8_stdout() -> None:
    """Windows consoles may default to cp1252, which cannot print the
    dashboard's box and block characters."""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower()
        if encoding.replace("-", "") != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def build_parser(registry: ProviderRegistry) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="llm-spend",
        description="See what you spend on OpenAI and Anthropic, by model and by day.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--days", type=positive_int, default=30, help="days to show, ending yesterday (default 30)")
    common.add_argument(
        "--budget", type=positive_money, help="monthly budget in USD; warns if the projection is above it"
    )
    common.add_argument("--top", type=positive_int, default=8, help="models to list (default 8)")
    common.add_argument(
        "--project",
        metavar="NAME_OR_ID",
        help="only this OpenAI project or Anthropic workspace (name or ID, case-insensitive)",
    )
    common.add_argument(
        "--export",
        type=export_path,
        action="append",
        default=[],
        metavar="FILE",
        help="write the raw daily rows to FILE (.csv or .json); can be repeated",
    )
    common.add_argument(
        "--fail-over-budget",
        action="store_true",
        help="exit with code 2 when the projection is over --budget (for cron/CI alerts)",
    )

    sub.add_parser("demo", parents=[common], help="show the dashboard with sample data, no keys needed")
    report = sub.add_parser("report", parents=[common], help="show the dashboard with your real spend")
    report.add_argument(
        "--provider",
        choices=["all", *registry.names()],
        default="all",
        help="which provider to query (default all). Keys: OPENAI_ADMIN_KEY, ANTHROPIC_ADMIN_KEY",
    )
    return parser


def build_providers(
    args: argparse.Namespace, registry: ProviderRegistry, settings: Settings, clock: Clock
) -> list[CostProvider]:
    if args.command == "demo":
        return [DemoCostProvider()]
    names = registry.names() if args.provider == "all" else [args.provider]
    return registry.create_many(names, settings, clock)


def main(
    argv: Sequence[str] | None = None,
    *,
    console: Console | None = None,
    clock: Clock | None = None,
    env: Mapping[str, str] | None = None,
    registry: ProviderRegistry | None = None,
) -> int:
    """Keyword arguments exist so tests can inject fakes; real runs use the defaults."""
    if console is None:
        _ensure_utf8_stdout()
        console = Console()
    clock = clock or SystemClock()
    registry = registry or default_registry()
    args = build_parser(registry).parse_args(argv)

    providers = build_providers(args, registry, Settings.from_env(env), clock)
    service = DashboardService(CostCollector(providers), clock)
    with console.status("Fetching costs..."):
        dashboard = service.build(days=args.days, budget=args.budget, project=args.project)

    if not dashboard.has_data_source:
        for provider, message in dashboard.errors.items():
            console.print(f"[red]✗ {provider}: {message}[/]")
        console.print("\nTry [bold]llm-spend demo[/] to see the dashboard without keys.")
        return ExitCode.ERROR

    TerminalRenderer(console, top_models=args.top).render(dashboard)

    for path in args.export:
        exporter_for(path).export(dashboard.records, path, dashboard.directory)
        console.print(f"[grey62]Exported {len(dashboard.records)} rows to {path}[/]")

    if args.fail_over_budget and dashboard.over_budget:
        return ExitCode.OVER_BUDGET
    return ExitCode.OK


def run() -> None:
    sys.exit(main())


if __name__ == "__main__":
    run()
