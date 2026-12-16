# Learning Log: Risk Data Pipeline with Automated Quality Controls

This log records what I learned building a risk data pipeline: the key ideas from each phase, the real problems I hit and how I solved them, and questions to test myself. Answers are hidden under each question; try answering out loud before opening them.

**How to use this file**

- Before an interview, go through every question and answer out loud in under 90 seconds.
- Anything under "My notes" is mine to fill in as I go.
- The "Real problems I hit" sections are interview stories. Each one shows a data-quality lesson from experience, not from a textbook.

---

## The project in one paragraph

Every risk number a firm reports (exposure, VaR, a limit breach) is only as good as the positions and prices behind it. This pipeline loads market prices, FX rates and positions from two independent sources into PostgreSQL, runs eight automated data-quality checks across six dimensions, logs every problem as a tracked issue with an audit trail, promotes only trusted data into clean tables, and publishes a daily red/amber/green report that tells a risk manager which portfolios can be trusted that morning. It runs on a schedule, skips market holidays, fails loudly, and is covered by 26 automated tests.

```
Market data ─┐
OMS positions ├─> Staging ─> 8 checks ─┬─> Clean tables ──> Daily report
Custodian    ─┘   (raw,               └─> Exceptions ───┘  (red/amber/green)
                   lineage)               & issues
```

---

## Phase 0: Why risk data quality matters

### Key ideas

- **A risk number inherits every flaw in its data.** A duplicated position silently doubles exposure; a stale price hides a loss.
- **BCBS 239** (Basel Committee, 2013) asks banks to show risk data is **accurate, complete, timely and adaptable**. It exists because in 2008 many banks couldn't quickly total their exposure to a failing counterparty.
- **Six data-quality dimensions**, and every check maps to one:

| Dimension | Question | Example in this project |
| --- | --- | --- |
| Completeness | Is anything missing? | A held security has no price |
| Timeliness | Is it current? | A price unchanged for days (stale feed) |
| Uniqueness | Is anything duplicated? | The same position loaded twice |
| Validity | Does it follow the rules? | Negative price, unknown ticker |
| Consistency | Do sources agree? | OMS says 1,000 shares, custodian says 1,100 |
| Accuracy | Is it actually true? | A price 10x yesterday's (decimal error) |

- **Silent errors are the worst errors.** A missing price crashes loudly; a duplicate produces a plausible wrong number.

### Questions

<details><summary>1. Why is a duplicated position more dangerous than a missing one?</summary>

A missing position usually breaks something visibly (no price, no risk number). A duplicate silently doubles exposure and the resulting number still looks plausible, so nobody notices.

</details>

<details><summary>2. Why reconcile against the custodian at all, if the OMS is the book of record?</summary>

Internal systems can be wrong in ways that are internally consistent. The custodian physically holds the assets and keeps an independent record, so it's the only way to catch errors the OMS can't see in itself.

</details>

<details><summary>3. What does BCBS 239 have to do with this project?</summary>

Its principles on accuracy, completeness and timeliness of risk data are exactly what the checks enforce, and its emphasis on controls and auditability is what the exception log, issue history and run records provide.

</details>

### My notes

-

---

## Phase 1: Setup

### Key ideas

- **Least privilege:** the pipeline connects as `risk_app`, a role that owns only the `riskdata` database, never as the `postgres` superuser. A login with less power can do less damage.
- **Virtual environment + `requirements.txt`:** a private, reproducible set of packages. Anyone can rebuild the environment with `pip install -r requirements.txt`.
- **Secrets stay out of code and Git:** the database password lives in `.env`, which is listed in `.gitignore`.
- **Config vs. code:** thresholds live in `config/settings.yaml`, so risk managers can change them without a code release, and auditors find them in one place.

### Real problems I hit

- **A long `pip install` line broke when pasted into PowerShell**, so the second half (`pyyaml pytest`) ran as its own command. Lesson: paste long commands in short lines.
- **Tables were created as the superuser**, so `risk_app` got `permission denied`. Fix: drop them and re-run the schema as `risk_app`. Lesson: check the Owner column in `\dt`.
- **`ModuleNotFoundError: No module named 'src'`** when running a file by its path. Fix: run from the project root with `python -m src.report.daily_report`.

### Questions

<details><summary>4. Why doesn't the pipeline connect as the postgres superuser?</summary>

Least privilege. If the pipeline's credentials leaked or its code had a bug, a superuser could damage every database on the server. `risk_app` can only affect `riskdata`. It's a control in itself.

</details>

<details><summary>5. Why put thresholds in settings.yaml instead of the code?</summary>

So they can change without a code release, they're documented in one reviewable place for auditors, and the same check logic can be reused with different thresholds.

</details>

### My notes

-

---

## Phase 2: Data model

### Key ideas

- **Staging vs. clean:** raw data lands in staging tables exactly as received, with almost no constraints. Checks run on staging. Only rows that pass are promoted to clean tables, which have strict constraints. A strict table would reject a whole load; staging lets you keep the good 99% and record the bad 1%.
- **Securities master:** the firm's single list of instruments. Positions and prices refer to it. An identifier that isn't in it is "unmapped". Real firms use ISIN/CUSIP/FIGI; this project uses tickers (a documented trade-off).
- **`NUMERIC`, never `FLOAT`, for money and quantities.** Floating point can't store many decimals exactly, which creates false reconciliation breaks.
- **`DATE` for business dates, `TIMESTAMPTZ` for load times.**
- **Constraints are documentation the database enforces:** primary keys, foreign keys, `CHECK`, `NOT NULL`.

### Real problems I hit

- **Pence vs. pounds.** London stocks like AZN.L are quoted in pence (GBp). Multiplying pence by the GBP/USD rate overstates value 100x. Fix: a `price_scale` column (0.01 for AZN.L). Value = quantity × price × price_scale × FX rate.

### Questions

<details><summary>6. Why does positions_staging have no foreign key to security_master?</summary>

If it did, an unmapped identifier would crash the whole load and you'd never get to log it. Staging must accept bad data so checks can find it.

</details>

<details><summary>7. What's the primary key of market_prices, and why?</summary>

`(security_id, price_date)`: one price per security per day. The database itself then makes duplicate prices impossible in the clean table.

</details>

<details><summary>8. Why NUMERIC instead of FLOAT for prices?</summary>

Floating point can't represent many decimals exactly (0.1 + 0.2 ≠ 0.3), and those tiny errors show up as false breaks when two quantities should match exactly.

</details>

<details><summary>9. Explain the AstraZeneca price_scale problem.</summary>

London-listed shares are quoted in pence. A price of 11,500 means £115.00. Without scaling, converting to USD treats pence as pounds and overstates exposure 100 times. `price_scale = 0.01` fixes it.

</details>

### My notes

-

---

## Phase 3: Ingestion

### Key ideas

- **Idempotency:** running a load twice gives the same result as running it once. Two methods:
  - **Delete-then-insert** (staging tables): in one transaction, delete this source's rows for the date, then insert. Also removes rows that disappeared from the source.
  - **Upsert** (`INSERT ... ON CONFLICT DO UPDATE`, tables with a primary key): inserts new rows, updates existing ones.
- **Lineage:** every row records `source`, `file_name` and `loaded_at`, so "why is this number wrong?" takes minutes, not hours.
- **Business date vs. load date:** Monday's prices load Tuesday morning. Mixing them up is a classic bug.
- **Raw close, not adjusted close:** adjusted prices are restated backward after dividends and splits, so yesterday's numbers would change after the fact.
- **FX quoting direction:** `EURUSD=X` is dollars per euro, which is `usd_per_unit`. `JPY=X` is the other way (yen per dollar). Getting a rate upside down is a classic, expensive mistake.
- **A USD row at rate 1.0** means every security converts the same way, with no special case.
- **Stage, then merge:** pandas writes a temp table; SQL upserts from it.
- **Custodians use their own formats:** different column names and account IDs, mapped on load. Unknown accounts are kept, never dropped.

### Real problems I hit

- **UK bank holiday (2026-08-31):** London was closed while New York was open. Yahoo returned an empty AZN.L price, and recent pandas versions keep empty values when reshaping, so a NULL reached staging. The `NOT NULL` constraint on `market_prices` refused it. Fix: drop rows with no price on load. Lesson: exchanges have different holidays, and constraints are a last line of defense.
- **The position generator returned `None`** because the function body was still the skeleton's `...`. Lesson: a function without a `return` returns `None`.

### Questions

<details><summary>10. What is idempotency, and why does a risk pipeline need it?</summary>

An operation is idempotent if doing it twice has the same effect as doing it once. Risk teams re-run loads constantly (vendor corrections, late files), so a re-run must never duplicate data.

</details>

<details><summary>11. When would you choose delete-then-insert over an upsert?</summary>

Delete-then-insert suits staging tables with no primary key, and it also removes rows that have disappeared from the source. Upsert suits tables with a primary key where you want to keep existing rows and update changed ones.

</details>

<details><summary>12. Why store raw closing prices rather than adjusted ones?</summary>

Positions are valued at the actual traded price. Adjusted history changes whenever a dividend or split happens, which would make past reports impossible to reproduce.

</details>

<details><summary>13. The custodian file contains an account ID you don't recognise. What does the loader do, and why?</summary>

It keeps the row with the raw account ID as the portfolio. Dropping it would hide a real position; keeping it lets a check flag it.

</details>

<details><summary>14. Why does the loader check both position files exist before loading either?</summary>

So you never end up with one source loaded and the other missing, which would make the reconciliation flag every position as one-sided.

</details>

### My notes

-

---

## Phase 4: Quality checks

### Key ideas

- **Severity:** errors block a record from the clean tables; warnings promote it but flag it for review.
- **One shape for every check:** each is a SQL query returning `entity_key` and `detail` (JSON). The runner wraps it in `INSERT INTO dq_exceptions ... SELECT`. Adding a check takes minutes.
- **Entity-key convention:** `PORTFOLIO|IDENTIFIER` for positions, `TICKER` for prices, `FX|CURRENCY` for rates. Promotion depends on it.
- **The eight checks:**

| Check | Dimension | Severity | Core SQL idea |
| --- | --- | --- | --- |
| missing_price | Completeness | Error | Anti-join held tickers to staged prices |
| missing_fx_rate | Completeness | Error | Anti-join held currencies to fx_rates |
| stale_price | Timeliness | Warning | `ROW_NUMBER()` over recent closes, compare with today |
| duplicate_position | Uniqueness | Error | `GROUP BY ... HAVING COUNT(*) > 1` |
| unmapped_identifier | Validity | Error | Anti-join to security_master |
| invalid_values | Validity | Error | `IS NULL OR <= 0`, two halves `UNION ALL` |
| source_reconciliation | Consistency | Error | `FULL OUTER JOIN` of OMS vs. custodian |
| large_price_move | Accuracy | Warning | Return vs. 60-day volatility (`LAG`, `STDDEV_SAMP`) |

- **Anti-join** (left join, keep the NULLs) finds what's missing.
- **`FULL OUTER JOIN`** finds what exists on only one side.
- **Volatility-scaled thresholds** beat fixed ones: 5% is huge for a bond ETF and routine for NVDA.
- **Parameters, never string-formatted values,** prevent SQL injection.
- **Test every check's SQL by hand** on bad data (it fires) and good data (it stays silent).
- **Prove it with planted errors:** an answer key records each break; a scoring script sorts every exception into caught, missed, expected cascade, or unexpected.
- **Promotion** copies only error-free rows into clean tables, using delete-then-insert so it's safe to re-run.

### Real problems I hit

- **2026-12-05 is a Saturday.** No prices, so every security would have been flagged missing. Lesson: business dates must be trading days (solved properly in Phase 6).
- **Missing thresholds** (`history_days`, `large_move_sigma`) caused "A value is required for bind parameter". Lesson: fail loudly when configuration is incomplete.
- **Stale check didn't fire at first** because `stale_days` was 3 but only one unchanged day was planted.
- **Cascades:** one typo (SPY → PSY) produced three exceptions: unmapped PSY, PSY only in the OMS, SPY only at the custodian. One duplicate produced a duplicate exception and a reconciliation mismatch.
- **JPM at 10x its price was only a warning,** so the bad price was promoted into the clean tables (468 standard deviations!).

### Questions

<details><summary>15. How did you decide whether a check is an error or a warning?</summary>

Error when the data is certainly unusable (an unmapped ticker, a negative price, the two sources disagreeing). Warning when it's probably fine but worth a look (a large move might be real news; a stale price might be an illiquid bond). The test: would using this record produce a wrong risk number with high confidence?

</details>

<details><summary>16. What's the difference between a stale price and a missing price?</summary>

Missing: there's no price at all, so the position can't be valued (completeness, error). Stale: there is a price but it hasn't changed, which may mean the feed stopped or the security didn't trade (timeliness, warning).

</details>

<details><summary>17. Why scale the large-move threshold by each security's volatility?</summary>

A fixed threshold is too loose for low-volatility instruments and too noisy for high-volatility ones. Comparing each move with that security's own normal behaviour (standard deviations) treats them fairly.

</details>

<details><summary>18. One typo in a ticker produced three exceptions. Why, and is that a problem?</summary>

The typo'd ticker is unmapped (1), exists only in the OMS (2), and the real ticker exists only at the custodian (3). It's normal: one root cause cascades across checks. The scoring script lists known cascades separately so they're explained, not mistaken for new problems.

</details>

<details><summary>19. How do you know your checks actually work?</summary>

Planted errors with an answer key, across three different seeds, scored automatically: every planted break caught, zero missed, every other exception explained. Plus unit tests for each check on bad and good data.

</details>

<details><summary>20. Should a 10x price move be a warning or an error?</summary>

My view: (write it). The trade-off: as a warning, a decimal error reaches the clean tables and every risk number using it. As an error, a genuine extreme move (rare, but real) would be blocked until a human approves it. One option: escalate to an error above an extreme multiple, such as 10 standard deviations.

</details>

<details><summary>21. Why is a duplicated position excluded entirely rather than promoting one copy?</summary>

Safer: you can't know which copy is right, or whether the quantity should actually be doubled. Excluding it forces a human decision. The cost is that the portfolio's numbers are incomplete until it's resolved.

</details>

### Results: planted breaks across three seeds

| Seed | Planted | Caught | Missed | Cascades | Unexpected (and why) |
| --- | --- | --- | --- | --- | --- |
| 7 | 7 | 0 | 0 | 3 | 0 |
| 11 (with stale) | 8 | 0 | 0 | 3 | 0 |
| 23 | 7 | 0 | 0 | 3 | 0 |

### My notes

-

---

## Phase 5: Issue workflow and the daily report

### Key ideas

- **Exceptions vs. issues:** an exception is one observation in one run; an issue is the ongoing problem behind it. Six days of a stale price is six exceptions but one issue, six days old.
- **Lifecycle:** open → investigating → resolved (fixed) or accepted (tolerated). Every change records who, when and why in `dq_issue_history`. Auditors look for exactly this trail.
- **Partial unique index:** at most one *active* issue per key, while closed issues may repeat.
- **`ON CONFLICT (issue_key) WHERE status IN (...)`** targets that partial index.
- **Idempotent sync:** a re-run of the same date doesn't increase `times_seen`.
- **Never auto-resolve:** issues not seen today show as "cleared, awaiting confirmation" for a human to close.
- **Write the report for one reader:** a risk manager at 7:30 a.m. deciding which portfolios to trust. The headline names affected portfolios, because their decision is about portfolios, not about the pipeline.
- **Report sections:** headline, coverage (promoted, priced, reconciled %), affected portfolios, counts vs. prior day, new, aging (3+ days), cleared.

### Real problems I hit

- **Copying the HTML template from a preview stripped all the tags,** so Jinja failed with "'p' is undefined". Lesson: download files; don't copy rendered output.
- **Accepting an issue, then re-running the checks, opened a new issue.** "Accepted" currently means "accepted until flagged again".
- **When a frozen GLD price resumed,** the catch-up jump was flagged as a large move: a cascade from the stale feed.

### Questions

<details><summary>22. Why separate exceptions from issues?</summary>

Exceptions are raw evidence per run; issues are the workflow. Without issues, a recurring problem looks like many new problems, and you can't track age, ownership or resolution.

</details>

<details><summary>23. Why is the unique index on issue_key partial?</summary>

A problem can be resolved and later recur (the same feed breaks next month). That's a new issue and history should show both. A plain unique constraint would forbid it.

</details>

<details><summary>24. Why not auto-resolve issues that weren't flagged today?</summary>

Not being flagged doesn't prove it was fixed: the data might be missing, the check might have changed, or the problem might be intermittent. A human confirms, which also leaves an audit trail.

</details>

<details><summary>25. You get 200 warnings tomorrow morning. What do you do first?</summary>

Check whether one root cause explains most of them (a bad vendor file, a market-wide event, a threshold change), using the counts by dimension and the affected-portfolio view. Fix or explain the root cause, then review what's left. And ask whether the threshold is causing alert fatigue.

</details>

<details><summary>26. Why does the headline name portfolios instead of saying "2 errors"?</summary>

The reader's decision is which portfolios' risk numbers to use. Naming them turns a data problem into an action.

</details>

<details><summary>27. Should "accepted" suppress future exceptions for the same problem?</summary>

My view: (write it). Options: no suppression, so nothing is ever silenced (current behaviour), or a suppression list with an expiry date, such as "ignore stale GLD until 2026-12-18".

</details>

### Results: five-day scenario

| Day | Headline | New | Aging | Cleared | GLD times_seen |
| --- | --- | --- | --- | --- | --- |
| 0 (12-07) | | | | | |
| 1 (12-08) | | | | | |
| 2 (12-09) | | | | | |
| 3 (12-10) | | | | | |
| 4 (12-11) | | | | | |
| 4 after accept | | | | | |
| 5 (12-14) | | | | | |

### My notes

-

---

## Phase 6: Orchestration, testing and scheduling

### Key ideas

- **Dependency injection:** functions take the engine and date as arguments instead of creating them, so tests can pass in a test database. Command-line `main()` functions are thin wrappers.
- **The orchestrator owns the run:** it records the run before loading anything, so even a failed load leaves a record.
- **Fail loudly, always report:** steps run in order; on failure the run is marked `failed` with the step and error; a report is *always* built; exit code 1 tells the scheduler.
- **Run status ≠ data status:** a run can succeed and the report still be red. The pipeline worked; the data has problems.
- **Logging:** one logger per module (`logging.getLogger(__spec__.name)`), set up once by the entry point, written to the console and `logs/pipeline_<date>.log`. Info for progress, warning for oddities, error before raising.
- **Trading calendar:** skip NYSE holidays; default to the previous trading day for 7 a.m. runs. Files are named by business date, not run date.
- **Tests against a separate database,** with a safety `assert` that refuses to run against anything but `riskdata_test`.
- **A good test fires on bad data and stays silent on good data.** Proven by deliberately breaking code and watching the right test fail.
- **Scheduling:** Task Scheduler (Windows) or cron (Mac/Linux), weekdays at 7 a.m.

### Real problems I hit

- **Logger names showed `__main__`** when modules ran with `python -m`. Fix: `__spec__.name`.
- **A quiet failure:** `finish_run` failed (an old `runs.py`, then a missing column), but the pipeline is designed to log and continue, so the run silently stayed `running`. The test caught it because it asserts the outcome, not just "no crash".
- **The test database schema was out of date:** the `DROP` line didn't include the Phase 5 tables, then the Phase 6 columns were missing. Lesson: `schema.sql` must always describe the full current database.
- **The scheduled run processed 2026-12-14 at 4:25 p.m. on 12-15:** correct by design; morning runs process the previous trading day.

### Questions

<details><summary>28. Walk me through what happens when the price load fails at 7:02 a.m.</summary>

The run row already exists (created first). The exception is logged with a traceback; the run is marked `failed` with `failed_step = 'load prices'` and the error; the `finally` block still builds the report, whose headline says "Red: load prices failed at 07:02 (...)"; the process exits with code 1 so the scheduler records a failure.

</details>

<details><summary>29. The database is down. What happens, and how would a real team find out?</summary>

The pipeline can't create a run or a report, so it logs the error and exits with code 1. Since nothing was recorded, a real team relies on monitoring that alerts when no report has appeared by, say, 7:30.

</details>

<details><summary>30. Why do tests use a separate database, and what's the safety assert for?</summary>

Tests empty and rebuild tables, which would destroy real data. The assert refuses to run unless the URL contains `riskdata_test`, making an accident impossible rather than unlikely.

</details>

<details><summary>31. What is dependency injection and why did you refactor for it?</summary>

Passing dependencies (the database engine, the date) into functions instead of creating them inside. It let tests run the real functions against a test database, and let the orchestrator share one engine across steps.

</details>

<details><summary>32. A run succeeded but the report is red. Is something wrong?</summary>

No. Run status says the pipeline worked; the headline says whether the data can be trusted. A pipeline that runs perfectly and finds errors has done its job.

</details>

<details><summary>33. How would this pipeline need to change for bonds or derivatives?</summary>

More fields to validate (maturity, coupon, notional, strike, expiry), prices that don't trade daily (so staleness rules differ by asset class), model-based valuations instead of quoted prices, and identifiers like CUSIP/ISIN instead of tickers.

</details>

<details><summary>34. What would you do differently with more time?</summary>

My answer: (write it). Ideas: per-exchange trading calendars; ISINs instead of tickers; trading-day aging; suppression rules with expiry; a data-quality trend dashboard; dbt or Great Expectations; feeding the clean tables into a risk report (Project 2).

</details>

### Results: scheduled runs

| Week | Trading days run | Successes | Failures (and why) | Real data issues found |
| --- | --- | --- | --- | --- |
| 1 | | | | |
| 2 | | | | |

### My notes

-

---

## Interview prep

### The 90-second walkthrough

> Risk numbers depend on positions and prices being right, so I built the controls that prove they are. Every morning the pipeline loads prices, FX rates and positions from two independent sources into staging with full lineage. Eight checks across six data-quality dimensions catch missing, stale, duplicated, invalid, inconsistent and implausible data. Only error-free rows are promoted to clean tables; every problem becomes a tracked issue with an owner and an audit trail. A daily report tells a risk manager in one line which portfolios to trust. I proved it with planted errors across three scenarios: every break caught. It has 26 automated tests and ran on schedule for two weeks, where it also found real problems in the market data, like a UK bank holiday leaving an empty price.

### Five stories worth telling (use Situation, Task, Action, Result)

1. **The pence problem:** a London listing would have overstated exposure 100x.
2. **The UK bank holiday:** a vendor returned an empty price and a constraint caught it.
3. **One typo, three exceptions:** how breaks cascade, and how the scoring separated them.
4. **The 10x price that was only a warning:** a severity decision with a real trade-off.
5. **The quiet failure:** a resilient pipeline hid a bug, and an outcome-based test caught it.

### Practice questions not covered above

<details><summary>35. What is a reconciliation break, and how many kinds did you handle?</summary>

A disagreement between two records of the same thing. Three kinds: quantity mismatch, position only in the OMS, position only at the custodian.

</details>

<details><summary>36. What is alert fatigue, and how did you design against it?</summary>

When readers get so many alerts they stop reading them and miss the real one. Volatility-scaled thresholds, severity levels, one issue per recurring problem, cascades explained, and a one-line headline.

</details>

<details><summary>37. If you tightened the large-move check from 4 to 2 standard deviations, what would happen?</summary>

Warnings would jump: about 5% of normal daily moves fall beyond 2 standard deviations, and real returns have fatter tails, so most days would show at least one warning across 22 securities. That causes alert fatigue.

</details>

<details><summary>38. What is lineage, and what columns give you it?</summary>

Knowing where each row came from and when: `source` / `source_system`, `file_name`, `loaded_at`, plus `run_id` on promoted positions.

</details>

---

## Glossary

| Term | Meaning |
| --- | --- |
| Position | How much of a security a portfolio holds on a date |
| Securities master | The firm's single reference list of instruments |
| OMS / book of record | The firm's internal record of holdings |
| Custodian | The bank that holds the assets and keeps an independent record |
| Business date | The date the data describes |
| Exposure | Money at stake: quantity × price × price scale × FX rate |
| Reconciliation | Comparing two records of the same thing |
| Break | A disagreement found by a check or reconciliation |
| Control | A process or automated check that prevents or detects errors |
| Staging / clean | Raw as-received data vs. validated, trusted data |
| Idempotent | Doing it twice has the same effect as doing it once |
| Lineage | Where a row came from and when |
| Anti-join | Left join, then keep rows with no match: finds what's missing |
| Cascade | Extra exceptions caused by one root problem |
| Severity | Error (blocks promotion) vs. warning (flags only) |
| Alert fatigue | Too many alerts, so real ones get ignored |
| VaR | Value at Risk: a loss a portfolio should not exceed over a period at a confidence level |
| BCBS 239 | Basel Committee principles for risk data aggregation and reporting |