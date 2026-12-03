"""Trailing averages -> projected sales -> headcount for one forecast week.

For every day of the forecast week and every open hour:

  1. Look back `history_weeks` weeks and take the same weekday + hour on each of those dates
     (an hour with no sales on a day the store traded counts as $0).
  2. Average them (mean, or median if configured) -> the hour's baseline.
  3. Apply any event overrides for that date/hour -> projected sales.
  4. Convert projected sales to people (staffing.py), apply floors, cap and shift rules.
  5. Attach flags: outlier history dates, capped hours, events, thin history.
"""
from __future__ import annotations

import datetime as dt
import statistics
from dataclasses import dataclass, field

import pandas as pd

from . import flags as F
from .config import DAYS, Config
from .data_io import Event
from .staffing import apply_shift_rules, labor_dollars, staff_hour


class ForecastError(ValueError):
    """Not enough data to forecast the requested week."""


@dataclass
class HourPlan:
    date: dt.date
    hour: int
    history: list            # [(date, sales)] for the same weekday + hour
    average: float           # trailing average (mean or median)
    multiplier: float        # combined event multiplier (1.0 = none)
    projected_sales: float
    labor_target: float      # projected sales x target labor %
    people_math: float       # unrounded people from the sales math
    people_needed: int       # rounded, before floor and cap
    floor: int
    floor_applied: bool
    heads: int               # final scheduled people
    flags: list = field(default_factory=list)


@dataclass
class DayPlan:
    date: dt.date
    closed: bool
    history_dates: int
    hours: list = field(default_factory=list)
    flags: list = field(default_factory=list)

    @property
    def day(self) -> str:
        return DAYS[self.date.weekday()]

    @property
    def projected_sales(self) -> float:
        return sum(h.projected_sales for h in self.hours)

    @property
    def body_hours(self) -> int:
        return sum(h.heads for h in self.hours)

    def heads_at(self, hour: int):
        return next((h.heads for h in self.hours if h.hour == hour), None)


@dataclass
class WeekPlan:
    cfg: Config
    week_start: dt.date
    history_start: dt.date
    history_end: dt.date
    days: list

    @property
    def projected_sales(self) -> float:
        return sum(d.projected_sales for d in self.days)

    @property
    def body_hours(self) -> int:
        return sum(d.body_hours for d in self.days)

    @property
    def labor_cost(self) -> float:
        return self.body_hours * self.cfg.hourly_pay_rate

    @property
    def labor_budget(self) -> float:
        if self.cfg.weekly_budget is not None:
            return self.cfg.weekly_budget
        return self.projected_sales * self.cfg.target_labor_pct

    @property
    def labor_pct(self) -> float:
        return self.labor_cost / self.projected_sales if self.projected_sales else 0.0

    @property
    def math_hours(self) -> float:
        """Body-hours the sales alone justify at the target % (before rounding, floors, cap)."""
        return sum(h.labor_target for d in self.days for h in d.hours) / self.cfg.hourly_pay_rate

    @property
    def all_hours(self) -> list:
        return [h for d in self.days for h in d.hours]


def default_week_start(sales: pd.DataFrame) -> dt.date:
    """The Monday after the last date in the data."""
    last = max(sales["date"])
    return last + dt.timedelta(days=7 - last.weekday())


def history_window(week_start: dt.date, weeks: int) -> tuple[dt.date, dt.date]:
    return week_start - dt.timedelta(days=7 * weeks), week_start - dt.timedelta(days=1)


def trailing_history(sales: pd.DataFrame, cfg: Config, week_start: dt.date):
    """-> (dates_by_weekday, sales_by_date_hour) for the history window, excluded dates removed."""
    start, end = history_window(week_start, cfg.history_weeks)
    excluded = set(cfg.exclude_dates)
    hist = sales[(sales["date"] >= start) & (sales["date"] <= end) & ~sales["date"].isin(excluded)]
    by_cell = {(r.date, int(r.hour)): float(r.net_sales) for r in hist.itertuples(index=False)}
    dates_by_day = {d: [] for d in DAYS}
    for day in sorted(set(hist["date"])):
        dates_by_day[DAYS[day.weekday()]].append(day)
    return dates_by_day, by_cell


def _average(values: list[float], stat: str) -> float:
    if not values:
        return 0.0
    return statistics.median(values) if stat == "median" else statistics.fmean(values)


def build_week(sales: pd.DataFrame, cfg: Config, events: list[Event] | None = None,
               week_start: dt.date | None = None) -> WeekPlan:
    events = events or []
    week_start = week_start or default_week_start(sales)
    if week_start.weekday() != 0:
        raise ForecastError(f"week start {week_start} is not a Monday")
    dates_by_day, by_cell = trailing_history(sales, cfg, week_start)
    h_start, h_end = history_window(week_start, cfg.history_weeks)
    if not any(dates_by_day.values()):
        raise ForecastError(f"no sales between {h_start} and {h_end}; the forecast needs "
                            f"{cfg.history_weeks} weeks of history before {week_start}")

    days = []
    for i in range(7):
        date = week_start + dt.timedelta(days=i)
        dname = DAYS[i]
        hist_dates = dates_by_day[dname]
        todays = [e for e in events if e.date == date]
        closure = next((e for e in todays if e.closes_store), None)
        plan = DayPlan(date=date, closed=closure is not None or not cfg.open_hours(dname),
                       history_dates=len(hist_dates))
        if closure:
            plan.flags.append("CLOSED" + (f" {closure.note}" if closure.note else ""))
        if plan.closed:
            days.append(plan)
            continue
        plan.flags += F.history_flag(len(hist_dates), cfg)

        hours = list(cfg.open_hours(dname))
        for hour in hours:
            history = [(d, by_cell.get((d, hour), 0.0)) for d in hist_dates]
            avg = _average([v for _, v in history], cfg.statistic)
            mult, notes = 1.0, []
            for e in todays:
                if e.covers(date, hour):
                    mult *= e.multiplier
                    if e.note:
                        notes.append(e.note)
            projected = avg * mult
            floor = cfg.floor_for(dname, hour)
            st = staff_hour(projected, floor, cfg)
            plan.hours.append(HourPlan(
                date=date, hour=hour, history=history, average=avg, multiplier=mult,
                projected_sales=projected, labor_target=labor_dollars(projected, cfg),
                people_math=st.math, people_needed=st.needed, floor=floor,
                floor_applied=st.floor_applied, heads=st.heads,
                flags=F.deviation_flags(history, avg, cfg) + F.cap_flag(st.needed, cfg)
                + F.event_flag(mult, "; ".join(notes)),
            ))

        # Optional shift rules work on the whole day at once.
        scheduled = apply_shift_rules([h.heads for h in plan.hours], hours[0],
                                      {h.hour: h.projected_sales for h in plan.hours},
                                      [h.floor for h in plan.hours], cfg)
        for h, s in zip(plan.hours, scheduled):
            h.heads = s
        days.append(plan)

    return WeekPlan(cfg=cfg, week_start=week_start, history_start=h_start, history_end=h_end, days=days)
