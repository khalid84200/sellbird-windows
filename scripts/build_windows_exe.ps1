# Build Lodége Prospection.exe with the verified Windows Codex CLI.
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    & (Join-Path $PSScriptRoot "prepare_windows_codex.ps1")
    & .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean sellbird.spec
    if ($LASTEXITCODE -ne 0) {
        throw "Lodége Prospection compilation failed with exit code $LASTEXITCODE"
    }
    Write-Host ""
    Write-Host "Build complete! Executable: $RepoRoot\dist\Sellbird\Lodége Prospection.exe" -ForegroundColor Green
} finally {
    Pop-Location
}
