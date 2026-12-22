#Requires -Version 7.0
param(
    [Parameter(Mandatory)][string]$Python,
    [Parameter(Mandatory)][string]$Name,
    [Parameter(Mandatory)][string[]]$PythonArgs
)
$ErrorActionPreference = 'Stop'
$exe = (Get-Command $Python -CommandType Application | Select-Object -First 1).Source
if (-not $exe) { throw 'Python executable not found' }
$root = Split-Path $PSScriptRoot
$logs = Join-Path $root 'work'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$prefix = Join-Path $logs "$stamp-$Name"
$stdout = "$prefix.stdout.log"
$stderr = "$prefix.stderr.log"
if ((Test-Path $stdout) -or (Test-Path $stderr)) { throw 'Output already exists' }
$runExit = $null
$completed = $false
@{ executable=$exe; arguments=$PythonArgs; started=(Get-Date).ToString('o') } |
    ConvertTo-Json | Set-Content "$prefix.invocation.json"
# Arguments supplied to this helper must not contain embedded quotes.
$quoted = $PythonArgs | ForEach-Object {
    if ($_.Contains('"')) { throw 'Embedded quotes are unsupported' }
    '"' + $_ + '"'
}
$process = Start-Process -FilePath $exe -ArgumentList $quoted -WorkingDirectory $root `
    -Wait -PassThru -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr
$completed = $process.HasExited
if ($completed) { $runExit = $process.ExitCode }
@{ completed=$completed; exit=$runExit; ended=(Get-Date).ToString('o'); stdout=$stdout; stderr=$stderr } |
    ConvertTo-Json | Set-Content "$prefix.completion.json"
Get-Content $stdout
Get-Content $stderr
Write-Output "Completed=$completed Exit=$runExit Logs=$prefix"
if (-not $completed -or $runExit -ne 0) { throw "Check failed: $Name" }
