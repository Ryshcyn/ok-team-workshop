#Requires -Version 7.0
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$BackupDirectory,
    [string]$WorkingRoot = (Join-Path $env:LOCALAPPDATA 'ok-ww\data\apps\ok-ww\working')
)
. (Join-Path $PSScriptRoot 'LocalCandidate.Common.ps1')
$WorkingRoot = [IO.Path]::GetFullPath($WorkingRoot)
$BackupDirectory = [IO.Path]::GetFullPath($BackupDirectory)
Assert-WorkshopTarget $WorkingRoot
Assert-WorkshopHostClosed $WorkingRoot
$receipt = Get-Content -LiteralPath (Join-Path $BackupDirectory 'receipt.json') -Raw | ConvertFrom-Json
if ($receipt.working_root -ne $WorkingRoot) { throw 'Backup belongs to a different working directory' }
$inventory = Get-Content -LiteralPath (Join-Path $BackupDirectory 'inventory.json') -Raw | ConvertFrom-Json -AsHashtable
$original = Join-Path $BackupDirectory 'original'
if ($receipt.original_existed) { Assert-WorkshopInventory $original $inventory }
$plugin = Join-Path $WorkingRoot 'ok_import\ok_team_workshop'
if (-not $PSCmdlet.ShouldProcess($plugin, 'Restore verified original plugin')) { return }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$savedCandidate = Join-Path $BackupDirectory "candidate-before-restore-$stamp"
if (Test-Path -LiteralPath $savedCandidate) { throw 'Restore output already exists' }
Assert-WorkshopTarget $WorkingRoot
Assert-WorkshopHostClosed $WorkingRoot
$movedCandidate = $false
try {
    if (Test-Path -LiteralPath $plugin) {
        Move-Item -LiteralPath $plugin -Destination $savedCandidate
        $movedCandidate = $true
    }
    if ($receipt.original_existed) {
        Copy-Item -LiteralPath $original -Destination $plugin -Recurse -Force
        Assert-WorkshopInventory $plugin $inventory
    }
} catch {
    if (Test-Path -LiteralPath $plugin) {
        Move-Item -LiteralPath $plugin -Destination (Join-Path $BackupDirectory "failed-restore-$stamp")
    }
    if ($movedCandidate) { Move-Item -LiteralPath $savedCandidate -Destination $plugin }
    throw
}
Write-Output 'Original plugin restored. Configuration and team-code directories were not modified.'
