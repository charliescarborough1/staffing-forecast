"""The core math: sales -> labor dollars -> people, then floors, cap and shift rules."""
import pytest

from staffing_forecast.config import Config
from staffing_forecast.staffing import apply_shift_rules, people_from_sales, round_people, staff_hour


def test_labor_pct_math(cfg):
    # $300 x 30% = $90 of labor; $90 / $15 per hour = 6.0 people
    assert people_from_sales(300, cfg) == pytest.approx(6.0)
    assert people_from_sales(125, cfg) == pytest.approx(2.5)


@pytest.mark.parametrize("x, nearest, up", [(2.5, 3, 3), (2.49, 2, 3), (2.01, 2, 3), (3.0, 3, 3), (0.0, 0, 0)])
def test_rounding(x, nearest, up):
    assert round_people(x, "nearest") == nearest
    assert round_people(x, "up") == up


def test_floor_raises_slow_hours(cfg):
    st = staff_hour(20, floor=2, cfg=cfg)  # $20 -> 0.4 people -> 0, floor makes it 2
    assert (st.needed, st.heads, st.floor_applied, st.capped) == (0, 2, True, False)


def test_cap_limits_busy_hours(cfg):
    st = staff_hour(500, floor=1, cfg=cfg)  # 10 people wanted, max_staff is 6
    assert (st.needed, st.heads, st.capped) == (10, 6, True)


def test_floors_by_position_in_day(cfg):
    # open 11-21, opening floor 2 for 1 hour, closing floor 2 for the last 2 hours
    assert [cfg.floor_for("Mon", h) for h in (11, 12, 18, 19, 20)] == [2, 1, 1, 2, 2]
    assert cfg.floor_for("Mon", 21) == 0  # closed


def test_thresholds_method():
    c = Config(method="thresholds", thresholds=[100, 250, 450]).validate()
    assert [people_from_sales(s, c) for s in (0, 100, 101, 300, 999)] == [1, 1, 2, 3, 4]


def test_min_shift_stretches_a_lone_busy_hour(cfg):
    cfg.min_shift_hours = 3
    heads = [1, 1, 2, 1, 1, 1]  # one busy hour at 13:00
    weight = {11: 10, 12: 10, 13: 90, 14: 60, 15: 10, 16: 10}
    out = apply_shift_rules(heads, 11, weight, [1] * 6, cfg)
    assert out == [1, 1, 2, 2, 2, 1]  # 3-hour shift placed over the busiest window 13-16


def test_lone_hour_runs_thin_but_never_below_floor(cfg):
    cfg.lone_hours_run_thin = True
    out = apply_shift_rules([1, 2, 1, 2, 2], 11, {}, [1, 1, 1, 2, 2], cfg)
    assert out == [1, 1, 1, 2, 2]


def test_shift_rules_off_by_default(cfg):
    assert apply_shift_rules([1, 3, 1], 11, {}, [1, 1, 1], cfg) == [1, 3, 1]
