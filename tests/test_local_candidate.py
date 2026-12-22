"""Exercise deployment scripts ONLY against disposable project-local fixtures.

Mock CIM records are scoped to the test PowerShell process. Production scripts
have no process-check bypass, and this test never touches the installed plugin.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt" and shutil.which("pwsh"), "Windows PowerShell fixture test")
class LocalCandidateTests(unittest.TestCase):
    def test_install_restore_and_process_guard_in_isolated_tree(self):
        work = (ROOT / "work").resolve()
        work.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="candidate-test-", dir=work) as directory:
            sandbox = Path(directory).resolve()
            self.assertEqual(sandbox.parent, work)  # All recursive cleanup/moves stay here.
            host = sandbox / "working"
            plugin = host / "ok_import" / "ok_team_workshop"
            plugin.mkdir(parents=True)
            (plugin / "original.txt").write_bytes(b"original plugin")
            shutil.copy2(ROOT / "manifest.json", plugin / "manifest.json")
            for marker in ("config.py", "src/char/CharFactory.py", "ok/ui/qt/kit/dialogs.py"):
                (host / marker).parent.mkdir(parents=True, exist_ok=True)
                (host / marker).touch()
            user = host / "configs" / "custom_teams"
            user.mkdir(parents=True)
            (user / "team.py").write_bytes(b"# preserved user code")
            candidate = sandbox / "candidate.zip"
            with zipfile.ZipFile(candidate, "w") as archive:
                for name in ("manifest.json", "WorkshopTab.py", "WorkshopData.py", "WorkshopJobs.py",
                             "TeamCodeCompat.py", "vendor/CustomCharLoader.py"):
                    archive.writestr("ok_team_workshop/" + name, (ROOT / name).read_bytes())
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
            sums = sandbox / "SHA256SUMS.txt"
            sums.write_text(digest + "  candidate.zip\n")
            script = sandbox / "check.ps1"
            # Fixed script, with paths passed as structured argv; no shell interpolation.
            script.write_text(r'''
param($Repo, $Sandbox, $Python)
$ErrorActionPreference = 'Stop'
$hostRoot = Join-Path $Sandbox 'working'
function Get-CimInstance { @() }
$wrong = Join-Path $Sandbox 'unrelated'
New-Item -ItemType Directory -Path (Join-Path $wrong 'ok_import/ok_team_workshop') -Force | Out-Null
$sentinel = Join-Path $wrong 'ok_import/ok_team_workshop/keep.txt'
Set-Content -LiteralPath $sentinel -Value 'keep'
$rejected = $false
try {
    & (Join-Path $Repo 'scripts/Install-LocalCandidate.ps1') -WorkingRoot $wrong `
        -CandidateZip (Join-Path $Sandbox 'candidate.zip') -SumsFile (Join-Path $Sandbox 'SHA256SUMS.txt') `
        -BackupRoot (Join-Path $Sandbox 'wrong-backup')
} catch {
    if ($_.Exception.Message -notlike '*Unrecognized OK-WW*') { throw }
    $rejected = $true
}
if (-not $rejected -or (Test-Path (Join-Path $Sandbox 'wrong-backup')) -or
    (Get-Content $sentinel) -ne 'keep') { throw 'Wrong target modified' }
& (Join-Path $Repo 'scripts/Install-LocalCandidate.ps1') -WorkingRoot $hostRoot `
  -CandidateZip (Join-Path $Sandbox 'candidate.zip') -SumsFile (Join-Path $Sandbox 'SHA256SUMS.txt') `
  -BackupRoot (Join-Path $Sandbox 'backups')
if (-not (Test-Path (Join-Path $hostRoot 'ok_import/ok_team_workshop/WorkshopJobs.py'))) { throw 'Not installed' }
$snapshot = Join-Path $Sandbox '離線鏡像'
New-Item -ItemType Directory -Path $snapshot | Out-Null
'{"teams":[]}' | Set-Content -LiteralPath (Join-Path $snapshot 'teams.json')
& (Join-Path $Repo 'scripts/Import-OfflineSnapshot.ps1') -WorkingRoot $hostRoot -SnapshotDirectory $snapshot `
    -Python $Python -CacheDirectory (Join-Path $Sandbox '快取')
if (@(Get-ChildItem (Join-Path $Sandbox '快取') -File -Filter '*.json').Count -ne 1) { throw 'Snapshot not cached' }
$backup = (Get-ChildItem (Join-Path $Sandbox 'backups') -Directory | Select-Object -First 1).FullName
& (Join-Path $Repo 'scripts/Restore-OriginalPlugin.ps1') -WorkingRoot $hostRoot -BackupDirectory $backup
if ((Get-Content (Join-Path $hostRoot 'ok_import/ok_team_workshop/original.txt') -Raw) -ne 'original plugin') { throw 'Original not restored' }
if ((Get-Content (Join-Path $hostRoot 'configs/custom_teams/team.py') -Raw) -ne '# preserved user code') { throw 'User code changed' }
function Move-Item {
    param([string]$LiteralPath, [string]$Destination)
    if ($LiteralPath -like '*staging*ok_team_workshop') { throw 'simulated candidate move failure' }
    Microsoft.PowerShell.Management\Move-Item -LiteralPath $LiteralPath -Destination $Destination
}
$failed = $false
try {
    & (Join-Path $Repo 'scripts/Install-LocalCandidate.ps1') -WorkingRoot $hostRoot `
      -CandidateZip (Join-Path $Sandbox 'candidate.zip') -SumsFile (Join-Path $Sandbox 'SHA256SUMS.txt') `
      -BackupRoot (Join-Path $Sandbox 'failure-backups')
} catch {
    if ($_.Exception.Message -notlike '*simulated candidate move failure*') { throw }
    $failed = $true
}
if (-not $failed -or (Get-Content (Join-Path $hostRoot 'ok_import/ok_team_workshop/original.txt') -Raw) -ne 'original plugin') {
    throw 'Automatic rollback failed'
}
. (Join-Path $Repo 'scripts/LocalCandidate.Common.ps1')
function Get-CimInstance { @([pscustomobject]@{ Name='ok-ww.exe'; ExecutablePath=''; CommandLine='' }) }
$blocked = $false
try { Assert-WorkshopHostClosed $hostRoot } catch { $blocked = $true }
if (-not $blocked) { throw 'Running-host guard failed' }
Write-Output 'Fixture install, restore, preservation and running-host guard PASS'
''', encoding="utf-8")
            result = subprocess.run([shutil.which("pwsh"), "-NoProfile", "-File", str(script),
                                     str(ROOT), str(sandbox), sys.executable], capture_output=True, text=True, timeout=20)
            # Do not publish the fixture's machine-specific paths in CI summaries.
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("guard PASS", result.stdout)
            self.assertEqual((user / "team.py").read_bytes(), b"# preserved user code")


if __name__ == "__main__":
    unittest.main(verbosity=2)
