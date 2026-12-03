"""Hourly staffing forecast: trailing sales averages -> labor dollars -> headcount."""
from .config import Config, load_config
from .data_io import Event, load_events, load_sales
from .forecast import WeekPlan, build_week

__all__ = ["Config", "Event", "WeekPlan", "build_week", "load_config", "load_events", "load_sales"]
__version__ = "1.0.0"
