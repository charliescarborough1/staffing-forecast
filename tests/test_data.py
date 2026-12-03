"""Input parsing, the synthetic generator and the optional Square adapter (no network)."""
import datetime as dt

import pandas as pd
import pytest

from staffing_forecast.adapters.square import order_net_cents, orders_to_hourly
from staffing_forecast.config import Config, ConfigError, from_dict, load_config
from staffing_forecast.data_io import DataError, load_events, load_sales
from staffing_forecast.synthetic import generate_sales


def test_transaction_level_csv_is_bucketed_by_hour(tmp_path):
    p = tmp_path / "tickets.csv"
    p.write_text("timestamp,Sales\n2026-03-02 12:05,10.00\n2026-03-02 12:55,5.50\n2026-03-02 13:10,8\n")
    df = load_sales(p)
    assert df[["hour", "net_sales"]].values.tolist() == [[12, 15.5], [13, 8.0]]


def test_bad_csv_is_rejected(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("when,total\nx,1\n")
    with pytest.raises(DataError):
        load_sales(p)


def test_events_file_with_comments(tmp_path):
    p = tmp_path / "events.csv"
    p.write_text("# note\ndate,multiplier,start_hour,end_hour,note\n2026-03-06,1.5,17,21,Game\n2026-03-08,0,,,Closed\n")
    a, b = load_events(p)
    assert (a.multiplier, a.covers(dt.date(2026, 3, 6), 17), a.covers(dt.date(2026, 3, 6), 21)) == (1.5, True, False)
    assert b.closes_store


def test_shipped_config_loads():
    c = load_config("config.yaml")
    assert c.store_name == "Demo Store" and c.hours["Sat"] == (10, 22)


def test_config_rejects_percent_written_as_whole_number():
    with pytest.raises(ConfigError):
        from_dict({"labor": {"target_labor_pct": 24}})


def test_synthetic_data_has_a_realistic_shape():
    cfg = Config()
    df = generate_sales(cfg, end=dt.date(2026, 7, 26), weeks=8, seed=1)
    df["date"] = pd.to_datetime(df["date"])
    assert set(df["hour"]) <= set(range(11, 21))
    daily = df.groupby("date")["net_sales"].sum()
    by_dow = daily.groupby(daily.index.day_of_week).mean()
    assert by_dow[5] > by_dow[1] * 1.3          # Saturday well above Tuesday
    weekday = df[df["date"].dt.day_of_week < 5].groupby("hour")["net_sales"].mean()
    assert weekday[19] > weekday[15] * 1.8      # evening rush beats the afternoon lull
    assert weekday[12] > weekday[15] * 1.8      # and so does lunch
    assert (df["net_sales"] > 0).all()
    again = generate_sales(cfg, end=dt.date(2026, 7, 26), weeks=8, seed=1)
    assert again["net_sales"].tolist() == df["net_sales"].tolist()  # seeded = reproducible


def test_square_orders_become_local_hourly_rows():
    orders = [  # 16:15Z = 11:15 in Chicago (CDT); net = 1100 - 100 tax - 50 tip
        {"closed_at": "2026-06-01T16:15:00Z", "total_money": {"amount": 1100},
         "total_tax_money": {"amount": 100}, "total_tip_money": {"amount": 50}},
        {"closed_at": "2026-06-01T16:45:00Z", "total_money": {"amount": 500}},
    ]
    df = orders_to_hourly(orders, "America/Chicago")
    assert df.to_dict("records") == [{"date": "2026-06-01", "hour": 11, "net_sales": 14.5, "order_count": 2}]
    assert order_net_cents({"total_money": {"amount": 900}, "net_amounts": {"total_money": {"amount": 700}}}) == 700
