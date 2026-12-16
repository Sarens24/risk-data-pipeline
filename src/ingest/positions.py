"""Load OMS and custodian position files into positions_staging.

Library use:   load_positions(engine, as_of) -> (oms rows, custodian rows)
Command line:  python -m src.ingest.positions --date 2026-12-07
"""
import argparse
import logging
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from src.config import ROOT, load_settings
from src.db import get_engine
from src.logging_setup import setup_logging

log = logging.getLogger(__spec__.name)  # module name, even when run with python -m

STAGING_COLUMNS = ["source_system", "as_of_date", "portfolio",
                   "identifier", "quantity", "file_name"]


def read_oms(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"portfolio": str, "identifier": str})
    df["as_of_date"] = pd.to_datetime(df["as_of_date"]).dt.date
    df["source_system"] = "OMS"
    df["file_name"] = path.name
    return df[STAGING_COLUMNS]


def read_custodian(path: Path, settings: dict) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"AccountId": str, "SecurityTicker": str})
    df = df.rename(columns={
        "ValuationDate": "as_of_date",
        "AccountId": "portfolio",
        "SecurityTicker": "identifier",
        "SharesHeld": "quantity",
    })
    mapping = settings["custodian_accounts"]
    unknown = sorted(set(df["portfolio"]) - set(mapping))
    if unknown:
        log.warning("%s: unknown custodian account(s) %s kept as-is", path.name, ", ".join(unknown))
    df["portfolio"] = df["portfolio"].map(mapping).fillna(df["portfolio"])
    df["as_of_date"] = pd.to_datetime(df["as_of_date"]).dt.date
    df["source_system"] = "CUSTODIAN"
    df["file_name"] = path.name
    return df[STAGING_COLUMNS]


def check_business_date(df: pd.DataFrame, as_of: date, path: Path) -> None:
    dates = set(df["as_of_date"])
    if dates != {as_of}:
        log.error("%s contains dates %s, expected only %s", path.name, sorted(dates), as_of)
        raise ValueError(f"{path.name}: expected only {as_of}, found {sorted(dates)}")


def load_to_staging(engine, df: pd.DataFrame, source_system: str, as_of: date) -> int:
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM positions_staging "
                 "WHERE source_system = :src AND as_of_date = :d"),
            {"src": source_system, "d": as_of},
        )
        df.to_sql("positions_staging", conn, if_exists="append", index=False)
    return len(df)


def load_positions(engine, as_of: date, settings: dict | None = None) -> tuple[int, int]:
    """Read, check and stage both position files for a date. Return (oms rows, custodian rows)."""
    settings = settings or load_settings()
    folder = ROOT / settings["paths"]["positions_dir"]
    oms_path = folder / f"oms_positions_{as_of}.csv"
    custodian_path = folder / f"custodian_positions_{as_of}.csv"

    for p in (oms_path, custodian_path):          # check both before loading either
        if not p.exists():
            log.error("Position file not found: %s", p)
            raise FileNotFoundError(f"Position file not found: {p}")

    oms = read_oms(oms_path)
    custodian = read_custodian(custodian_path, settings)
    check_business_date(oms, as_of, oms_path)
    check_business_date(custodian, as_of, custodian_path)

    n_oms = load_to_staging(engine, oms, "OMS", as_of)
    n_cust = load_to_staging(engine, custodian, "CUSTODIAN", as_of)
    log.info("Staged positions for %s: OMS %d rows, CUSTODIAN %d rows", as_of, n_oms, n_cust)
    return n_oms, n_cust


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()

    setup_logging(args.date)
    load_positions(get_engine(), args.date)


if __name__ == "__main__":
    main()