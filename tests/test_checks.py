"""Each of the 8 checks must fire on known-bad data and stay silent on known-good data."""
from src.checks.run_checks import run_all_checks
from src.config import load_settings
from tests.helpers import (AS_OF, add_fx, add_history, exceptions_for, stage_position,
                           stage_position_both, stage_price)

THRESHOLDS = load_settings()["thresholds"]


def run(engine, run_id):
    run_all_checks(engine, AS_OF, run_id)


# --- 1. missing_price -------------------------------------------------------

def test_missing_price_flagged_when_held_security_has_no_price(engine, run_id):
    stage_position_both(engine, "GROWTH", "AAPL", 100)
    run(engine, run_id)
    assert exceptions_for(engine, "missing_price") == ["AAPL"]


def test_missing_price_silent_when_price_staged(engine, run_id):
    stage_position_both(engine, "GROWTH", "AAPL", 100)
    stage_price(engine, "AAPL", 190)
    run(engine, run_id)
    assert exceptions_for(engine, "missing_price") == []


# --- 2. missing_fx_rate -----------------------------------------------------

def test_missing_fx_rate_flagged_when_currency_has_no_rate(engine, run_id):
    stage_position_both(engine, "GLOBAL", "SAP.DE", 50)
    stage_price(engine, "SAP.DE", 200)
    run(engine, run_id)
    assert exceptions_for(engine, "missing_fx_rate") == ["FX|EUR"]


def test_missing_fx_rate_silent_when_rate_present(engine, run_id):
    stage_position_both(engine, "GLOBAL", "SAP.DE", 50)
    stage_price(engine, "SAP.DE", 200)
    add_fx(engine, "EUR", 1.08)
    run(engine, run_id)
    assert exceptions_for(engine, "missing_fx_rate") == []


# --- 3. stale_price ---------------------------------------------------------

def test_stale_price_flagged_when_unchanged_for_stale_days(engine, run_id):
    n_previous = THRESHOLDS["stale_days"] - 1
    add_history(engine, "AAPL", [190.0] * n_previous)
    stage_price(engine, "AAPL", 190.0)
    run(engine, run_id)
    assert exceptions_for(engine, "stale_price") == ["AAPL"]


def test_stale_price_not_flagged_when_price_changes(engine, run_id):
    n_previous = THRESHOLDS["stale_days"] - 1
    add_history(engine, "AAPL", [190.0] * n_previous)
    stage_price(engine, "AAPL", 191.5)
    run(engine, run_id)
    assert exceptions_for(engine, "stale_price") == []


# --- 4. duplicate_position --------------------------------------------------

def test_duplicate_position_flagged(engine, run_id):
    stage_position(engine, "OMS", "GROWTH", "AAPL", 100)
    stage_position(engine, "OMS", "GROWTH", "AAPL", 100)
    run(engine, run_id)
    assert exceptions_for(engine, "duplicate_position") == ["GROWTH|AAPL"]


def test_same_position_in_both_sources_is_not_a_duplicate(engine, run_id):
    stage_position_both(engine, "GROWTH", "AAPL", 100)
    run(engine, run_id)
    assert exceptions_for(engine, "duplicate_position") == []


# --- 5. unmapped_identifier -------------------------------------------------

def test_unmapped_identifier_flagged(engine, run_id):
    stage_position(engine, "OMS", "GROWTH", "APPL", 100)   # typo
    run(engine, run_id)
    assert exceptions_for(engine, "unmapped_identifier") == ["GROWTH|APPL"]


def test_unmapped_identifier_silent_for_known_ticker(engine, run_id):
    stage_position_both(engine, "GROWTH", "AAPL", 100)
    run(engine, run_id)
    assert exceptions_for(engine, "unmapped_identifier") == []


# --- 6. invalid_values ------------------------------------------------------

def test_invalid_values_flags_negative_price_and_zero_quantity(engine, run_id):
    stage_price(engine, "AAPL", -190)
    stage_position(engine, "OMS", "GROWTH", "MSFT", 0)
    run(engine, run_id)
    assert exceptions_for(engine, "invalid_values") == ["AAPL", "GROWTH|MSFT"]


def test_invalid_values_silent_for_positive_values(engine, run_id):
    stage_price(engine, "AAPL", 190)
    stage_position_both(engine, "GROWTH", "AAPL", 100)
    run(engine, run_id)
    assert exceptions_for(engine, "invalid_values") == []


# --- 7. source_reconciliation -----------------------------------------------

def test_reconciliation_flags_mismatch_and_one_sided_positions(engine, run_id):
    stage_position(engine, "OMS", "GROWTH", "AAPL", 100)
    stage_position(engine, "CUSTODIAN", "GROWTH", "AAPL", 150)   # mismatch
    stage_position(engine, "OMS", "GROWTH", "MSFT", 50)          # only in OMS
    stage_position(engine, "CUSTODIAN", "INCOME", "AAPL", 20)    # only at custodian
    run(engine, run_id)
    assert exceptions_for(engine, "source_reconciliation") == [
        "GROWTH|AAPL", "GROWTH|MSFT", "INCOME|AAPL"]


def test_reconciliation_silent_when_sources_agree(engine, run_id):
    stage_position_both(engine, "GROWTH", "AAPL", 100)
    stage_position_both(engine, "GROWTH", "MSFT", 50)
    run(engine, run_id)
    assert exceptions_for(engine, "source_reconciliation") == []


# --- 8. large_price_move ----------------------------------------------------

NORMAL_HISTORY = [100, 101, 100, 102, 101, 100, 99, 100, 101, 100,
                  102, 101, 100, 99, 100, 101, 100, 101, 100, 100]   # about 1% daily moves


def test_large_price_move_flags_decimal_error(engine, run_id):
    add_history(engine, "AAPL", NORMAL_HISTORY)
    stage_price(engine, "AAPL", 1000)            # 10x: a misplaced decimal point
    run(engine, run_id)
    assert exceptions_for(engine, "large_price_move") == ["AAPL"]


def test_large_price_move_silent_for_normal_move(engine, run_id):
    add_history(engine, "AAPL", NORMAL_HISTORY)
    stage_price(engine, "AAPL", 101)             # a 1% move
    run(engine, run_id)
    assert exceptions_for(engine, "large_price_move") == []