# Build Sellbird.exe (Windows Antigravity Edition)
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    & .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean sellbird.spec
    Write-Host ""
    Write-Host "Build complete! Executable: $RepoRoot\dist\Sellbird\Sellbird.exe" -ForegroundColor Green
} finally {
    Pop-Location
}
