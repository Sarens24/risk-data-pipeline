"""NYSE trading days, so the pipeline never runs (or raises false alarms) on a holiday."""
from datetime import date, timedelta
from functools import lru_cache

import pandas_market_calendars as mcal


@lru_cache(maxsize=1)
def _nyse():
    return mcal.get_calendar("NYSE")


def is_trading_day(d: date) -> bool:
    """True if the NYSE is open on d."""
    return len(_nyse().valid_days(start_date=d, end_date=d)) > 0


def previous_trading_day(d: date) -> date:
    """The last NYSE trading day strictly before d."""
    days = _nyse().valid_days(start_date=d - timedelta(days=14), end_date=d - timedelta(days=1))
    return days[-1].date()