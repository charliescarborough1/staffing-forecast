"""Read POS-agnostic sales CSVs and event override files.

Two sales layouts are accepted (column names are case-insensitive):

  hourly       : date, hour, net_sales [, order_count]
  transactions : timestamp, net_sales [, order_count]   (one row per ticket; bucketed by hour)

`sales` and `amount` are accepted as aliases for `net_sales`. Rows for the same
date and hour are summed, so either an hourly export or a raw ticket export works.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

SALES_ALIASES = ("net_sales", "sales", "amount")


class DataError(ValueError):
    """The input file is missing required columns or has unreadable values."""


def load_sales(path: str | Path) -> pd.DataFrame:
    """Return a DataFrame with columns date (datetime.date), hour (int), net_sales, order_count."""
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    sales_col = next((c for c in SALES_ALIASES if c in df.columns), None)
    if sales_col is None:
        raise DataError(f"{path}: needs a net_sales column (or sales / amount)")

    if "timestamp" in df.columns:
        ts = pd.to_datetime(df["timestamp"], errors="coerce")
        if ts.isna().any():
            raise DataError(f"{path}: unreadable timestamp on row {int(ts.isna().idxmax()) + 2}")
        df["date"], df["hour"] = ts.dt.date, ts.dt.hour
    elif {"date", "hour"} <= set(df.columns):
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
        if df["date"].isna().any():
            raise DataError(f"{path}: unreadable date on row {int(df['date'].isna().idxmax()) + 2}")
        df["hour"] = pd.to_numeric(df["hour"], errors="coerce")
        if df["hour"].isna().any() or not df["hour"].between(0, 23).all():
            raise DataError(f"{path}: hour must be a whole number from 0 to 23")
        df["hour"] = df["hour"].astype(int)
    else:
        raise DataError(f"{path}: needs either a timestamp column or date + hour columns")

    df["net_sales"] = pd.to_numeric(df[sales_col], errors="coerce").fillna(0.0)
    df["order_count"] = pd.to_numeric(df["order_count"], errors="coerce").fillna(0) if "order_count" in df else 0
    out = df.groupby(["date", "hour"], as_index=False)[["net_sales", "order_count"]].sum()
    return out.sort_values(["date", "hour"]).reset_index(drop=True)


@dataclass(frozen=True)
class Event:
    """A manual override for a forecast date: a holiday, local event, catering order, closure..."""
    date: dt.date
    multiplier: float                 # 1.3 = 30% busier, 0 = closed
    start_hour: Optional[int] = None  # None = whole day
    end_hour: Optional[int] = None    # exclusive
    note: str = ""

    def covers(self, day: dt.date, hour: int) -> bool:
        if day != self.date:
            return False
        lo = 0 if self.start_hour is None else self.start_hour
        hi = 24 if self.end_hour is None else self.end_hour
        return lo <= hour < hi

    @property
    def closes_store(self) -> bool:
        return self.multiplier == 0 and self.start_hour is None and self.end_hour is None


def load_events(path: str | Path | None) -> list[Event]:
    """Columns: date, multiplier [, start_hour, end_hour, note]. Lines starting with # are ignored."""
    if not path:
        return []
    df = pd.read_csv(path, comment="#", skip_blank_lines=True, dtype=str).fillna("")
    df.columns = [c.strip().lower() for c in df.columns]
    if not {"date", "multiplier"} <= set(df.columns):
        raise DataError(f"{path}: needs date and multiplier columns")
    events = []
    for i, r in df.iterrows():
        try:
            events.append(Event(
                date=dt.date.fromisoformat(r["date"].strip()),
                multiplier=float(r["multiplier"]),
                start_hour=int(r["start_hour"]) if r.get("start_hour", "").strip() else None,
                end_hour=int(r["end_hour"]) if r.get("end_hour", "").strip() else None,
                note=r.get("note", "").strip(),
            ))
        except ValueError as e:
            raise DataError(f"{path}: bad value on data row {i + 1}: {e}") from None
        if events[-1].multiplier < 0:
            raise DataError(f"{path}: multiplier cannot be negative (row {i + 1})")
    return events
