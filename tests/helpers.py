"""Small helpers for building test data. Every test starts from empty tables."""
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import text

AS_OF = date(2026, 12, 4)   # a Friday, and an NYSE trading day


def stage_position(engine, source, portfolio, identifier, quantity, as_of=AS_OF):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO positions_staging (source_system, as_of_date, portfolio, identifier, quantity, file_name) "
            "VALUES (:s, :d, :p, :i, :q, 'test')"),
            {"s": source, "d": as_of, "p": portfolio, "i": identifier, "q": quantity})


def stage_position_both(engine, portfolio, identifier, quantity, as_of=AS_OF):
    """The same position in the OMS and at the custodian (agreeing)."""
    stage_position(engine, "OMS", portfolio, identifier, quantity, as_of)
    stage_position(engine, "CUSTODIAN", portfolio, identifier, quantity, as_of)


def stage_price(engine, ticker, price, as_of=AS_OF):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO prices_staging (ticker, price_date, close_price, source) "
            "VALUES (:t, :d, :p, 'test')"), {"t": ticker, "d": as_of, "p": price})


def add_fx(engine, currency, rate, as_of=AS_OF):
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO fx_rates (currency, rate_date, usd_per_unit, source) "
            "VALUES (:c, :d, :r, 'test')"), {"c": currency, "d": as_of, "r": rate})


def add_history(engine, ticker, prices, before=AS_OF):
    """Clean prices on the business days just before `before`, oldest first."""
    days = pd.bdate_range(end=before - timedelta(days=1), periods=len(prices))
    with engine.begin() as conn:
        for d, p in zip(days, prices):
            conn.execute(text(
                "INSERT INTO market_prices (security_id, price_date, close_price, source) "
                "SELECT security_id, :d, :p, 'test' FROM security_master WHERE ticker = :t"),
                {"t": ticker, "d": d.date(), "p": p})


def exceptions_for(engine, check_name, run_id=None):
    """entity_keys flagged by one check (in one run, if given), sorted."""
    sql = "SELECT entity_key FROM dq_exceptions WHERE check_name = :c"
    params = {"c": check_name}
    if run_id is not None:
        sql += " AND run_id = :r"
        params["r"] = run_id
    with engine.connect() as conn:
        return sorted(r.entity_key for r in conn.execute(text(sql), params))


def new_run(engine, as_of=AS_OF):
    with engine.begin() as conn:
        return conn.execute(
            text("INSERT INTO dq_runs (as_of_date) VALUES (:d) RETURNING run_id"), {"d": as_of}
        ).scalar_one()


def scalar(engine, sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar()