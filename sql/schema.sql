-- Risk data pipeline: database schema (Phase 2)
-- Run from the project root:
--   psql -U risk_app -d riskdata -h localhost -f sql/schema.sql
--
-- Development only: this drops and rebuilds every table, deleting all data.
-- Never run a file like this against a production database.

DROP TABLE IF EXISTS dq_issue_history, dq_issues, dq_exceptions, dq_runs, positions,
    positions_staging, fx_rates, market_prices, prices_staging, security_master CASCADE;


-- ---------------------------------------------------------------------------
-- Reference: every instrument the firm can hold
-- ---------------------------------------------------------------------------
CREATE TABLE security_master (
    security_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ticker       TEXT          NOT NULL UNIQUE,
    name         TEXT          NOT NULL,
    asset_class  TEXT          NOT NULL CHECK (asset_class IN ('Equity', 'ETF')),
    currency     CHAR(3)       NOT NULL,
    price_scale  NUMERIC(10,4) NOT NULL DEFAULT 1,   -- 0.01 for prices quoted in pence
    sector       TEXT,
    country      TEXT,
    is_active    BOOLEAN       NOT NULL DEFAULT TRUE
);


-- ---------------------------------------------------------------------------
-- Staging: vendor prices exactly as received (no constraints on purpose)
-- ---------------------------------------------------------------------------
CREATE TABLE prices_staging (
    ticker       TEXT,
    price_date   DATE,
    close_price  NUMERIC(18,6),
    source       TEXT,
    loaded_at    TIMESTAMPTZ DEFAULT now()
);


-- ---------------------------------------------------------------------------
-- Clean: validated daily closing prices, one row per security per day
-- ---------------------------------------------------------------------------
CREATE TABLE market_prices (
    security_id  INTEGER       NOT NULL REFERENCES security_master (security_id),
    price_date   DATE          NOT NULL,
    close_price  NUMERIC(18,6) NOT NULL CHECK (close_price > 0),
    source       TEXT          NOT NULL,
    loaded_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (security_id, price_date)
);


-- ---------------------------------------------------------------------------
-- Clean: daily FX rates, expressed as US dollars per one unit of currency
-- ---------------------------------------------------------------------------
CREATE TABLE fx_rates (
    currency      CHAR(3)       NOT NULL,
    rate_date     DATE          NOT NULL,
    usd_per_unit  NUMERIC(18,8) NOT NULL CHECK (usd_per_unit > 0),
    source        TEXT          NOT NULL,
    loaded_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (currency, rate_date)
);


-- ---------------------------------------------------------------------------
-- Staging: positions from both sources (OMS and custodian), as received.
-- No primary key, so duplicates can land here and be detected by checks.
-- ---------------------------------------------------------------------------
CREATE TABLE positions_staging (
    source_system  TEXT,
    as_of_date     DATE,
    portfolio      TEXT,
    identifier     TEXT,
    quantity       NUMERIC(20,6),
    file_name      TEXT,
    loaded_at      TIMESTAMPTZ DEFAULT now()
);


-- ---------------------------------------------------------------------------
-- Audit: one row per pipeline run
-- ---------------------------------------------------------------------------
CREATE TABLE dq_runs (
    run_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    as_of_date    DATE        NOT NULL,
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    status        TEXT        NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running', 'success', 'failed')),
    rows_checked  INTEGER,
    failed_step   TEXT,           -- Phase 6: which step failed
    error_message TEXT            -- Phase 6: and why
);


-- ---------------------------------------------------------------------------
-- Clean: validated, reconciled positions (promoted from OMS staging)
-- ---------------------------------------------------------------------------
CREATE TABLE positions (
    as_of_date   DATE          NOT NULL,
    portfolio    TEXT          NOT NULL,
    security_id  INTEGER       NOT NULL REFERENCES security_master (security_id),
    quantity     NUMERIC(20,6) NOT NULL,
    run_id       INTEGER       NOT NULL REFERENCES dq_runs (run_id),
    PRIMARY KEY (as_of_date, portfolio, security_id)
);


-- ---------------------------------------------------------------------------
-- Audit: one row per problem found by a check
-- ---------------------------------------------------------------------------
CREATE TABLE dq_exceptions (
    exception_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        INTEGER     NOT NULL REFERENCES dq_runs (run_id),
    as_of_date    DATE        NOT NULL,
    check_name    TEXT        NOT NULL,
    dimension     TEXT        NOT NULL CHECK (dimension IN
                  ('completeness', 'timeliness', 'uniqueness', 'validity', 'consistency', 'accuracy')),
    severity      TEXT        NOT NULL CHECK (severity IN ('error', 'warning')),
    entity_key    TEXT        NOT NULL,
    detail        JSONB,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);


CREATE TABLE dq_issues (
    issue_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issue_key        TEXT        NOT NULL,        -- check_name || '|' || entity_key
    check_name       TEXT        NOT NULL,
    dimension        TEXT        NOT NULL,
    severity         TEXT        NOT NULL,
    entity_key       TEXT        NOT NULL,
    status           TEXT        NOT NULL DEFAULT 'open'
                     CHECK (status IN ('open', 'investigating', 'resolved', 'accepted')),
    first_seen       DATE        NOT NULL,
    last_seen        DATE        NOT NULL,
    times_seen       INTEGER     NOT NULL DEFAULT 1,
    owner            TEXT,
    resolution_note  TEXT,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- At most one ACTIVE issue per key; closed issues can repeat.
CREATE UNIQUE INDEX dq_issues_active_key
    ON dq_issues (issue_key)
    WHERE status IN ('open', 'investigating');

CREATE TABLE dq_issue_history (
    history_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    issue_id     BIGINT      NOT NULL REFERENCES dq_issues (issue_id),
    changed_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    old_status   TEXT,
    new_status   TEXT        NOT NULL,
    changed_by   TEXT        NOT NULL,
    note         TEXT
);