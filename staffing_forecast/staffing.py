"""Sales -> labor dollars -> people. Pure functions, no I/O.

The default method (labor_pct):

    labor dollars = projected sales x target labor %
    people        = labor dollars / average hourly pay rate      (rounded to whole people)
    then          : raise to the minimum staffing floor, cap at max_staff

The optional thresholds method adds one person each time hourly sales pass a cutoff.
The optional shift rules turn the hour-by-hour need into schedulable shifts.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .config import Config


def labor_dollars(sales: float, cfg: Config) -> float:
    """Labor dollars the hour can afford at the target labor %."""
    return sales * cfg.target_labor_pct


def people_from_sales(sales: float, cfg: Config) -> float:
    """Unrounded people the sales justify, before floors and the cap."""
    if cfg.method == "thresholds":
        return float(1 + sum(sales > cut for cut in cfg.thresholds))
    return labor_dollars(sales, cfg) / cfg.hourly_pay_rate


def round_people(x: float, rounding: str = "nearest") -> int:
    """Whole people. nearest rounds halves up (2.5 -> 3); up always rounds up (2.1 -> 3)."""
    if rounding == "up":
        return max(0, math.ceil(round(x, 9)))
    return max(0, math.floor(x + 0.5))


@dataclass(frozen=True)
class HourStaffing:
    math: float          # unrounded people from the sales math
    needed: int          # rounded, before floor and cap
    heads: int           # final people on the floor
    floor_applied: bool  # the floor raised staffing above the sales math
    capped: bool         # the sales math wanted more than max_staff


def staff_hour(sales: float, floor: int, cfg: Config) -> HourStaffing:
    raw = people_from_sales(sales, cfg)
    needed = round_people(raw, cfg.rounding)
    heads = max(needed, floor)
    capped = heads > cfg.max_staff
    return HourStaffing(math=raw, needed=needed, heads=min(heads, cfg.max_staff),
                        floor_applied=needed < floor, capped=capped)


# ---- Optional shift rules -------------------------------------------------------------
# Headcount is treated as stacked layers: layer 1 is everyone's first person, layer 2 the
# second person, and so on. Each layer is a set of runs (consecutive hours that need that
# person). Short runs are stretched into a minimum-length shift, placed over the busiest
# window that still contains the original run. Separate bursts are never bridged.

def runs_for_level(heads: list[int], k: int, lo: int) -> list[list[int]]:
    """[start, end) runs of consecutive hours where heads >= k. heads[0] is hour lo."""
    out, start = [], None
    for i, b in enumerate(heads):
        if b >= k and start is None:
            start = lo + i
        if b < k and start is not None:
            out.append([start, lo + i])
            start = None
    if start is not None:
        out.append([start, lo + len(heads)])
    return out


def stretch_runs(runs: list[list[int]], lo: int, hi: int, weight: dict, min_len: int) -> list[list[int]]:
    """Make every run at least min_len hours inside [lo, hi), merging any that then overlap."""
    out = []
    for r in sorted(r[:] for r in runs):
        if r[1] - r[0] < min_len:
            best = None
            for st in range(max(lo, r[1] - min_len), min(r[0], hi - min_len) + 1):
                score = sum(weight.get(h, 0.0) for h in range(st, st + min_len))
                if best is None or score >= best[0]:  # ties go to the later window
                    best = (score, st)
            st = best[1] if best else lo
            r = [st, min(st + min_len, hi)]
        if out and r[0] < out[-1][1]:
            out[-1][1] = max(out[-1][1], r[1])
        else:
            out.append(r)
    return out


def apply_shift_rules(heads: list[int], lo: int, weight: dict, floors: list[int], cfg: Config) -> list[int]:
    """Scheduled people per hour after the optional minimum-shift and lone-hour rules.

    weight: hour -> projected sales, used to place stretched shifts over the busiest window.
    The result never drops below the floors and never exceeds the original peak.
    """
    if not heads or (cfg.min_shift_hours <= 1 and not cfg.lone_hours_run_thin):
        return list(heads)
    hi = lo + len(heads)
    need = 2 if cfg.lone_hours_run_thin else 1
    sched = [0] * len(heads)
    for k in range(1, max(heads) + 1):
        runs = runs_for_level(heads, k, lo)
        if k > 1:  # layer 1 (the person running the shift) covers open hours as-is
            runs = [r for r in runs if r[1] - r[0] >= need]
            runs = stretch_runs(runs, lo, hi, weight, max(cfg.min_shift_hours, 1))
        for s, e in runs:
            for h in range(s, e):
                sched[h - lo] += 1
    return [max(s, f) for s, f in zip(sched, floors)]
