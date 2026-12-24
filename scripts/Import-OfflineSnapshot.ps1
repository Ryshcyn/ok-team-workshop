#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$SnapshotDirectory,
    [string]$WorkingRoot = (Join-Path $env:LOCALAPPDATA 'ok-ww\data\apps\ok-ww\working'),
    [string]$Python,
    [string]$CacheDirectory = (Join-Path $env:LOCALAPPDATA 'ok-team-workshop\cache-v1')
)
. (Join-Path $PSScriptRoot 'LocalCandidate.Common.ps1')
Assert-WorkshopTarget $WorkingRoot
Assert-WorkshopHostClosed $WorkingRoot
if (-not $Python) { $Python = Join-Path (Split-Path $WorkingRoot) 'python\python.exe' }
$exe = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
if (-not $exe) { throw 'Python executable not found; specify -Python' }
$worker = Join-Path $WorkingRoot 'ok_import\ok_team_workshop\WorkshopData.py'
if (-not (Test-Path -LiteralPath $worker)) { throw 'Install the candidate before importing a snapshot' }
$runExit = $null
$completed = $false
$logRoot = Join-Path ([IO.Path]::GetFullPath($CacheDirectory)) 'import-logs'
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null
$prefix = Join-Path $logRoot ((Get-Date -Format 'yyyyMMdd-HHmmss-fff') + '-snapshot')
$arguments = @($worker, '--import-snapshot', [IO.Path]::GetFullPath($SnapshotDirectory), '--cache-dir', [IO.Path]::GetFullPath($CacheDirectory))
if (Test-Path -LiteralPath "$prefix.stdout.log") { throw 'Import output already exists' }
@{ executable=$exe; arguments=$arguments; started=(Get-Date).ToString('o') } |
    ConvertTo-Json | Set-Content -LiteralPath "$prefix.invocation.json"
$quoted = $arguments | ForEach-Object {
    if ($_.Contains('"')) { throw 'Embedded quotes in paths are unsupported' }
    '"' + $_ + '"'
}
$process = Start-Process -FilePath $exe -ArgumentList $quoted -Wait -PassThru -WindowStyle Hidden `
    -RedirectStandardOutput "$prefix.stdout.log" -RedirectStandardError "$prefix.stderr.log"
$completed = $process.HasExited
if ($completed) { $runExit = $process.ExitCode }
@{ completed=$completed; exit=$runExit; ended=(Get-Date).ToString('o') } |
    ConvertTo-Json | Set-Content -LiteralPath "$prefix.completion.json"
Get-Content -LiteralPath "$prefix.stdout.log"
if (-not $completed -or $runExit -ne 0) { throw "Snapshot import failed (exit $runExit)" }
Write-Output 'Data cached. No community Python code was executed or imported into a team.'
