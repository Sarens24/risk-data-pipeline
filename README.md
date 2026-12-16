<!--
BEFORE PUBLISHING, three things are left (everything else is filled from real results):
1. After the two weeks of 7 a.m. scheduled runs, update "It runs on its own" with the totals:
   SELECT status, COUNT(*) FROM dq_runs GROUP BY status;
2. Save a screenshot of that query's output as docs/images/dq_runs.png.
3. Re-run compare_answer_key for seeds 7, 11 and 23 and confirm the planted-error table matches.
Then delete this comment.
-->

# Risk Data Pipeline with Automated Quality Controls

An automated daily pipeline that loads market prices, FX rates and portfolio positions, proves the data is complete, consistent and current with eight data-quality controls, and tells a risk manager each morning which portfolios' risk numbers can be trusted.

**Stack:** Python, PostgreSQL, SQL (window functions, CTEs, full outer joins), pandas, SQLAlchemy, Jinja2, pytest, Windows Task Scheduler

---

## The problem

Every risk number a firm reports (exposure, VaR, a limit breach) is only as good as the positions and prices behind it. A duplicated position silently doubles exposure; a stale price hides a loss; a ticker typo drops a holding from the risk calculation without any error. Regulators made this explicit after 2008: [BCBS 239](https://www.bis.org/publ/bcbs239.pdf) requires banks to show their risk data is accurate, complete and timely.

This project builds the controls that prove it, every morning, before anyone uses the numbers.

## What it does

```mermaid
flowchart LR
  A[Market data<br/>prices, FX] --> S[Staging<br/>raw, with lineage]
  B[OMS positions<br/>internal book] --> S
  C[Custodian positions<br/>bank's records] --> S
  S --> K[8 quality checks<br/>6 dimensions]
  K -->|no errors| CL[Clean tables<br/>feed risk models]
  K -->|problems| EX[Exceptions & issues<br/>owner, status, history]
  CL --> R[Daily report<br/>red / amber / green]
  EX --> R
```

1. **Load.** Daily closing prices and FX rates for 22 instruments (US stocks, bond and commodity ETFs, and three European listings), plus positions for three portfolios from two independent sources: the firm's internal book (OMS) and a custodian bank, in different file formats. Every row records its source, file and load time.
2. **Check.** Eight automated controls run against the staged data and log every problem as an exception with its evidence.
3. **Track.** Exceptions roll up into issues (one per real problem), with first seen, last seen, times seen, owner, status and a full audit trail.
4. **Promote.** Only rows with no errors are copied into the clean tables that risk models would read. Warnings are promoted but flagged.
5. **Report.** A one-page HTML report whose first line answers the reader's real question, for example: *"Red: 7 open errors affect GROWTH, INCOME, GLOBAL. Do not use risk numbers for these portfolios until resolved."*

## The controls

| # | Check | Dimension | What it catches | Severity |
| --- | --- | --- | --- | --- |
| 1 | `missing_price` | Completeness | A held security has no price for the date | Error |
| 2 | `missing_fx_rate` | Completeness | A held currency has no FX rate | Error |
| 3 | `stale_price` | Timeliness | A price unchanged for several days (frozen feed) | Warning |
| 4 | `duplicate_position` | Uniqueness | The same position loaded twice | Error |
| 5 | `unmapped_identifier` | Validity | A ticker not in the securities master (e.g. a typo) | Error |
| 6 | `invalid_values` | Validity | A missing or non-positive price or quantity | Error |
| 7 | `source_reconciliation` | Consistency | OMS and custodian disagree, or a position exists in only one | Error |
| 8 | `large_price_move` | Accuracy | A return beyond 4 standard deviations of that security's 60-day volatility | Warning |

**Errors** block a record from the clean tables. **Warnings** let it through but put it in front of a human. Thresholds live in `config/settings.yaml`, not in code, so they can change without a release.

## Evidence it works

### Every planted error was caught

A position generator and a price-injection script plant known errors (a duplicate, a ticker typo, a quantity mismatch, a missing position, a 10× price, a negative price, a missing price and a frozen price) and write an answer key. A scoring script compares the answer key with what the checks found.

| Scenario | Planted | Caught | Missed | Explained cascades | Unexplained |
| --- | --- | --- | --- | --- | --- |
| Seed 7 | 7 | 7 | 0 | 3 | 0 |
| Seed 11 (with a stale price) | 8 | 8 | 0 | 3 | 0 |
| Seed 23 | 7 | 7 | 0 | 3 | 0 |

A *cascade* is an extra exception caused by a planted error. One ticker typo (SPY → PSY) correctly produces three exceptions: PSY is unmapped, PSY exists only in the OMS, and SPY exists only at the custodian. The scoring script recognizes these as consequences of one root cause.

### 26 automated tests

Each control is tested on bad data (it must fire) and good data (it must stay silent), plus promotion, idempotency, the issue lifecycle and the pipeline's failure path. Tests run against a separate database, and a safety check refuses to run them against anything else. The suite was validated by deliberately breaking code and confirming the right test failed.

```
tests/test_checks.py      16 tests   each control fires on bad data, stays silent on good data
tests/test_promotion.py    2 tests   errors block, warnings don't; re-running changes nothing
tests/test_issues.py       3 tests   one issue per problem; status changes need a note and are audited
tests/test_pipeline.py     5 tests   a failed step gives a failed run and a red report; holidays skipped
```

### It runs on its own

Scheduled through Windows Task Scheduler for every weekday at 7:00 a.m., processing the previous NYSE trading day. Runs through the scheduler's batch file so far:

| Business date | Run | Result | Report |
| --- | --- | --- | --- |
| 2026-12-14 | 28 | Success | Green: all checks passed |
| 2026-12-15 | 29 | **Failed** at "load positions": no position files had arrived | Red, naming the failed step and the missing file |
| 2026-12-15 | 30 | Success (re-run once the files existed) | Green: all checks passed |

The failed run is the design working: a missing input produced a failed run record, a red report that named the cause, and a non-zero exit code, never a normal-looking report built on missing data. A re-run for the same date replaced it cleanly.

![Scheduled runs](docs/images/dq_runs.png)

## A sample daily report

![A red day](docs/images/report_red.png)

Day 4 of a five-day test scenario (business date 2026-12-11), with planted position errors on top of a price feed frozen since 2026-12-08. In one line, the headline tells a risk manager to hold the risk numbers for all three portfolios. Below it:

- **Coverage:** only 18 of 22 positions could be promoted to the clean tables, and 18 of 22 agree with the custodian.
- **Evidence for every new issue:** for example, JNJ in INCOME shows 359 shares in the OMS against 784 at the custodian, and the ticker typo PSY appears three ways (unmapped, only in the OMS, and the real SPY only at the custodian).
- **Aging:** the frozen GLD price has been open for 3 days with no owner, which is exactly what this section exists to surface.

## Design decisions

- **Staging tables accept everything; clean tables accept nothing bad.** A strict table would reject a whole file because of one bad row. Staging keeps the good 99% and lets the checks record the bad 1%.
- **Volatility-scaled thresholds for price moves.** A 5% move is extraordinary for a bond ETF and routine for a tech stock, so each security is judged against its own normal behaviour.
- **Exceptions vs. issues.** A stale price over six days is six exceptions but one issue, six days old. Issues carry an owner, a status and a history; nothing is auto-resolved.
- **Every load is idempotent.** Vendors resend files and runs get restarted, so loading a date twice must never duplicate data. Delete-then-insert for staging, upserts for FX, and an issue sync that never double-counts a re-run.
- **The pipeline always reports, even when it fails.** The run is recorded before anything loads; if a step fails, the run is marked failed with the step and the error, the report still goes out red and names the failure, and the scheduler gets a non-zero exit code. The worst outcome, a normal-looking report built on missing data, can't happen.
- **Raw closing prices, not adjusted.** Adjusted history is restated after dividends and splits, which would make past reports impossible to reproduce.
- **Least privilege.** The pipeline connects as its own database role, never as the superuser.

## Real issues found

These came up while building and running the pipeline, not from planted errors:

- **A UK bank holiday (2026-08-31).** London was closed while New York was open, so the vendor returned an empty price for AstraZeneca. The database's `NOT NULL` constraint refused it; the loader now drops empty prices so the `missing_price` control reports them properly.
- **Prices quoted in pence.** London listings are quoted in pence, not pounds; converting them as pounds would overstate exposure 100×. The securities master carries a `price_scale` (0.01 for AZN.L).
- **A Saturday business date.** Running checks for a weekend date would flag every security as missing a price. The pipeline now uses the NYSE trading calendar to skip non-trading days.
- **A frozen feed that resumed.** After a price was held unchanged for four days, its catch-up jump was flagged as a large move: a cascade from the stale feed, not a new problem.
- **Position files that never arrived (2026-12-15).** The first run for that date found no OMS or custodian file. The pipeline recorded a failed run, published a red report naming the missing file, and exited with an error code; once the files existed, a re-run for the same date replaced the failure cleanly.

## Limitations and next steps

- **Simulated positions.** Positions come from a generator standing in for the OMS and custodian files; prices and FX are real (Yahoo Finance). `--simulate-positions` exists only because this project has no real file deliveries.
- **One trading calendar.** NYSE only, so European exchange holidays show up as missing prices. Next step: an exchange column and per-exchange calendars.
- **Tickers, not ISINs.** Real firms identify securities by ISIN, CUSIP or FIGI, which avoid ticker reuse and renames.
- **Equities and ETFs only.** Bonds and derivatives need more validation (maturity, coupon, notional) and different staleness rules, because many don't trade daily.
- **Extreme moves are warnings.** A 10× price error is flagged but still promoted. Next step: escalate moves beyond about 10 standard deviations to errors.
- **"Accepted" isn't sticky.** An accepted issue reopens if flagged again. Next step: suppression rules with an owner and an expiry date.

## How to run it

### Prerequisites

Python 3.11+, PostgreSQL 16+ and Git.

### Setup

```powershell
git clone https://github.com/Sarens24/risk-data-pipeline.git
cd risk-data-pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1            # macOS: source .venv/bin/activate
pip install -r requirements.txt
```

Create the database login and databases (as the PostgreSQL superuser):

```sql
CREATE ROLE risk_app WITH LOGIN PASSWORD 'choose-a-password';
CREATE DATABASE riskdata OWNER risk_app;
CREATE DATABASE riskdata_test OWNER risk_app;
```

Create a `.env` file in the project root (it's git-ignored):

```
DATABASE_URL=postgresql+psycopg://risk_app:choose-a-password@localhost:5432/riskdata
TEST_DATABASE_URL=postgresql+psycopg://risk_app:choose-a-password@localhost:5432/riskdata_test
```

Build the schema and load the securities master:

```powershell
psql -U risk_app -d riskdata -h localhost -f sql/schema.sql
psql -U risk_app -d riskdata -h localhost -c "\copy security_master (ticker, name, asset_class, currency, price_scale, sector, country) FROM 'reference/security_master.csv' WITH (FORMAT csv, HEADER true)"
```

Seed about 100 days of price history (the volatility check needs it):

```powershell
python -m src.ingest.prices --start 2026-08-25 --end 2026-12-04
python -m src.ingest.fx     --start 2026-08-25 --end 2026-12-04
psql -U risk_app -d riskdata -h localhost -f sql/seed_price_history.sql
```

### Run

```powershell
python run_pipeline.py --simulate-positions                    # previous trading day
python run_pipeline.py --date 2026-12-11 --simulate-positions  # a specific date
```

The report is written to `reports/dq_report_<date>.html` and the log to `logs/pipeline_<date>.log`.

### Test

```powershell
python -m pytest -v
```

### Try the controls

Plant errors for a date, run the checks, and score them against the answer key:

```powershell
python -m src.ingest.generate_positions --date 2026-12-07 --inject-errors --seed 7
python -m src.ingest.positions --date 2026-12-07
python -m scripts.inject_price_errors --date 2026-12-07 --seed 7
python -m src.checks.run_checks --date 2026-12-07
python -m src.checks.promote --date 2026-12-07
python -m scripts.compare_answer_key --date 2026-12-07
```

## Project structure

```
risk-data-pipeline/
├── run_pipeline.py            # orchestrator: one command runs everything
├── config/settings.yaml       # thresholds, portfolios, custodian account mapping
├── reference/                 # securities master
├── sql/
│   ├── schema.sql             # all tables, keys and constraints
│   └── report/                # the eight report queries
├── src/
│   ├── ingest/                # prices, FX, positions loaders; position generator
│   ├── checks/                # the eight controls, runner, promotion
│   ├── report/                # issue sync, status changes, daily report
│   ├── runs.py                # run records
│   ├── trading_calendar.py    # NYSE trading days
│   └── logging_setup.py
├── templates/daily_report.html
├── scripts/                   # price-error injection, answer-key scoring
└── tests/                     # 26 tests against a separate database
```