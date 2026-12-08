param(
    [ValidateSet('smoke','pilot','pilot_n20','confirmation','sensitivity','scaling_shift_study')]
    [string]$Stage = 'pilot'
)

$Root = 'D:\Quantum\article13_qaoa_retuning'
$PidFile = Join-Path $Root "state\${Stage}_launcher.pid"
if (-not (Test-Path -LiteralPath $PidFile)) {
    Write-Output "No PID file found for stage '$Stage'."
    exit 0
}
$pidVal = [int](Get-Content -LiteralPath $PidFile -Raw).Trim()
$proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
if ($proc) {
    # Stop entire process tree so spawned CUDA/CPU workers exit cleanly
    & taskkill /PID $pidVal /T /F | Out-Null
    Write-Output "Stopped process tree for PID $pidVal (Stage: $Stage). Checkpoints remain safe for --resume."
} else {
    Write-Output "Process PID $pidVal is no longer running."
}
