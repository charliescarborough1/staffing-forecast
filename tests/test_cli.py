"""End to end: generate data, forecast it, check the files."""
import pandas as pd

from staffing_forecast.cli import main


def test_demo_end_to_end(tmp_path):
    data, out = tmp_path / "sales.csv", tmp_path / "out"
    assert main(["demo", "--data", str(data), "--out", str(out), "--no-chart"]) == 0
    grid = pd.read_csv(out / "headcount_grid.csv")
    assert len(grid) == 7 and {"body_hours", "projected_sales", "labor_cost"} <= set(grid.columns)
    detail = pd.read_csv(out / "forecast_detail.csv")
    assert (detail["heads"] >= detail["floor"]).all()
    assert grid["body_hours"].sum() == detail["heads"].sum()
    assert "Week totals" in (out / "summary.txt").read_text()


def test_bad_config_returns_error_code(tmp_path, capsys):
    bad = tmp_path / "c.yaml"
    bad.write_text("labor: {target_labor_pct: 30}\n")
    assert main(["generate", "--config", str(bad), "--out", str(tmp_path / "x.csv")]) == 2
    assert "target_labor_pct" in capsys.readouterr().err
