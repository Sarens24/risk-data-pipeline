"""Shared pytest fixtures: a test database rebuilt from schema.sql, emptied before every test."""
import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

from src.config import ROOT
from tests.helpers import new_run

load_dotenv()


@pytest.fixture(scope="session")
def engine():
    url = os.environ.get("TEST_DATABASE_URL", "")
    # Safety control: make it impossible to wipe the real database by accident.
    assert "riskdata_test" in url, "Refusing to run tests against a non-test database"
    eng = create_engine(url, future=True)
    with eng.begin() as conn:
        conn.exec_driver_sql((ROOT / "sql" / "schema.sql").read_text())
        conn.execute(text(
            "INSERT INTO security_master (ticker, name, asset_class, currency, price_scale) VALUES "
            "('AAPL', 'Apple', 'Equity', 'USD', 1), "
            "('MSFT', 'Microsoft', 'Equity', 'USD', 1), "
            "('SAP.DE', 'SAP', 'Equity', 'EUR', 1), "
            "('AZN.L', 'AstraZeneca', 'Equity', 'GBP', 0.01)"
        ))
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def clean_tables(engine):
    """Empty every data table before each test so tests can't affect each other."""
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE prices_staging, market_prices, fx_rates, positions_staging, positions, "
            "dq_issue_history, dq_issues, dq_exceptions, dq_runs RESTART IDENTITY CASCADE"
        ))


@pytest.fixture
def run_id(engine):
    return new_run(engine)