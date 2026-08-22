# Run Phase 4 ship criteria from docs/RECOVERY_PLAN.md
# Exits non-zero on first failure.

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$env:PYTHONPATH = $Root

$failures = @()

function Run-Gate([string]$Name, [scriptblock]$Block) {
    Write-Host ""
    Write-Host "=== $Name ===" -ForegroundColor Cyan
    try {
        & $Block
        if ($LASTEXITCODE -ne 0) {
            $script:failures += $Name
            Write-Host "FAIL: $Name (exit $LASTEXITCODE)" -ForegroundColor Red
        } else {
            Write-Host "PASS: $Name" -ForegroundColor Green
        }
    } catch {
        $script:failures += $Name
        Write-Host "FAIL: $Name - $_" -ForegroundColor Red
    }
}

Run-Gate "Corpus length skew" {
    py -3.12 scripts/audit_length_bias.py --fail-on-skew
}

Run-Gate "Scorer length sweep (benign filler)" {
    py -3.12 scripts/audit_length_bias.py
}

Run-Gate "External corpora (deepset + others)" {
    py -3.12 benchmarks/external_eval.py --all
}

Run-Gate "Adaptive paraphrase probes" {
    py -3.12 benchmarks/adaptive_eval.py
}

Run-Gate "ML threshold calibration (deepset)" {
    py -3.12 scripts/calibrate_ml_threshold.py --max-fpr 0.05
}

Run-Gate "Holdout benchmark" {
    .\scripts\run_benchmark_evaluation.ps1 -Holdout -RequireModel
}

Run-Gate "v1 gates (holdout)" {
    py -3.12 scripts/check_v1_gates.py --allow-cpu-latency --skip-model-size
}

Run-Gate "Length-bias unit tests" {
    py -3.12 -m pytest tests/test_length_bias.py -q --no-cov
}

Write-Host ""
if ($failures.Count -eq 0) {
    Write-Host "All Phase 4 gates passed." -ForegroundColor Green
    exit 0
}

Write-Host "Failed gates:" -ForegroundColor Red
$failures | ForEach-Object { Write-Host "  - $_" }
Write-Host ""
Write-Host "Review benchmarks/results/*.md before shipping." -ForegroundColor Yellow
exit 1
