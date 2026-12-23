# Build Lodége Prospection Windows Installer (.exe) using PyInstaller + Inno Setup
param(
    [switch]$SkipPyInstaller
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    if (-not $SkipPyInstaller -or -not (Test-Path "$RepoRoot\dist\Sellbird\Lodége Prospection.exe")) {
        Write-Host "Building Lodége Prospection.exe with PyInstaller..." -ForegroundColor Cyan
        & (Join-Path $PSScriptRoot "build_windows_exe.ps1")
    } else {
        $manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot "windows_codex_assets.json") -Raw | ConvertFrom-Json
        foreach ($entry in $manifest.PSObject.Properties) {
            $asset = Join-Path "$RepoRoot\dist\Sellbird\_internal\sellbird\vendor" $entry.Name
            if (-not (Test-Path -LiteralPath $asset -PathType Leaf) -or
                (Get-FileHash -LiteralPath $asset -Algorithm SHA256).Hash -ine $entry.Value.sha256) {
                throw "Bundled Codex asset missing or outdated: $($entry.Name). Rebuild without -SkipPyInstaller."
            }
        }
    }

    $isccCandidates = @(
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $iscc) {
        $cmd = Get-Command iscc -ErrorAction SilentlyContinue
        if ($cmd) { $iscc = $cmd.Source }
    }
    if (-not $iscc) {
        throw "Inno Setup 6 (ISCC.exe) not found. Install it with: winget install JRSoftware.InnoSetup"
    }

    Write-Host "Compiling Windows installer with Inno Setup..." -ForegroundColor Cyan
    & $iscc "$RepoRoot\installer\sellbird.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup compilation failed with exit code $LASTEXITCODE"
    }

    Write-Host ""
    Write-Host "Installer ready in: $RepoRoot\installer\output\" -ForegroundColor Green
} finally {
    Pop-Location
}
