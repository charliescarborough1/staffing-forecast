"""Synthetic hourly sales for a fictional store, so the project runs without any real data.

The shape is built from a few multiplicative pieces, each easy to reason about:

  daily sales  = base x weekday factor x seasonality x slow growth x day noise x (rare spike)
  hourly sales = daily sales x share of the day for that hour x hour noise

- weekday factor : Mon-Wed slowest, Friday and Saturday busiest
- hour profile   : a lunch peak, an afternoon lull and an evening rush (weekends run flatter)
- seasonality    : a smooth yearly cycle that peaks in mid-summer
- noise          : log-normal, so sales never go negative
- spikes         : roughly one day in 25 gets a 50-90% bump (a local event nobody planned for),
                   which is exactly what the outlier flag is meant to catch
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd

from .config import DAYS, Config

BASE_DAILY_SALES = 2400.0
AVG_TICKET = 11.50
WEEKDAY_FACTOR = {"Mon": 0.80, "Tue": 0.82, "Wed": 0.88, "Thu": 0.97, "Fri": 1.30, "Sat": 1.45, "Sun": 1.10}

# Relative demand by hour of day (24h clock). Hours outside the store's open hours are ignored.
WEEKDAY_PROFILE = {9: 0.20, 10: 0.30, 11: 0.65, 12: 1.00, 13: 0.85, 14: 0.45, 15: 0.40,
                   16: 0.50, 17: 0.85, 18: 1.10, 19: 1.15, 20: 0.85, 21: 0.50, 22: 0.25}
WEEKEND_PROFILE = {9: 0.30, 10: 0.45, 11: 0.70, 12: 0.95, 13: 0.95, 14: 0.80, 15: 0.75,
                   16: 0.75, 17: 0.90, 18: 1.10, 19: 1.10, 20: 0.90, 21: 0.60, 22: 0.30}

DEMO_END = dt.date(2026, 10, 25)  # a Sunday; keeps the demo and README output reproducible


def seasonality(day: dt.date, amplitude: float = 0.20, peak_doy: int = 196) -> float:
    """Smooth yearly cycle, highest around mid-July."""
    return 1 + amplitude * math.cos(2 * math.pi * (day.timetuple().tm_yday - peak_doy) / 365.25)


def generate_sales(cfg: Config, end: dt.date = DEMO_END, weeks: int = 8, seed: int = 42,
                   base_daily_sales: float = BASE_DAILY_SALES) -> pd.DataFrame:
    """Hourly sales rows (date, hour, net_sales, order_count) for `weeks` weeks ending on `end`."""
    rng = np.random.default_rng(seed)
    start = end - dt.timedelta(days=7 * weeks - 1)
    rows = []
    for i in range(7 * weeks):
        day = start + dt.timedelta(days=i)
        name = DAYS[day.weekday()]
        hours = list(cfg.open_hours(name))
        if not hours:
            continue
        growth = 1 + 0.03 * i / 365  # ~3% a year
        daily = (base_daily_sales * WEEKDAY_FACTOR[name] * seasonality(day) * growth
                 * rng.lognormal(0, 0.08))
        if rng.random() < 0.04:
            daily *= rng.uniform(1.5, 1.9)
        profile = WEEKEND_PROFILE if name in ("Sat", "Sun") else WEEKDAY_PROFILE
        weights = np.array([profile.get(h, 0.2) for h in hours])
        shares = weights / weights.sum()
        for h, share in zip(hours, shares):
            sales = daily * share * rng.lognormal(0, 0.15)
            orders = max(1, int(round(sales / (AVG_TICKET * rng.lognormal(0, 0.10)))))
            rows.append({"date": day.isoformat(), "hour": h,
                         "net_sales": round(sales, 2), "order_count": orders})
    return pd.DataFrame(rows, columns=["date", "hour", "net_sales", "order_count"])
