"""Load daily FX rates (US dollars per one unit of currency) into fx_rates.

Library use:   load_fx(engine, start, end) -> rows upserted
Command line:  python -m src.ingest.fx --start 2026-12-01 --end 2026-12-05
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

# Yahoo ticker -> the currency it prices. "EURUSD=X" is the price of 1 EUR in USD.
FX_TICKERS = {"EURUSD=X": "EUR", "GBPUSD=X": "GBP"}

UPSERT_SQL = """
    INSERT INTO fx_rates (currency, rate_date, usd_per_unit, source)
    SELECT currency, rate_date, usd_per_unit, source FROM fx_tmp
    ON CONFLICT (currency, rate_date)
    DO UPDATE SET usd_per_unit = EXCLUDED.usd_per_unit,
                  source       = EXCLUDED.source,
                  loaded_at    = now()
"""


def download_fx(start: date, end: date) -> pd.DataFrame:
    """Return a long DataFrame with columns: currency, rate_date, usd_per_unit, source."""
    raw = yf.download(list(FX_TICKERS), start=start, end=end + timedelta(days=1),
                      auto_adjust=False, progress=False)
    if raw.empty:
        return pd.DataFrame(columns=["currency", "rate_date", "usd_per_unit", "source"])
    df = raw["Close"].stack().rename("usd_per_unit").reset_index()
    df.columns = ["rate_date", "ticker", "usd_per_unit"]
    df = df.dropna(subset=["usd_per_unit"])
    df["rate_date"] = pd.to_datetime(df["rate_date"]).dt.date
    df["currency"] = df["ticker"].map(FX_TICKERS)
    df = df.drop(columns="ticker")

    usd = pd.DataFrame({"rate_date": df["rate_date"].unique(),
                        "currency": "USD", "usd_per_unit": 1.0})
    df = pd.concat([df, usd], ignore_index=True)
    df["source"] = SOURCE
    return df[["currency", "rate_date", "usd_per_unit", "source"]]


def upsert_fx(engine, df: pd.DataFrame) -> int:
    """Stage df in fx_tmp, upsert into fx_rates, drop fx_tmp. Return rows upserted."""
    if df.empty:
        return 0
    with engine.begin() as conn:
        df.to_sql("fx_tmp", conn, if_exists="replace", index=False)
        result = conn.execute(text(UPSERT_SQL))
        conn.execute(text("DROP TABLE fx_tmp"))
    return result.rowcount


def load_fx(engine, start: date, end: date) -> int:
    """Download and upsert FX rates for start..end. Return rows upserted."""
    log.info("Downloading FX rates (%s) for %s to %s", ", ".join(FX_TICKERS.values()), start, end)
    df = download_fx(start, end)
    if df.empty:
        log.warning("No FX rates returned for %s to %s", start, end)
    n = upsert_fx(engine, df)
    log.info("Upserted %d FX rates (including USD rows)", n)
    return n


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    args = parser.parse_args()

    setup_logging(args.end)
    n = load_fx(get_engine(), args.start, args.end)
    log.info("Done: %d FX rates for %s to %s", n, args.start, args.end)


if __name__ == "__main__":
    main()