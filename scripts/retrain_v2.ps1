# AgentGuard v2 retrain workflow (length-bias fix + Phase 4 gates)
#
# Usage:
#   .\scripts\retrain_v2.ps1 -Prepare              # local only
#   .\scripts\retrain_v2.ps1 -Prepare -PushKaggle   # prepare + upload kernel (you wait on Kaggle)
#   .\scripts\retrain_v2.ps1 -AfterKaggle           # download model + run all gates
#
# Manual steps between -PushKaggle and -AfterKaggle:
#   1. Open Kaggle kernel logs; wait until training finishes and HF/ONNX probe PASS.
#   2. Then run: .\scripts\retrain_v2.ps1 -AfterKaggle

param(
    [switch]$Prepare,
    [switch]$PushKaggle,
    [switch]$AfterKaggle,
    [switch]$All
)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
$env:PYTHONPATH = $Root

function Write-Step([string]$Title) {
    Write-Host ""
    Write-Host "=== $Title ===" -ForegroundColor Cyan
}

function Invoke-Checked([string]$Label, [scriptblock]$Block) {
    Write-Step $Label
    & $Block
    if ($LASTEXITCODE -ne 0) {
        Write-Error "$Label failed (exit $LASTEXITCODE)"
    }
}

if ($All) {
    $Prepare = $true
    $PushKaggle = $true
}

if (-not ($Prepare -or $PushKaggle -or $AfterKaggle)) {
    Write-Host @"
AgentGuard v2 retrain workflow

  .\scripts\retrain_v2.ps1 -Prepare
      Regenerate training JSONL with partial benign padding + short benign rows.

  .\scripts\retrain_v2.ps1 -PushKaggle
      Same as -Prepare, then upload Kaggle kernel (GPU training -- you wait).

  .\scripts\retrain_v2.ps1 -AfterKaggle
      Download ONNX, verify probes, run Phase 4 gate suite.

Ship when ALL gates pass (see docs/RECOVERY_PLAN.md Phase 4).
"@
    exit 0
}

if ($Prepare -or $PushKaggle) {
    Invoke-Checked "Fetch deepset train/test splits (train mix, test gate)" {
        py -3.12 -c "from benchmarks.external_eval import CORPORA, fetch_corpus; fetch_corpus(CORPORA['deepset'], splits=('train',)); fetch_corpus(CORPORA['deepset'], splits=('test',))"
    }
    Invoke-Checked "Prepare training data (v2 length fix)" {
        py -3.12 training/prepare_dataset.py --source anthropic
    }
    $manifest = Get-Content "training/data/prepare_manifest.json" | ConvertFrom-Json
    Write-Host "Manifest: padded=$($manifest.padded_benign_added) short_benign=$($manifest.short_benign_added) ratio=$($manifest.length_ratio_after)"
    if ([double]$manifest.length_ratio_after -gt 1.25) {
        Write-Error "length_ratio_after > 1.25 - fix corpus before training"
    }
}

if ($PushKaggle) {
    Invoke-Checked "Upload Kaggle kernel" {
        .\scripts\push_kaggle_kernel.ps1
    }
    Write-Host ""
    Write-Host "MANUAL: Wait for Kaggle kernel to finish (HF/ONNX probe must PASS)." -ForegroundColor Yellow
    Write-Host "Then run: .\scripts\retrain_v2.ps1 -AfterKaggle" -ForegroundColor Yellow
}

if ($AfterKaggle) {
    Invoke-Checked "Download Kaggle model + verify probes" {
        .\scripts\download_kaggle_model.ps1
        py -3.12 scripts\verify_model.py
    }
    Invoke-Checked "Export ONNX from checkpoint" {
        py -3.12 training/export_onnx.py
        py -3.12 scripts\verify_model.py
    }
    Invoke-Checked "Phase 4 gates" {
        .\scripts\run_phase4_gates.ps1
    }
}

Write-Host ""
Write-Host "Done." -ForegroundColor Green
