$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot "windows_codex_assets.json") -Raw | ConvertFrom-Json
$Stage = (New-Item -ItemType Directory -Force -Path (Join-Path $RepoRoot "build\codex-windows")).FullName

function Test-AssetDigest([string]$File, [string]$Expected) {
    return (Test-Path -LiteralPath $File -PathType Leaf) -and
        ((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ieq $Expected)
}

foreach ($entry in $Manifest.PSObject.Properties) {
    $destination = Join-Path $Stage $entry.Name
    $asset = $entry.Value
    if (Test-AssetDigest $destination $asset.sha256) {
        continue
    }
    Write-Host "Preparing bundled Codex asset: $($entry.Name)"
    $scratch = (New-Item -ItemType Directory -Path (Join-Path $Stage ([guid]::NewGuid().ToString("N")))).FullName
    try {
        $download = Join-Path $scratch "download"
        Invoke-WebRequest -UseBasicParsing -Uri $asset.url -OutFile $download -TimeoutSec 180
        $payload = $download
        if ($asset.member) {
            if (-not (Test-AssetDigest $download $asset.archive_sha256)) {
                throw "Archive checksum mismatch: $($entry.Name)"
            }
            & tar -xzf $download -C $scratch -- $asset.member
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to extract the pinned asset: $($entry.Name)"
            }
            $payload = Join-Path $scratch $asset.member
        }
        if (-not (Test-AssetDigest $payload $asset.sha256)) {
            throw "Asset checksum mismatch: $($entry.Name)"
        }
        Move-Item -LiteralPath $payload -Destination $destination -Force
    } finally {
        $resolvedScratch = (Resolve-Path -LiteralPath $scratch).Path
        $stagePrefix = (Resolve-Path -LiteralPath $Stage).Path + [IO.Path]::DirectorySeparatorChar
        if ($resolvedScratch.StartsWith($stagePrefix, [StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $resolvedScratch -Recurse -Force
        }
    }
}
