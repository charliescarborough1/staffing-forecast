"""Command line entry point: `staffing-forecast <command>` or `python -m staffing_forecast <command>`.

  demo           generate sample data, then forecast it (one command, no setup)
  generate       write a synthetic hourly sales CSV
  forecast       forecast next week's headcount from an hourly sales CSV
  square-export  optional: pull hourly sales from Square (needs env vars + requests)
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .data_io import DataError, load_events, load_sales
from .forecast import ForecastError, build_week
from .report import summary_lines, write_outputs
from .synthetic import DEMO_END, generate_sales

DEFAULT_CONFIG = "config.yaml"
DEFAULT_DATA = "data/sample_sales.csv"
DEFAULT_EVENTS = "events.example.csv"


def _date(s: str) -> dt.date:
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {s!r}") from None


def cmd_generate(a) -> Path:
    cfg = load_config(a.config)
    df = generate_sales(cfg, end=a.end, weeks=a.weeks, seed=a.seed)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Wrote {len(df):,} hourly rows ({df['date'].min()} to {df['date'].max()}) to {out}")
    return out


def cmd_forecast(a) -> None:
    cfg = load_config(a.config)
    sales = load_sales(a.sales)
    events = load_events(a.events) if a.events else []
    plan = build_week(sales, cfg, events, a.week_start)
    print("\n".join(summary_lines(plan)))
    paths = write_outputs(plan, Path(a.out), chart=not a.no_chart)
    print("\nOutputs")
    for name, p in paths.items():
        print(f"  {name:<8} {p}")
    if not a.no_chart and "chart" not in paths:
        print("  (chart skipped: install matplotlib to get headcount_heatmap.png)")


def cmd_demo(a) -> None:
    gen = argparse.Namespace(config=a.config, end=DEMO_END, weeks=8, seed=42, out=a.data)
    cmd_generate(gen)
    print()
    events = a.events if Path(a.events).exists() else None
    cmd_forecast(argparse.Namespace(config=a.config, sales=a.data, events=events,
                                    week_start=None, out=a.out, no_chart=a.no_chart))


def cmd_square_export(a) -> None:
    from .adapters import square
    try:
        df = square.export_hourly(a.days, a.timezone)
    except square.SquareError as e:
        raise DataError(str(e)) from None
    except ImportError:
        raise DataError("the Square adapter needs requests: pip install requests") from None
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    print(f"Wrote {len(df):,} hourly rows from Square to {out}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="staffing-forecast",
                                description="Forecast hourly headcount from trailing sales averages.")
    sub = p.add_subparsers(dest="command", required=True)

    d = sub.add_parser("demo", help="generate sample data and forecast it")
    d.add_argument("--config", default=DEFAULT_CONFIG)
    d.add_argument("--data", default=DEFAULT_DATA, help="where to write the sample sales CSV")
    d.add_argument("--events", default=DEFAULT_EVENTS)
    d.add_argument("--out", default="output")
    d.add_argument("--no-chart", action="store_true")
    d.set_defaults(func=cmd_demo)

    g = sub.add_parser("generate", help="write a synthetic hourly sales CSV")
    g.add_argument("--config", default=DEFAULT_CONFIG, help="open hours are read from here")
    g.add_argument("--weeks", type=int, default=8)
    g.add_argument("--end", type=_date, default=DEMO_END, help=f"last date (default {DEMO_END})")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--out", default=DEFAULT_DATA)
    g.set_defaults(func=cmd_generate)

    f = sub.add_parser("forecast", help="forecast a week of headcount from hourly sales")
    f.add_argument("--sales", required=True, help="hourly sales CSV (date,hour,net_sales or timestamp,net_sales)")
    f.add_argument("--config", default=DEFAULT_CONFIG)
    f.add_argument("--events", default=None, help="optional event / holiday override CSV")
    f.add_argument("--week-start", type=_date, default=None,
                   help="Monday of the week to forecast (default: the Monday after the data ends)")
    f.add_argument("--out", default="output")
    f.add_argument("--no-chart", action="store_true")
    f.set_defaults(func=cmd_forecast)

    s = sub.add_parser("square-export", help="optional: export hourly sales from Square")
    s.add_argument("--days", type=int, default=21)
    s.add_argument("--timezone", required=True, help="IANA time zone of the store, e.g. America/Chicago")
    s.add_argument("--out", default="data/sales.csv")
    s.set_defaults(func=cmd_square_export)
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        a.func(a)
    except (ConfigError, DataError, ForecastError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
