"""Load daily closing prices into prices_staging.

Library use:   load_prices(engine, start, end) -> rows loaded
Command line:  python -m src.ingest.prices --start 2026-12-01 --end 2026-12-05
"""
import argparse
import logging
from datetime import date, timedelta

import pandas as pd
import yfinance as yf
from sqlalchemy import text

from src.db import get_engine
from src.logging_setup import setup_logging

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

SOURCE = "yfinance"


def get_tickers(engine) -> list[str]:
    """Tickers of active securities in security_master."""
    with engine.connect() as conn:
        return list(conn.execute(
            text("SELECT ticker FROM security_master WHERE is_active ORDER BY ticker")
        ).scalars())


def download_prices(tickers: list[str], start: date, end: date) -> pd.DataFrame:
    """Return a long DataFrame with columns: ticker, price_date, close_price, source."""
    raw = yf.download(tickers, start=start, end=end + timedelta(days=1),
                      auto_adjust=False, progress=False)   # end is exclusive, hence +1 day
    if raw.empty:
        return pd.DataFrame(columns=["ticker", "price_date", "close_price", "source"])
    long = raw["Close"].stack().rename("close_price").reset_index()
    long.columns = ["price_date", "ticker", "close_price"]
    long = long.dropna(subset=["close_price"])            # a day with no price is no row
    long["price_date"] = pd.to_datetime(long["price_date"]).dt.date
    long["source"] = SOURCE
    return long[["ticker", "price_date", "close_price", "source"]]


def load_to_staging(engine, df: pd.DataFrame, start: date, end: date) -> int:
    """Replace this source's staged prices for start..end. Return rows inserted."""
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM prices_staging "
                 "WHERE source = :src AND price_date BETWEEN :s AND :e"),
            {"src": SOURCE, "s": start, "e": end},
        )
        df.to_sql("prices_staging", conn, if_exists="append", index=False)
    return len(df)


def load_prices(engine, start: date, end: date) -> int:
    """Download and stage prices for start..end. Return rows loaded."""
    tickers = get_tickers(engine)
    log.info("Downloading prices for %d tickers, %s to %s", len(tickers), start, end)
    df = download_prices(tickers, start, end)
    if df.empty:
        log.warning("No prices returned for %s to %s (market closed?)", start, end)
    missing = set(tickers) - set(df["ticker"])
    if missing and not df.empty:
        log.warning("No price for %d ticker(s): %s", len(missing), ", ".join(sorted(missing)))
    n = load_to_staging(engine, df, start, end)
    log.info("Staged %d prices", n)
    return n


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    args = parser.parse_args()

    setup_logging(args.end)
    n = load_prices(get_engine(), args.start, args.end)
    log.info("Done: %d prices for %s to %s", n, args.start, args.end)


if __name__ == "__main__":
    main()