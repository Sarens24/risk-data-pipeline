"""Generate OMS and custodian position files for one business date.

Usage (from the project root):
    python -m src.ingest.generate_positions --date 2026-12-04
    python -m src.ingest.generate_positions --date 2026-12-05 --inject-errors --seed 7

Writes:
    data/positions/oms_positions_<date>.csv          (internal format)
    data/positions/custodian_positions_<date>.csv    (custodian's format)
    data/answer_keys/<date>.json                     (planted breaks; [] if none)
"""
import argparse
import json
import random
from datetime import date

import pandas as pd

from src.config import ROOT, load_settings


def base_quantities(settings: dict) -> dict[tuple[str, str], int]:
    """Return {(portfolio, ticker): base quantity}. Identical on every run."""
    gen = settings["generator"]
    rng = random.Random(gen["base_seed"])
    base = {}
    for portfolio, tickers in settings["portfolios"].items():
        for ticker in tickers:
            base[(portfolio, ticker)] = rng.randint(gen["min_quantity"], gen["max_quantity"])
    return base


def positions_for_date(base: dict, as_of: date, settings: dict) -> pd.DataFrame:
    """Return OMS-format positions: as_of_date, portfolio, identifier, quantity."""
    max_change = settings["generator"]["max_daily_change_pct"]
    rng = random.Random(as_of.toordinal())  # same date -> same daily changes
    rows = []
    for (portfolio, ticker), qty in base.items():
        new_qty = round(qty * (1 + rng.uniform(-max_change, max_change)))
        rows.append({
            "as_of_date": as_of,
            "portfolio": portfolio,
            "identifier": ticker,
            "quantity": new_qty,
        })
    return pd.DataFrame(rows)


def to_custodian_format(oms: pd.DataFrame, settings: dict) -> pd.DataFrame:
    """Convert OMS-format rows to the custodian's column names and account IDs."""
    # settings maps CUST-1001 -> GROWTH; reverse it to GROWTH -> CUST-1001
    portfolio_to_account = {
        portfolio: account for account, portfolio in settings["custodian_accounts"].items()
    }
    df = oms.copy()
    df["portfolio"] = df["portfolio"].map(portfolio_to_account)
    return df.rename(columns={
        "as_of_date": "ValuationDate",
        "portfolio": "AccountId",
        "identifier": "SecurityTicker",
        "quantity": "SharesHeld",
    })


def make_typo(ticker: str, rng: random.Random, real_tickers: set[str]) -> str:
    """Swap two adjacent letters, avoiding results that are real tickers."""
    spots = [
        i for i in range(len(ticker) - 1)
        if ticker[i].isalpha() and ticker[i + 1].isalpha() and ticker[i] != ticker[i + 1]
    ]
    for i in rng.sample(spots, len(spots)):
        typo = ticker[:i] + ticker[i + 1] + ticker[i] + ticker[i + 2:]
        if typo not in real_tickers:
            return typo
    return ticker + "X"  # fallback if no swap works


def inject_errors(oms: pd.DataFrame, custodian: pd.DataFrame, rng: random.Random):
    """Plant one of each break on four different positions.

    Both frames must arrive lined up (row i is the same position in each),
    which is true because main() builds the custodian frame before this runs.
    Returns (oms, custodian, answer_key).
    """
    oms = oms.copy()
    custodian = custodian.copy()
    answer_key = []

    # Four different row numbers, one per break
    dup_row, typo_row, mismatch_row, missing_row = rng.sample(range(len(oms)), 4)

    # 1. Typo in the OMS file (becomes an unmapped identifier)
    original = oms.loc[typo_row, "identifier"]
    typo = make_typo(original, rng, set(oms["identifier"]))
    oms.loc[typo_row, "identifier"] = typo
    answer_key.append({
        "break": "unmapped",
        "source": "OMS",
        "portfolio": oms.loc[typo_row, "portfolio"],
        "identifier": typo,
        "original": original,
    })

    # 2. Quantity mismatch in the custodian file
    correct_qty = int(custodian.loc[mismatch_row, "SharesHeld"])
    wrong_qty = correct_qty + rng.randint(5, 500)
    custodian.loc[mismatch_row, "SharesHeld"] = wrong_qty
    answer_key.append({
        "break": "quantity_mismatch",
        "portfolio": oms.loc[mismatch_row, "portfolio"],
        "identifier": oms.loc[mismatch_row, "identifier"],
        "oms": correct_qty,
        "custodian": wrong_qty,
    })

    # 3. Missing position: record it first, then delete the custodian row
    answer_key.append({
        "break": "missing_in_custodian",
        "portfolio": oms.loc[missing_row, "portfolio"],
        "identifier": oms.loc[missing_row, "identifier"],
    })
    custodian = custodian.drop(index=missing_row)

    # 4. Duplicate: record it first, then append a copy of the OMS row
    answer_key.append({
        "break": "duplicate",
        "source": "OMS",
        "portfolio": oms.loc[dup_row, "portfolio"],
        "identifier": oms.loc[dup_row, "identifier"],
    })
    oms = pd.concat([oms, oms.loc[[dup_row]]], ignore_index=True)

    return oms, custodian, answer_key


def generate_position_files(as_of: date, inject: bool = False, seed: int = 7,
                            settings: dict | None = None) -> tuple[int, int, int]:
    """Write the OMS file, custodian file and answer key for one date.

    Returns (OMS rows, custodian rows, planted breaks). Used by the command line
    below and by run_pipeline.py --simulate-positions.
    """
    settings = settings or load_settings()
    oms = positions_for_date(base_quantities(settings), as_of, settings)
    custodian = to_custodian_format(oms, settings)  # build BEFORE planting errors
    answer_key = []
    if inject:
        oms, custodian, answer_key = inject_errors(oms, custodian, random.Random(seed))

    positions_dir = ROOT / settings["paths"]["positions_dir"]
    answer_keys_dir = ROOT / settings["paths"]["answer_keys_dir"]
    positions_dir.mkdir(parents=True, exist_ok=True)
    answer_keys_dir.mkdir(parents=True, exist_ok=True)

    oms.to_csv(positions_dir / f"oms_positions_{as_of}.csv", index=False)
    custodian.to_csv(positions_dir / f"custodian_positions_{as_of}.csv", index=False)
    with open(answer_keys_dir / f"{as_of}.json", "w") as f:
        json.dump(answer_key, f, indent=2, default=str)
    return len(oms), len(custodian), len(answer_key)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", type=date.fromisoformat, required=True,
                        help="business date, YYYY-MM-DD")
    parser.add_argument("--inject-errors", action="store_true",
                        help="plant one of each break and write an answer key")
    parser.add_argument("--seed", type=int, default=7,
                        help="controls which positions get the planted errors")
    args = parser.parse_args()

    n_oms, n_cust, n_breaks = generate_position_files(args.date, args.inject_errors, args.seed)
    print(f"OMS:        {n_oms} rows")
    print(f"Custodian:  {n_cust} rows")
    print(f"Answer key: {n_breaks} planted breaks")


if __name__ == "__main__":
    main()