"""Load and validate config.yaml into a typed Config object."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class ConfigError(ValueError):
    """A config value is missing or out of range."""


@dataclass
class Floors:
    all_day: int = 1
    opening_staff: int = 2
    opening_hours: int = 1
    closing_staff: int = 2
    closing_hours: int = 2


@dataclass
class Config:
    store_name: str = "Demo Store"
    # day -> (open_hour, close_hour), close exclusive; None = closed all day
    hours: dict = field(default_factory=lambda: {d: (11, 21) for d in DAYS})
    hourly_pay_rate: float = 16.0
    target_labor_pct: float = 0.24
    weekly_budget: Optional[float] = None
    method: str = "labor_pct"
    rounding: str = "nearest"
    thresholds: list = field(default_factory=lambda: [100.0, 250.0, 450.0])
    max_staff: int = 8
    floors: Floors = field(default_factory=Floors)
    min_shift_hours: int = 0
    lone_hours_run_thin: bool = False
    history_weeks: int = 3
    statistic: str = "mean"
    exclude_dates: list = field(default_factory=list)
    deviation_pct: float = 0.40
    deviation_min_sales: float = 75.0

    def open_hours(self, day: str) -> range:
        span = self.hours.get(day)
        return range(span[0], span[1]) if span else range(0)

    def floor_for(self, day: str, hour: int) -> int:
        """Minimum people required at this hour (0 when closed)."""
        hrs = self.open_hours(day)
        if hour not in hrs:
            return 0
        f = self.floors
        need = f.all_day
        if hour < hrs.start + f.opening_hours:
            need = max(need, f.opening_staff)
        if hour >= hrs.stop - f.closing_hours:
            need = max(need, f.closing_staff)
        return need

    def validate(self) -> "Config":
        if self.hourly_pay_rate <= 0:
            raise ConfigError("labor.hourly_pay_rate must be greater than 0")
        if not 0 < self.target_labor_pct < 1:
            raise ConfigError("labor.target_labor_pct is a fraction between 0 and 1 (e.g. 0.24 for 24%)")
        if self.method not in ("labor_pct", "thresholds"):
            raise ConfigError("staffing.method must be labor_pct or thresholds")
        if self.rounding not in ("nearest", "up"):
            raise ConfigError("staffing.rounding must be nearest or up")
        if self.statistic not in ("mean", "median"):
            raise ConfigError("forecast.statistic must be mean or median")
        if list(self.thresholds) != sorted(self.thresholds):
            raise ConfigError("staffing.thresholds must be in increasing order")
        if self.max_staff < 1 or self.history_weeks < 1 or self.min_shift_hours < 0:
            raise ConfigError("max_staff and history_weeks must be at least 1; min_shift_hours at least 0")
        f = self.floors
        if max(f.all_day, f.opening_staff, f.closing_staff) > self.max_staff:
            raise ConfigError("a min_staff floor is higher than max_staff")
        for day, span in self.hours.items():
            if day not in DAYS:
                raise ConfigError(f"unknown day in hours: {day!r} (use {', '.join(DAYS)})")
            if span and not (0 <= span[0] < span[1] <= 24):
                raise ConfigError(f"hours.{day} must be [open, close] with 0 <= open < close <= 24")
        return self


def _hours(raw) -> dict:
    out = {}
    for day in DAYS:
        v = (raw or {}).get(day, "closed")
        if v in (None, "closed", "Closed", False):
            out[day] = None
        elif isinstance(v, (list, tuple)) and len(v) == 2:
            out[day] = (int(v[0]), int(v[1]))
        else:
            raise ConfigError(f"hours.{day} must be [open, close] or closed, got {v!r}")
    return out


def _date(v) -> dt.date:
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v))


def from_dict(d: dict) -> Config:
    d = d or {}
    labor, staff, fc, flags = (d.get(k) or {} for k in ("labor", "staffing", "forecast", "flags"))
    ms = staff.get("min_staff") or {}
    opening, closing = ms.get("opening") or {}, ms.get("closing") or {}
    base = Config()
    cfg = Config(
        store_name=str((d.get("store") or {}).get("name", base.store_name)),
        hours=_hours(d["hours"]) if "hours" in d else base.hours,
        hourly_pay_rate=float(labor.get("hourly_pay_rate", base.hourly_pay_rate)),
        target_labor_pct=float(labor.get("target_labor_pct", base.target_labor_pct)),
        weekly_budget=None if labor.get("weekly_budget") is None else float(labor["weekly_budget"]),
        method=staff.get("method", base.method),
        rounding=staff.get("rounding", base.rounding),
        thresholds=[float(x) for x in staff.get("thresholds", base.thresholds)],
        max_staff=int(staff.get("max_staff", base.max_staff)),
        floors=Floors(
            all_day=int(ms.get("all_day", 1)),
            opening_staff=int(opening.get("staff", 2)), opening_hours=int(opening.get("hours", 1)),
            closing_staff=int(closing.get("staff", 2)), closing_hours=int(closing.get("hours", 2)),
        ),
        min_shift_hours=int(staff.get("min_shift_hours", 0)),
        lone_hours_run_thin=bool(staff.get("lone_hours_run_thin", False)),
        history_weeks=int(fc.get("history_weeks", base.history_weeks)),
        statistic=fc.get("statistic", base.statistic),
        exclude_dates=[_date(x) for x in fc.get("exclude_dates") or []],
        deviation_pct=float(flags.get("deviation_pct", base.deviation_pct)),
        deviation_min_sales=float(flags.get("deviation_min_sales", base.deviation_min_sales)),
    )
    return cfg.validate()


def load_config(path: str | Path) -> Config:
    with open(path, encoding="utf-8") as f:
        return from_dict(yaml.safe_load(f))
