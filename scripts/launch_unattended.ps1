param(
    [ValidateSet('smoke','pilot','pilot_n20','confirmation','sensitivity')]
    [string]$Stage = 'pilot',
    [ValidateSet('hybrid','gpu','cpu')]
    [string]$Backend = 'hybrid',
    [int]$CpuWorkers = 0,
    [switch]$IncludeN20
)

$Root = 'D:\Quantum\article13_qaoa_retuning'
$Python = 'C:\Users\Admin Riset\miniconda3\envs\quantum_env\python.exe'
$StateDir = Join-Path $Root 'state'
$LogsDir = Join-Path $Root 'logs'
New-Item -ItemType Directory -Path $StateDir -Force | Out-Null
New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null

$PidFile = Join-Path $StateDir "${Stage}_launcher.pid"
$Stdout = Join-Path $LogsDir "${Stage}_stdout.log"
$Stderr = Join-Path $LogsDir "${Stage}_stderr.log"

if (Test-Path -LiteralPath $PidFile) {
    $ExistingPidText = (Get-Content -LiteralPath $PidFile -Raw).Trim()
    if ($ExistingPidText -match '^\d+$') {
        $ExistingPid = [int]$ExistingPidText
        if (Get-Process -Id $ExistingPid -ErrorAction SilentlyContinue) {
            throw "Stage '$Stage' is already running with PID $ExistingPid. Use scripts\check_status.ps1 -Stage $Stage."
        }
    }
    Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
}

$Arguments = @(
    '-u',
    (Join-Path $Root 'run_article13.py'),
    '--stage', $Stage,
    '--backend', $Backend,
    '--resume',
    '--analyze-after'
)
if ($CpuWorkers -gt 0) {
    $Arguments += @('--cpu-workers', "$CpuWorkers")
}
if ($IncludeN20) {
    $Arguments += '--include-n20'
}

$Process = Start-Process -FilePath $Python `
    -ArgumentList $Arguments `
    -WorkingDirectory $Root `
    -RedirectStandardOutput $Stdout `
    -RedirectStandardError $Stderr `
    -WindowStyle Hidden `
    -PassThru

Set-Content -LiteralPath $PidFile -Value $Process.Id -Encoding ascii
Write-Output "STARTED DETACHED RUN (0 Antigravity quota used)"
Write-Output "  Stage   : $Stage"
Write-Output "  Backend : $Backend"
Write-Output "  PID     : $($Process.Id)"
Write-Output "  Stdout  : $Stdout"
Write-Output "  Stderr  : $Stderr"
Write-Output "Check progress anytime with:"
Write-Output "  powershell -ExecutionPolicy Bypass -File .\scripts\check_status.ps1 -Stage $Stage"
