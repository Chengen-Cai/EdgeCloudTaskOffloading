param(
    [string]$Python = "python",
    [ValidateSet("DR01","DR02","DR03","DR04","DR05","DR06","DR07","DR08","DR09","all")]
    [string]$Case = "DR03",
    [ValidateSet("Simulation","Reference")][string]$Mode="Simulation",
    [int]$Count=24
)
$ErrorActionPreference="Stop"
Set-Location -LiteralPath $PSScriptRoot
if ($Python -eq "python" -and (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {$Python=".\.venv\Scripts\python.exe"}
& $Python -B -s -c "from PIL import Image"
if ($LASTEXITCODE -ne 0){throw "Pillow is required. See README.md for environment setup or pass -Python with an existing Python 3.12 interpreter."}
& $Python -B -s -m experiments.run --case $Case --mode $Mode --count $Count
if ($LASTEXITCODE -ne 0){throw "Demo failed. See the Python traceback."}
Write-Output "Results in runs/. Load one run's nodes/*.jsonl in server/dashboard.html."
