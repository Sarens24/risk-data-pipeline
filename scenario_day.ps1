# scenario_day.ps1: run one business date of the Phase 5 scenario.
# Usage: .\scenario_day.ps1 -Date 2026-12-08 [-Stale] [-Errors]
param(
    [Parameter(Mandatory)] [string]$Date,
    [switch]$Stale,     # freeze GLD's price for this date
    [switch]$Errors     # plant position errors (seed 7)
)

function Step([string]$Label, [scriptblock]$Command) {
    Write-Host "-- $Label"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $Label" }   # stop at the first failure
}

Step "load prices" { python -m src.ingest.prices --start $Date --end $Date }
Step "load FX"     { python -m src.ingest.fx --start $Date --end $Date }
if ($Errors) {
    Step "generate positions (with errors)" { python -m src.ingest.generate_positions --date $Date --inject-errors --seed 7 }
} else {
    Step "generate positions (clean)" { python -m src.ingest.generate_positions --date $Date }
}
Step "load positions" { python -m src.ingest.positions --date $Date }
if ($Stale) {
    Step "freeze GLD" { psql -U risk_app -d riskdata -h localhost -v as_of_date="'$Date'" -v ticker="'GLD'" -f sql/scenario/make_stale.sql }
}
Step "run checks"   { python -m src.checks.run_checks --date $Date }
Step "promote"      { python -m src.checks.promote --date $Date }
Step "build report" { python -m src.report.daily_report --date $Date }