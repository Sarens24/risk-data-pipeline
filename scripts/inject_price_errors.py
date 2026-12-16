"""Plant price errors in prices_staging for one date and add them to the answer key.

Run AFTER loading prices and positions for the date. To re-run, reload the
date's prices first (the errors are written into the staged data).
"""
import argparse
import json
import random
from datetime import date

from sqlalchemy import text

from src.config import ROOT, load_settings
from src.db import get_engine

PRICE_BREAKS = {"price_decimal_error", "negative_price", "missing_price", "stale_price"}


def candidate_tickers(conn, as_of: date, avoid: set[str]) -> list[str]:
    """Tickers held in the OMS file (correctly spelled) with a staged price, minus `avoid`."""
    rows = conn.execute(text("""
        SELECT DISTINCT p.identifier
        FROM positions_staging p
        JOIN security_master s ON s.ticker = p.identifier
        JOIN prices_staging ps ON ps.ticker = p.identifier AND ps.price_date = p.as_of_date
        WHERE p.as_of_date = :d AND p.source_system = 'OMS'
        ORDER BY p.identifier
    """), {"d": as_of}).scalars().all()
    return [t for t in rows if t not in avoid]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--include-stale", action="store_true",
                        help="also plant a stale price (only caught when stale_days is 2)")
    args = parser.parse_args()

    settings = load_settings()
    key_path = ROOT / settings["paths"]["answer_keys_dir"] / f"{args.date}.json"
    answer_key = json.loads(key_path.read_text()) if key_path.exists() else []
    # Drop price entries from an earlier run of this script, keep position entries
    answer_key = [e for e in answer_key if e["break"] not in PRICE_BREAKS]

    # Don't plant price errors on tickers already involved in position breaks
    avoid = {e.get("identifier") for e in answer_key} | {e.get("original") for e in answer_key}

    rng = random.Random(args.seed)
    engine = get_engine()
    with engine.begin() as conn:
        tickers = candidate_tickers(conn, args.date, avoid)
        n = 4 if args.include_stale else 3
        picked = rng.sample(tickers, n)
        decimal_t, negative_t, missing_t = picked[:3]

        conn.execute(text("UPDATE prices_staging SET close_price = close_price * 10 "
                          "WHERE ticker = :t AND price_date = :d"),
                     {"t": decimal_t, "d": args.date})
        answer_key.append({"break": "price_decimal_error", "identifier": decimal_t})

        conn.execute(text("UPDATE prices_staging SET close_price = -close_price "
                          "WHERE ticker = :t AND price_date = :d"),
                     {"t": negative_t, "d": args.date})
        answer_key.append({"break": "negative_price", "identifier": negative_t})

        conn.execute(text("DELETE FROM prices_staging WHERE ticker = :t AND price_date = :d"),
                     {"t": missing_t, "d": args.date})
        answer_key.append({"break": "missing_price", "identifier": missing_t})

        if args.include_stale:
            stale_t = picked[3]
            conn.execute(text("""
                UPDATE prices_staging ps
                SET close_price = (
                    SELECT mp.close_price
                    FROM market_prices mp
                    JOIN security_master s ON s.security_id = mp.security_id
                    WHERE s.ticker = ps.ticker AND mp.price_date < ps.price_date
                    ORDER BY mp.price_date DESC
                    LIMIT 1)
                WHERE ps.ticker = :t AND ps.price_date = :d
            """), {"t": stale_t, "d": args.date})
            answer_key.append({"break": "stale_price", "identifier": stale_t})

    key_path.write_text(json.dumps(answer_key, indent=2, default=str))
    for e in answer_key:
        if e["break"] in PRICE_BREAKS:
            print(f"Planted {e['break']:<20} on {e['identifier']}")


if __name__ == "__main__":
    main()