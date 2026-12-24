#Requires -Version 7.0
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$WorkingRoot = (Join-Path $env:LOCALAPPDATA 'ok-ww\data\apps\ok-ww\working'),
    [string]$CandidateZip = (Join-Path $PSScriptRoot 'ok-team-workshop-1.1.4-candidate.zip'),
    [string]$SumsFile = (Join-Path $PSScriptRoot 'SHA256SUMS.txt'),
    [string]$BackupRoot = (Join-Path $env:LOCALAPPDATA 'ok-team-workshop\candidate-backups')
)
. (Join-Path $PSScriptRoot 'LocalCandidate.Common.ps1')
$WorkingRoot = [IO.Path]::GetFullPath($WorkingRoot)
if (-not (Test-Path -LiteralPath $WorkingRoot -PathType Container)) { throw 'Working directory does not exist' }
Assert-WorkshopTarget $WorkingRoot
Assert-WorkshopHostClosed $WorkingRoot
$digest = Get-WorkshopCandidateHash $CandidateZip $SumsFile
$plugin = Join-Path $WorkingRoot 'ok_import\ok_team_workshop'
if (-not $PSCmdlet.ShouldProcess($plugin, 'Back up and install candidate plugin')) { return }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
$backup = Join-Path ([IO.Path]::GetFullPath($BackupRoot)) $stamp
if (Test-Path -LiteralPath $backup) { throw 'Backup directory already exists' }
if ($backup.StartsWith($plugin + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Backup must be outside plugin directory'
}
New-Item -ItemType Directory -Path $backup | Out-Null
$staging = Join-Path $backup 'staging'
$candidate = Expand-WorkshopCandidate $CandidateZip $staging
$candidateInventory = Get-WorkshopInventory $candidate
$inventory = Get-WorkshopInventory $plugin
$original = Join-Path $backup 'original'
$existed = Test-Path -LiteralPath $plugin
if ($existed) {
    if ((Get-Item -LiteralPath $plugin).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Plugin is a reparse point' }
    Copy-Item -LiteralPath $plugin -Destination $original -Recurse -Force
    Assert-WorkshopInventory $original $inventory
}
@{ working_root=$WorkingRoot; original_existed=$existed; candidate_sha256=$digest; created=(Get-Date).ToString('o') } |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $backup 'receipt.json')
$inventory | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $backup 'inventory.json')
Assert-WorkshopTarget $WorkingRoot
Assert-WorkshopHostClosed $WorkingRoot
$old = Join-Path $backup 'previous-live'
$movedOriginal = $false
$installed = $false
try {
    if ($existed) {
        Move-Item -LiteralPath $plugin -Destination $old
        $movedOriginal = $true
        Assert-WorkshopInventory $old $inventory
    }
    New-Item -ItemType Directory -Path (Split-Path $plugin) -Force | Out-Null
    Move-Item -LiteralPath $candidate -Destination $plugin
    $installed = $true
    Assert-WorkshopInventory $plugin $candidateInventory
} catch {
    # Preserve failed candidate artifacts; never clear configs/custom_teams.
    if ($installed -and (Test-Path -LiteralPath $plugin)) {
        Move-Item -LiteralPath $plugin -Destination (Join-Path $backup 'failed-candidate')
    }
    if ($movedOriginal -and (Test-Path -LiteralPath $old)) { Move-Item -LiteralPath $old -Destination $plugin }
    throw
}
Write-Output "Installed candidate. Complete verified backup: $backup"
Write-Output "Restore: .\Restore-OriginalPlugin.ps1 -BackupDirectory '$backup' -WorkingRoot '$WorkingRoot'"
