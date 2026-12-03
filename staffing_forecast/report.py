"""Turn a WeekPlan into CSVs, a console table and a heatmap PNG."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .forecast import WeekPlan


def fmt_hour(h: int) -> str:
    return f"{h % 12 or 12}{'a' if h < 12 else 'p'}"


def hour_span(plan: WeekPlan) -> list[int]:
    hours = sorted({h.hour for d in plan.days for h in d.hours})
    return list(range(hours[0], hours[-1] + 1)) if hours else []


def grid_frame(plan: WeekPlan) -> pd.DataFrame:
    """One row per day: people per hour, then day totals. Closed hours are blank."""
    rows = []
    for d in plan.days:
        row = {"date": d.date.isoformat(), "day": d.day}
        for h in hour_span(plan):
            row[fmt_hour(h)] = d.heads_at(h)
        row.update({"body_hours": d.body_hours, "projected_sales": round(d.projected_sales, 2),
                    "labor_cost": round(d.body_hours * plan.cfg.hourly_pay_rate, 2)})
        rows.append(row)
    df = pd.DataFrame(rows)
    hour_cols = [fmt_hour(h) for h in hour_span(plan)]
    df[hour_cols] = df[hour_cols].astype("Int64")
    return df


def detail_frame(plan: WeekPlan) -> pd.DataFrame:
    """One row per open hour with every intermediate number, so the math can be audited."""
    rows = []
    for d in plan.days:
        for h in d.hours:
            rows.append({
                "date": h.date.isoformat(), "day": d.day, "hour": h.hour,
                "history": " ".join(f"{v:.0f}" for _, v in h.history),
                "trailing_avg": round(h.average, 2), "event_multiplier": h.multiplier,
                "projected_sales": round(h.projected_sales, 2), "labor_target": round(h.labor_target, 2),
                "people_math": round(h.people_math, 2), "people_needed": h.people_needed,
                "floor": h.floor, "floor_applied": h.floor_applied, "heads": h.heads,
                "flags": " | ".join(h.flags), "day_flags": " | ".join(d.flags),
            })
    return pd.DataFrame(rows)


def money(x: float) -> str:
    return f"{'-' if x < 0 else '+'}${abs(x):,.2f}"


def flag_lines(plan: WeekPlan) -> list[str]:
    """Flags grouped per day, so one outlier date or one event reads as a single line."""
    lines = []
    for d in plan.days:
        for f in d.flags:
            lines.append(f"  {d.day} {d.date:%m/%d}  {f}")
        groups: dict = {}
        for h in d.hours:
            for f in h.flags:
                if f.startswith("OUTLIER"):
                    _, date, pct = f.split()
                    g = groups.setdefault(("OUTLIER", date), {"hours": [], "pcts": []})
                    g["pcts"].append(int(pct.rstrip("%")))
                else:
                    g = groups.setdefault((f, None), {"hours": [], "pcts": []})
                g["hours"].append(h.hour)
        for (f, date), g in groups.items():
            hrs = ", ".join(fmt_hour(x) for x in g["hours"])
            if f == "OUTLIER":
                lo, hi = min(g["pcts"]), max(g["pcts"])
                rng = f"{lo:+d}%" if lo == hi else f"{lo:+d}% to {hi:+d}%"
                text = f"OUTLIER: {date} ran {rng} vs. the average (check it; exclude it if it was a one-off)"
            else:
                text = f
            lines.append(f"  {d.day} {d.date:%m/%d}  [{hrs}]  {text}")
    return lines


def summary_lines(plan: WeekPlan) -> list[str]:
    c = plan.cfg
    week_end = plan.days[-1].date
    out = [
        f"{c.store_name}: staffing forecast for {plan.week_start:%a %b %d} - {week_end:%a %b %d, %Y}",
        f"History: {plan.history_start} to {plan.history_end} ({c.history_weeks}-week trailing {c.statistic}), "
        f"method: {c.method}, target labor {c.target_labor_pct:.0%} at ${c.hourly_pay_rate:.2f}/hr",
        "",
        "People on the floor by hour",
    ]
    hours = hour_span(plan)
    head = f"{'':<10}" + "".join(f"{fmt_hour(h):>4}" for h in hours) + f"{'body-hrs':>10}{'sales':>10}{'labor %':>9}"
    out += [head, "-" * len(head)]
    for d in plan.days:
        cells = []
        for h in hours:
            hp = next((x for x in d.hours if x.hour == h), None)
            cells.append(f"{'':>4}" if hp is None else f"{str(hp.heads) + ('!' if hp.flags else ''):>4}")
        sales = d.projected_sales
        pct = f"{d.body_hours * c.hourly_pay_rate / sales:.1%}" if sales else "-"
        label = f"{d.day} {d.date:%m/%d}"
        tail = "   CLOSED" if d.closed else f"{d.body_hours:>10}{sales:>10,.0f}{pct:>9}"
        out.append(f"{label:<10}" + "".join(cells) + tail)
    out.append("-" * len(head))
    out.append("! = flagged hour (see flags below)")

    over = plan.labor_cost - plan.labor_budget
    budget_src = "fixed weekly budget" if c.weekly_budget is not None else f"{c.target_labor_pct:.0%} of projected sales"
    extra = plan.body_hours - plan.math_hours
    if c.method == "thresholds":
        why = "thresholds method, floors, cap"
    else:
        why = "rounding, floors, cap" + (", shift rules" if c.min_shift_hours > 1 or c.lone_hours_run_thin else "")
    out += [
        "",
        "Week totals",
        f"  Projected sales        ${plan.projected_sales:>12,.2f}",
        f"  Scheduled body-hours   {plan.body_hours:>13,}",
        f"  Projected labor $      ${plan.labor_cost:>12,.2f}   ({plan.labor_pct:.1%} of sales)",
        f"  Labor budget           ${plan.labor_budget:>12,.2f}   ({budget_src})",
        f"  {'Over' if over > 0 else 'Under'} budget by        ${abs(over):>12,.2f}",
        f"  Body-hours at target % {plan.math_hours:>13,.1f}   (schedule is {extra:+.1f}, "
        f"{money(extra * c.hourly_pay_rate)}: {why})",
    ]

    out += ["", "Flags"] + (flag_lines(plan) or ["  none"])
    return out


def write_heatmap(plan: WeekPlan, path: Path) -> bool:
    """Headcount heatmap. Returns False (and writes nothing) if matplotlib is not installed."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.colors import ListedColormap
        from matplotlib.patches import Rectangle
    except ImportError:
        return False

    hours = hour_span(plan)
    grid = [[d.heads_at(h) for h in hours] for d in plan.days]
    peak = max((v for row in grid for v in row if v is not None), default=1)
    # Single-hue sequential ramp, light -> dark (more people = darker).
    ramp = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]
    cmap = ListedColormap(ramp[: max(peak, 1)])
    cmap.set_bad("#f2f2f2")
    data = [[float("nan") if v is None else v for v in row] for row in grid]

    fig, ax = plt.subplots(figsize=(1.0 + 0.62 * len(hours), 4.2), dpi=150)
    ax.imshow(data, cmap=cmap, vmin=0.5, vmax=max(peak, 1) + 0.5, aspect="auto")
    for y, d in enumerate(plan.days):
        for x, h in enumerate(hours):
            v = grid[y][x]
            if v is None:
                continue
            dark = v > peak * 0.55
            ax.text(x, y, str(v), ha="center", va="center", fontsize=9,
                    color="white" if dark else "#1f1f1f", fontweight="bold")
            hp = next(p for p in d.hours if p.hour == h)
            if hp.flags:
                ax.add_patch(Rectangle((x - 0.47, y - 0.47), 0.94, 0.94, fill=False,
                                       edgecolor="#1f1f1f", linewidth=1.4, linestyle=(0, (2, 1.5))))
    ax.set_xticks(range(len(hours)), [fmt_hour(h) for h in hours], fontsize=8, color="#444444")
    ax.set_yticks(range(7), [f"{d.day} {d.date:%m/%d}" + (f"  {d.body_hours}h" if not d.closed else "  closed")
                             for d in plan.days], fontsize=8, color="#444444")
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xticks([x - 0.5 for x in range(1, len(hours))], minor=True)
    ax.set_yticks([y - 0.5 for y in range(1, 7)], minor=True)
    ax.grid(which="minor", color="white", linewidth=2)
    ax.tick_params(which="minor", length=0)
    c = plan.cfg
    ax.set_title(f"{c.store_name}: people per hour, week of {plan.week_start:%b %d, %Y}", loc="left",
                 fontsize=11, color="#1f1f1f", fontweight="bold")
    fig.text(0.01, 0.01, f"{plan.body_hours} body-hours, ${plan.labor_cost:,.0f} labor vs "
             f"${plan.labor_budget:,.0f} budget ({plan.labor_pct:.1%} of ${plan.projected_sales:,.0f} sales). "
             "Dashed outline = flagged hour.", fontsize=8, color="#444444")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return True


def write_outputs(plan: WeekPlan, out_dir: Path, chart: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {"grid": out_dir / "headcount_grid.csv", "detail": out_dir / "forecast_detail.csv",
             "summary": out_dir / "summary.txt"}
    grid_frame(plan).to_csv(paths["grid"], index=False)
    detail_frame(plan).to_csv(paths["detail"], index=False)
    paths["summary"].write_text("\n".join(summary_lines(plan)) + "\n", encoding="utf-8")
    if chart:
        png = out_dir / "headcount_heatmap.png"
        if write_heatmap(plan, png):
            paths["chart"] = png
    return paths
