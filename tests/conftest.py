import datetime as dt

import pandas as pd
import pytest

from staffing_forecast.config import DAYS, Config

WEEK_START = dt.date(2026, 3, 2)  # a Monday


@pytest.fixture
def cfg():
    """Simple store: open 11-21 every day, $15/hr, 30% labor, floors 1 / 2 / 2."""
    return Config(hours={d: (11, 21) for d in DAYS}, hourly_pay_rate=15.0, target_labor_pct=0.30,
                  max_staff=6, deviation_pct=0.40, deviation_min_sales=50).validate()


def hourly_rows(start, days, sales_fn):
    """Rows for `days` days from `start`; sales_fn(date, hour) -> sales (None = no row)."""
    rows = []
    for i in range(days):
        d = start + dt.timedelta(days=i)
        for h in range(11, 21):
            v = sales_fn(d, h)
            if v is not None:
                rows.append({"date": d, "hour": h, "net_sales": float(v), "order_count": 1})
    return pd.DataFrame(rows)
