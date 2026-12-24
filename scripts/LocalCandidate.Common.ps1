#Requires -Version 7.0
$ErrorActionPreference = 'Stop'

function Assert-WorkshopTarget([string]$WorkingRoot) {
    foreach ($marker in @('config.py', 'src/char/CharFactory.py', 'ok/ui/qt/kit/dialogs.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $WorkingRoot $marker) -PathType Leaf)) {
            throw 'Unrecognized OK-WW working directory'
        }
    }
    foreach ($path in @($WorkingRoot, (Join-Path $WorkingRoot 'ok_import'), (Join-Path $WorkingRoot 'ok_import/ok_team_workshop'))) {
        if (Test-Path -LiteralPath $path) {
            $item = Get-Item -LiteralPath $path -Force
            if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Unsafe OK-WW plugin directory'
            }
        }
    }
    $plugin = Join-Path $WorkingRoot 'ok_import/ok_team_workshop'
    if (Test-Path -LiteralPath $plugin) {
        $manifest = Get-Content -LiteralPath (Join-Path $plugin 'manifest.json') -Raw | ConvertFrom-Json
        if ($manifest.file_name -cne 'ok_team_workshop') { throw 'Unexpected installed plugin identity' }
    }
}

function Assert-WorkshopHostClosed([string]$WorkingRoot) {
    $appRoot = Split-Path ([IO.Path]::GetFullPath($WorkingRoot))
    $records = @(Get-CimInstance Win32_Process -ErrorAction Stop)
    foreach ($record in $records) {
        $name = [string]$record.Name
        if ($name -match '^ok[-_]?ww(?:\.exe)?$' -or
            ($name -match '^pythonw?(?:\.exe)?$' -and (
                ([string]$record.ExecutablePath).StartsWith($appRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
                ([string]$record.CommandLine).Contains($appRoot, [StringComparison]::OrdinalIgnoreCase) -or
                (-not $record.ExecutablePath -and -not $record.CommandLine)))) {
            throw 'OK-WW may still be running. Exit it completely before installing or restoring.'
        }
    }
}

function Get-WorkshopInventory([string]$Directory) {
    $root = [IO.Path]::GetFullPath($Directory).TrimEnd('\', '/')
    $result = @{}
    if (Test-Path -LiteralPath $root) {
        foreach ($file in Get-ChildItem -LiteralPath $root -Recurse -File -Force) {
            if ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse points are unsupported' }
            $relative = [IO.Path]::GetRelativePath($root, $file.FullName)
            $result[$relative] = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        }
        if (@(Get-ChildItem -LiteralPath $root -Recurse -Directory -Force |
            Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count) {
            throw 'Reparse points are unsupported'
        }
    }
    return $result
}

function Assert-WorkshopInventory([string]$Directory, $Expected) {
    $actual = Get-WorkshopInventory $Directory
    if ($actual.Count -ne $Expected.Count) { throw 'Backup inventory file count mismatch' }
    foreach ($name in $Expected.Keys) {
        if ($actual[$name] -ne $Expected[$name]) { throw "Backup hash mismatch: $name" }
    }
}

function Get-WorkshopCandidateHash([string]$CandidateZip, [string]$SumsFile) {
    $name = [IO.Path]::GetFileName($CandidateZip)
    $checksumLines = @(Get-Content -LiteralPath $SumsFile | Where-Object {
        $_ -match '^([a-fA-F0-9]{64})\s+\*?(.+)$' -and $Matches[2] -eq $name
    })
    if ($checksumLines.Count -ne 1) { throw 'Exactly one candidate checksum is required' }
    $expected = $checksumLines[0].Substring(0, 64)
    $actual = (Get-FileHash -LiteralPath $CandidateZip -Algorithm SHA256).Hash
    if ($actual -ne $expected) { throw 'Candidate SHA-256 mismatch' }
    return $actual
}

function Expand-WorkshopCandidate([string]$CandidateZip, [string]$Destination) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $root = [IO.Path]::GetFullPath($Destination).TrimEnd('\', '/')
    $archive = [IO.Compression.ZipFile]::OpenRead($CandidateZip)
    try {
        $total = 0L
        if ($archive.Entries.Count -gt 1000) { throw 'Too many candidate entries' }
        foreach ($entry in $archive.Entries) {
            $name = $entry.FullName
            if ($name -notlike 'ok_team_workshop/*' -or $name.Contains('\') -or $name.Contains(':') -or
                @($name.Split('/') | Where-Object { $_ -in @('.', '..') }).Count -or
                (($entry.ExternalAttributes -shr 16) -band 0xF000) -eq 0xA000) { throw 'Unsafe candidate archive path' }
            $total += $entry.Length
            if ($entry.Length -gt 20MB -or $total -gt 100MB) { throw 'Candidate archive exceeds size limit' }
            $path = [IO.Path]::GetFullPath((Join-Path $root $name))
            if (-not $path.StartsWith($root + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
                throw 'Candidate path escapes staging directory'
            }
            if ($name.EndsWith('/')) { continue }
            New-Item -ItemType Directory -Path (Split-Path $path) -Force | Out-Null
            # CreateNew rejects duplicate entries and never overwrites old artifacts.
            $output = [IO.File]::Open($path, [IO.FileMode]::CreateNew)
            $inputStream = $entry.Open()
            try { $inputStream.CopyTo($output) } finally { $inputStream.Dispose(); $output.Dispose() }
        }
    } finally { $archive.Dispose() }
    $plugin = Join-Path $root 'ok_team_workshop'
    $manifest = Get-Content -LiteralPath (Join-Path $plugin 'manifest.json') -Raw | ConvertFrom-Json
    if ($manifest.file_name -ne 'ok_team_workshop') { throw 'Unexpected plugin identity' }
    foreach ($required in @('WorkshopTab.py', 'WorkshopData.py', 'WorkshopJobs.py', 'TeamCodeCompat.py', 'vendor/CustomCharLoader.py')) {
        if (-not (Test-Path -LiteralPath (Join-Path $plugin $required) -PathType Leaf)) { throw "Missing module: $required" }
    }
    return $plugin
}
