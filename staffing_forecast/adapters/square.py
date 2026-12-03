"""OPTIONAL: export completed Square orders as the hourly sales CSV this project reads.

Nothing else in the package imports this module, and it is not needed for the demo.
It needs the `requests` package (pip install requests) and two environment variables:

    SQUARE_ACCESS_TOKEN   a Square access token with ORDERS_READ permission
    SQUARE_LOCATION_ID    the location to export

    staffing-forecast square-export --days 21 --timezone America/Chicago --out data/sales.csv

Credentials are only ever read from the environment; never put them in config.yaml.
"""
from __future__ import annotations

import datetime as dt
import os
from collections import defaultdict
from zoneinfo import ZoneInfo

import pandas as pd

BASE_URL = "https://connect.squareup.com/v2"
API_VERSION = "2024-10-17"


class SquareError(RuntimeError):
    """A non-2xx Square response, carrying Square's own error text."""


def _cents(obj: dict | None, key: str) -> int:
    return int(((obj or {}).get(key) or {}).get("amount", 0) or 0)


def order_net_cents(order: dict) -> int:
    """Net sales for one order: total less tax, tip and service charges.
    Uses net_amounts (net of returns) when Square provides it."""
    src = order.get("net_amounts") or {
        "total_money": order.get("total_money"),
        "tax_money": order.get("total_tax_money"),
        "tip_money": order.get("total_tip_money"),
        "service_charge_money": order.get("total_service_charge_money"),
    }
    return (_cents(src, "total_money") - _cents(src, "tax_money")
            - _cents(src, "tip_money") - _cents(src, "service_charge_money"))


def orders_to_hourly(orders: list[dict], timezone: str) -> pd.DataFrame:
    """Bucket orders into local (date, hour) rows: date, hour, net_sales, order_count."""
    tz = ZoneInfo(timezone)
    cells = defaultdict(lambda: [0, 0])
    for o in orders:
        ts = o.get("closed_at") or o.get("created_at")
        if not ts:
            continue
        t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(tz)
        c = cells[(t.date().isoformat(), t.hour)]
        c[0] += order_net_cents(o)
        c[1] += 1
    rows = [{"date": d, "hour": h, "net_sales": round(cents / 100, 2), "order_count": n}
            for (d, h), (cents, n) in sorted(cells.items())]
    return pd.DataFrame(rows, columns=["date", "hour", "net_sales", "order_count"])


def fetch_completed_orders(token: str, location_id: str, start_iso: str, end_iso: str) -> list[dict]:
    """All COMPLETED orders closed in [start_iso, end_iso) for one location (follows pagination)."""
    import requests  # optional dependency, only needed for this adapter

    headers = {"Authorization": f"Bearer {token}", "Square-Version": API_VERSION,
               "Content-Type": "application/json"}
    body = {
        "location_ids": [location_id],
        "limit": 500,
        "query": {
            "filter": {
                "state_filter": {"states": ["COMPLETED"]},
                "date_time_filter": {"closed_at": {"start_at": start_iso, "end_at": end_iso}},
            },
            "sort": {"sort_field": "CLOSED_AT", "sort_order": "ASC"},
        },
    }
    orders, cursor = [], None
    while True:
        if cursor:
            body["cursor"] = cursor
        r = requests.post(f"{BASE_URL}/orders/search", headers=headers, json=body, timeout=60)
        if not r.ok:
            try:
                errs = r.json().get("errors") or []
                detail = "; ".join(f"{e.get('code')}: {e.get('detail') or e.get('category')}" for e in errs)
            except ValueError:
                detail = r.text[:200]
            raise SquareError(f"Square orders search returned {r.status_code}. {detail}".strip())
        data = r.json()
        orders += data.get("orders", [])
        cursor = data.get("cursor")
        if not cursor:
            return orders


def export_hourly(days: int, timezone: str, end: dt.date | None = None) -> pd.DataFrame:
    """Hourly rows for the `days` full local days ending yesterday (or before `end`)."""
    token = os.environ.get("SQUARE_ACCESS_TOKEN")
    location = os.environ.get("SQUARE_LOCATION_ID")
    if not token or not location:
        raise SquareError("set SQUARE_ACCESS_TOKEN and SQUARE_LOCATION_ID in the environment first")
    tz = ZoneInfo(timezone)
    end = end or dt.datetime.now(tz).date()
    end_dt = dt.datetime.combine(end, dt.time(), tz)
    start_dt = end_dt - dt.timedelta(days=days)
    orders = fetch_completed_orders(token, location, start_dt.isoformat(), end_dt.isoformat())
    return orders_to_hourly(orders, timezone)
