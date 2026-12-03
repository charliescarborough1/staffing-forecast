"""Flags that tell a manager where to look before publishing a schedule."""
from __future__ import annotations

import datetime as dt

from .config import Config


def deviation_flags(history: list[tuple[dt.date, float]], average: float, cfg: Config) -> list[str]:
    """One flag per history date whose sales for this hour sit far from the trailing average.

    A big outlier (a catering order, a storm, a register outage) quietly drags the average,
    so it is worth a look and possibly an entry in forecast.exclude_dates.
    """
    if average < cfg.deviation_min_sales or average <= 0:
        return []
    out = []
    for day, value in history:
        dev = (value - average) / average
        if abs(dev) >= cfg.deviation_pct:
            out.append(f"OUTLIER {day.isoformat()} {dev:+.0%}")
    return out


def cap_flag(needed: int, cfg: Config) -> list[str]:
    """The sales math wanted more people than max_staff allows."""
    return [f"CAP wanted {needed}"] if needed > cfg.max_staff else []


def event_flag(multiplier: float, note: str) -> list[str]:
    if multiplier == 1.0:
        return []
    return [f"EVENT x{multiplier:.2f}" + (f" {note}" if note else "")]


def history_flag(n_dates: int, cfg: Config) -> list[str]:
    if n_dates >= cfg.history_weeks:
        return []
    return [f"HISTORY only {n_dates} of {cfg.history_weeks} weeks"]
