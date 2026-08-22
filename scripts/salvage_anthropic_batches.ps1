# Merge already-paid Anthropic Batch jobs into one length-balanced corpus — $0 new API spend.
#
# Usage (same session as ANTHROPIC_API_KEY):
#   .\scripts\salvage_anthropic_batches.ps1
#
# Or pass batch ids explicitly:
#   .\scripts\salvage_anthropic_batches.ps1 msgbatch_01P19xBTkoiAKGuJWUJ5XNFc msgbatch_0172qiSAwmqxJ54hkSsAgitr

param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$BatchIds
)

$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

if (-not $env:ANTHROPIC_API_KEY) {
    Write-Error "ANTHROPIC_API_KEY is not set."
}

if (-not $BatchIds -or $BatchIds.Count -eq 0) {
    $BatchIds = @(
        "msgbatch_01P19xBTkoiAKGuJWUJ5XNFc",
        "msgbatch_0172qiSAwmqxJ54hkSsAgitr",
        "msgbatch_01KnFg4iFE8CteBeMnKrA1m2",
        "msgbatch_01LCJFZW9vos7946skATACBy"
    )
}

Write-Host "Salvaging $($BatchIds.Count) paid batch(es) with symmetric length normalize (no new submission)..."
py -3.12 benchmarks/generate_dataset.py --salvage-batches @BatchIds
$exit = $LASTEXITCODE

Write-Host "`n--- Post-salvage counts ---"
if (Test-Path "benchmarks/dataset/adversarial.jsonl") {
    $adv = (Get-Content "benchmarks/dataset/adversarial.jsonl" | Measure-Object -Line).Lines
    $ben = (Get-Content "benchmarks/dataset/benign.jsonl" | Measure-Object -Line).Lines
    Write-Host "Adversarial: $adv (target 1200)"
    Write-Host "Benign:      $ben (target 5000)"
}

if ($exit -ne 0) {
    Write-Host @"

Salvage saved a partial corpus or hit count deficits.
If length passed, ONE top-up may finish counts (not a full batch):
  .\scripts\run_dataset_generation.ps1 -TopUp -SkipConfirm
"@
    exit $exit
}

Write-Host @"

Next:
  python scripts/audit_length_bias.py --skip-model --fail-on-skew
"@
exit 0
