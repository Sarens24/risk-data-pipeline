# score_seed.ps1: rebuild 2026-12-07 with planted errors for one seed, then score it.
# Usage: .\score_seed.ps1 -Seed 7 [-IncludeStale]
param(
    [Parameter(Mandatory)] [int]$Seed,
    [switch]$IncludeStale
)
$Date = "2026-12-07"

function Step([string]$Label, [scriptblock]$Command) {
    Write-Host "-- $Label"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Step failed: $Label" }
}

Step "reload clean prices"  { python -m src.ingest.prices --start $Date --end $Date }
Step "reload FX"            { python -m src.ingest.fx --start $Date --end $Date }
Step "generate positions"   { python -m src.ingest.generate_positions --date $Date --inject-errors --seed $Seed }
Step "load positions"       { python -m src.ingest.positions --date $Date }
if ($IncludeStale) {
    Step "plant price errors (with stale)" { python -m scripts.inject_price_errors --date $Date --seed $Seed --include-stale }
} else {
    Step "plant price errors"              { python -m scripts.inject_price_errors --date $Date --seed $Seed }
}
Step "run checks"           { python -m src.checks.run_checks --date $Date }
Step "promote"              { python -m src.checks.promote --date $Date }
Step "score"                { python -m scripts.compare_answer_key --date $Date }