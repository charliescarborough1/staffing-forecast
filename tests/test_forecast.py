"""Trailing averages, event overrides, flags and week totals."""
import datetime as dt

import pandas as pd
import pytest

from staffing_forecast.data_io import Event
from staffing_forecast.forecast import ForecastError, build_week, default_week_start

from .conftest import WEEK_START, hourly_rows


def history(sales_fn, weeks=3):
    return hourly_rows(WEEK_START - dt.timedelta(days=7 * weeks), 7 * weeks, sales_fn)


def hour(plan, day_idx, h):
    return next(x for x in plan.days[day_idx].hours if x.hour == h)


def test_trailing_average_uses_last_three_weeks_only(cfg):
    # An older week at $900 must be ignored; the last 3 Mondays at 12:00 are 60, 90, 120 -> avg 90
    old = hourly_rows(WEEK_START - dt.timedelta(days=28), 7, lambda d, h: 900)
    week_of = lambda d: (d - (WEEK_START - dt.timedelta(days=21))).days // 7  # 0, 1, 2
    new = history(lambda d, h: {0: 60, 1: 90, 2: 120}[week_of(d)] if h == 12 else 30)
    plan = build_week(pd.concat([old, new]), cfg, week_start=WEEK_START)
    mon_noon = hour(plan, 0, 12)
    assert mon_noon.average == pytest.approx(90)
    assert mon_noon.projected_sales == pytest.approx(90)
    assert mon_noon.labor_target == pytest.approx(27)       # 90 x 30%
    assert mon_noon.people_math == pytest.approx(1.8)       # 27 / 15
    assert mon_noon.heads == 2


def test_missing_hour_counts_as_zero_sales(cfg):
    # Store traded all 3 Mondays, but 15:00 only had sales once ($90) -> average $30, not $90
    seen = set()
    def fn(d, h):
        if h != 15:
            return 40
        if d.weekday() == 0 and not seen:
            seen.add(d)
            return 90
        return None
    plan = build_week(history(fn), cfg, week_start=WEEK_START)
    assert hour(plan, 0, 15).average == pytest.approx(30)


def test_excluded_date_drops_out_and_flags_thin_history(cfg):
    cfg.exclude_dates = [WEEK_START - dt.timedelta(days=7)]
    plan = build_week(history(lambda d, h: 50), cfg, week_start=WEEK_START)
    assert plan.days[0].history_dates == 2
    assert "HISTORY only 2 of 3 weeks" in plan.days[0].flags
    assert plan.days[1].history_dates == 3


def test_event_multiplier_and_closure(cfg):
    events = [Event(WEEK_START + dt.timedelta(days=4), 2.0, 18, 21, "Game night"),
              Event(WEEK_START + dt.timedelta(days=6), 0.0, note="Holiday")]
    plan = build_week(history(lambda d, h: 100), cfg, events, WEEK_START)
    fri = plan.days[4]
    assert hour(plan, 4, 17).projected_sales == pytest.approx(100)
    assert hour(plan, 4, 18).projected_sales == pytest.approx(200)
    assert "EVENT x2.00 Game night" in hour(plan, 4, 18).flags
    sun = plan.days[6]
    assert sun.closed and sun.body_hours == 0 and sun.flags == ["CLOSED Holiday"]
    assert fri.body_hours > plan.days[3].body_hours


def test_outlier_flag_points_at_the_odd_date(cfg):
    spike = WEEK_START - dt.timedelta(days=7)  # last Monday
    plan = build_week(history(lambda d, h: 300 if (d == spike and h == 13) else 100), cfg,
                      week_start=WEEK_START)
    # 13:00 history is 100, 100, 300 -> avg 166.7; the 300 day is +80%
    assert hour(plan, 0, 13).flags == [f"OUTLIER {spike.isoformat()} +80%"]
    assert hour(plan, 0, 12).flags == []


def test_week_totals_and_budget(cfg):
    plan = build_week(history(lambda d, h: 100), cfg, week_start=WEEK_START)
    # every open hour: $100 -> 2.0 people; 10 hours x 7 days; closing/opening floors are 2 -> 140 body-hours
    assert plan.body_hours == 140
    assert plan.projected_sales == pytest.approx(7000)
    assert plan.labor_cost == pytest.approx(140 * 15)
    assert plan.labor_budget == pytest.approx(7000 * 0.30)
    cfg.weekly_budget = 2000
    assert plan.labor_budget == 2000


def test_default_week_is_monday_after_data(cfg):
    df = history(lambda d, h: 10)
    assert default_week_start(df) == WEEK_START


def test_no_history_is_an_error(cfg):
    with pytest.raises(ForecastError):
        build_week(history(lambda d, h: 10), cfg, week_start=WEEK_START + dt.timedelta(days=56))
