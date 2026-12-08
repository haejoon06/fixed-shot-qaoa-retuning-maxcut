param(
    [ValidateSet('smoke','pilot','pilot_n20','confirmation','sensitivity','scaling_shift_study')]
    [string]$Stage = 'pilot'
)

$Root = 'D:\Quantum\article13_qaoa_retuning'
$StateDir = Join-Path $Root 'state'
$LogsDir = Join-Path $Root 'logs'
$RunsDir = Join-Path $Root "runs\$Stage"

$PidFile = Join-Path $StateDir "${Stage}_launcher.pid"
$SuccessFile = Join-Path $StateDir "${Stage}_SUCCESS"
$FailedFile = Join-Path $StateDir "${Stage}_FAILED"
$ValProg = Join-Path $StateDir "${Stage}_val_progress.json"
$TestProg = Join-Path $StateDir "${Stage}_progress.json"
$Stdout = Join-Path $LogsDir "${Stage}_stdout.log"
$Stderr = Join-Path $LogsDir "${Stage}_stderr.log"

Write-Output "=== Article 13 Status: $Stage ==="
if (Test-Path -LiteralPath $PidFile) {
    $pidRaw = (Get-Content -LiteralPath $PidFile -Raw).Trim()
    if ($pidRaw -match '^\d+$') {
        $pidVal = [int]$pidRaw
        $proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Output "Process     : RUNNING (PID $pidVal, CPU=$($proc.CPU))"
        } else {
            Write-Output "Process     : NOT RUNNING (stale PID $pidVal in ${Stage}_launcher.pid)"
        }
    } else {
        Write-Output "Process     : NOT RUNNING (invalid PID file)"
    }
} else {
    Write-Output "Process     : No PID file recorded"
}

if (Test-Path -LiteralPath $SuccessFile) {
    Write-Output "Sentinel    : SUCCESS"
} elseif (Test-Path -LiteralPath $FailedFile) {
    Write-Output "Sentinel    : FAILED (see $FailedFile)"
} else {
    Write-Output "Sentinel    : IN PROGRESS / NOT FINISHED"
}

$valCkptDir = Join-Path $RunsDir 'val_checkpoints'
$testCkptDir = Join-Path $RunsDir 'test_checkpoints'
$valDone = if (Test-Path -LiteralPath $valCkptDir) { (Get-ChildItem -LiteralPath $valCkptDir -Filter '*.json' -File -ErrorAction SilentlyContinue).Count } else { 0 }
$testDone = if (Test-Path -LiteralPath $testCkptDir) { (Get-ChildItem -LiteralPath $testCkptDir -Filter '*.json' -File -ErrorAction SilentlyContinue).Count } else { 0 }
Write-Output "Checkpoints : val=$valDone, test=$testDone"

foreach ($pf in @($ValProg, $TestProg)) {
    if (Test-Path -LiteralPath $pf) {
        Write-Output "--- $(Split-Path $pf -Leaf) ---"
        Get-Content -LiteralPath $pf -Raw
    }
}

Write-Output "--- GPU Utilization ---"
nvidia-smi --query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu --format=csv,noheader

if (Test-Path -LiteralPath $Stdout) {
    $outLines = Get-Content -LiteralPath $Stdout -Tail 10 -ErrorAction SilentlyContinue
    if ($outLines) {
        Write-Output "--- Last 10 stdout lines ---"
        $outLines
    }
}
if (Test-Path -LiteralPath $Stderr) {
    $errLines = Get-Content -LiteralPath $Stderr -Tail 10 -ErrorAction SilentlyContinue
    if ($errLines) {
        Write-Output "--- Last 10 stderr lines ---"
        $errLines
    }
}
exit 0
