"""Command-line entry point. Network commands require --live."""
import argparse
import sys
from pathlib import Path

from src.api import acquisition, connect, history, redaction
from src.api.etoro_client import EtoroError, load_env
from src.engine import research, risk_lab
from src.reporting.html_report import write_report


def analyze(data, returns, output, trader_returns=None):
    """Run metrics and risk analysis on one data set and write the report."""
    trader_returns = trader_returns or Path(data) / "copytrader_returns.csv"
    results = research.run(data, output, returns, trader_returns)
    risk_lab.analyze(returns, output, trader_returns)
    print("Report:", write_report(results, output))
    return 0


def main(argv=None):
    """Dispatch the command line; returns the process exit code."""
    redaction.install()
    parser = argparse.ArgumentParser(description="Read-only Smart Portfolio and CopyTrader research")
    commands = parser.add_subparsers(dest="command")
    demo = commands.add_parser("demo", help="offline analysis of the synthetic data set (default)")
    demo.add_argument("--output", default="output")
    run = commands.add_parser("analyze", help="offline analysis of your own CSV files")
    run.add_argument("--data", default="data")
    run.add_argument("--returns", help="default: output/returns.csv if present, else <data>/returns.csv")
    run.add_argument("--output", default="output")
    for name, text in (("verify", "authentication test"), ("diagnose", "credential diagnostics"),
                       ("discover", "experimental portfolio discovery"), ("history", "download monthly returns")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--live", action="store_true", help="allow authenticated network calls")
        if name == "discover":
            sub.add_argument("--query", action="append")
        if name == "history":
            sub.add_argument("--portfolio", action="append")
            sub.add_argument("--limit", type=int)
            sub.add_argument("--kind", choices=("smart", "copytrader"), default="smart",
                             help="keeps CopyTrader histories in their own file")
    args = parser.parse_args(argv)
    command = args.command or "demo"

    try:
        if command == "demo":
            output = getattr(args, "output", "output")
            return analyze(Path("data/demo"), Path("data/demo/returns.csv"), output)
        if command == "analyze":
            fetched = Path("output/returns.csv")
            returns = args.returns or (fetched if fetched.exists() else Path(args.data) / "returns.csv")
            traders = Path("output/copytrader_returns.csv")
            return analyze(args.data, returns, args.output, traders if traders.exists() else None)
        if not args.live:
            print("DRY RUN: no network request made. Pass --live to run.")
            return 0
        if command == "verify":
            return connect.verify()
        if command == "diagnose":
            return connect.run_diagnostics()
        load_env()
        if command == "discover":
            return acquisition.run(args.query or acquisition.SEARCH_QUERIES, "output")
        if args.kind == "copytrader":
            return history.run(args.portfolio, "output/copytrader_returns.csv", "output/copytrader_history_audit.json",
                               ("data/copytrader_catalog.csv",), limit=args.limit)
        return history.run(args.portfolio, limit=args.limit)
    except (EtoroError, ValueError, OSError) as exc:
        print("ERROR:", redaction.redact(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
