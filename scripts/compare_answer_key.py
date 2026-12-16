"""Score the latest check run for a date against that date's answer key."""
import argparse
import json
from datetime import date

from sqlalchemy import text

from src.config import ROOT, load_settings
from src.db import get_engine

# break type -> the check that should catch it
EXPECTED_CHECK = {
    "duplicate": "duplicate_position",
    "unmapped": "unmapped_identifier",
    "quantity_mismatch": "source_reconciliation",
    "missing_in_custodian": "source_reconciliation",
    "price_decimal_error": "large_price_move",
    "negative_price": "invalid_values",
    "missing_price": "missing_price",
    "stale_price": "stale_price",
}
PRICE_BREAKS = {"price_decimal_error", "negative_price", "missing_price", "stale_price"}


def expected_key(entry: dict) -> str:
    if entry["break"] in PRICE_BREAKS:
        return entry["identifier"]
    return f"{entry['portfolio']}|{entry['identifier']}"


def known_cascades(entry: dict) -> set[tuple[str, str]]:
    b = entry["break"]
    if b == "duplicate":      # doubled OMS quantity no longer matches the custodian
        return {("source_reconciliation", f"{entry['portfolio']}|{entry['identifier']}")}
    if b == "unmapped":       # typo exists only in OMS; real ticker exists only at custodian
        return {("source_reconciliation", f"{entry['portfolio']}|{entry['identifier']}"),
                ("source_reconciliation", f"{entry['portfolio']}|{entry['original']}")}
    return set()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    args = parser.parse_args()

    settings = load_settings()
    key_path = ROOT / settings["paths"]["answer_keys_dir"] / f"{args.date}.json"
    answer_key = json.loads(key_path.read_text())

    engine = get_engine()
    with engine.connect() as conn:
        run_id = conn.execute(text("SELECT MAX(run_id) FROM dq_runs WHERE as_of_date = :d"),
                              {"d": args.date}).scalar_one()
        found = {(r.check_name, r.entity_key) for r in conn.execute(
            text("SELECT check_name, entity_key FROM dq_exceptions WHERE run_id = :r"),
            {"r": run_id})}

    caught, missed, cascades = [], [], set()
    for entry in answer_key:
        target = (EXPECTED_CHECK[entry["break"]], expected_key(entry))
        (caught if target in found else missed).append((entry["break"], *target))
        cascades |= known_cascades(entry) & found

    explained = {(c, k) for _, c, k in caught} | cascades
    unexpected = sorted(found - explained)

    print(f"Run {run_id} for {args.date}: {len(found)} exceptions, "
          f"{len(answer_key)} planted breaks\n")
    print(f"CAUGHT ({len(caught)})")
    for b, c, k in caught:
        print(f"  {b:<22} by {c:<22} {k}")
    print(f"\nMISSED ({len(missed)})")
    for b, c, k in missed:
        print(f"  {b:<22} expected {c:<16} {k}")
    print(f"\nEXPECTED CASCADES ({len(cascades)})")
    for c, k in sorted(cascades):
        print(f"  {c:<22} {k}")
    print(f"\nUNEXPECTED ({len(unexpected)})  <- explain each one in your log")
    for c, k in unexpected:
        print(f"  {c:<22} {k}")


if __name__ == "__main__":
    main()