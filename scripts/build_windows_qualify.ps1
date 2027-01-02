param(
    [Parameter(Mandatory)][string]$Candidate,
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][string]$WorkDirectory
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'Installer qualification requires a disposable GitHub Actions Windows runner.'
}

$repo = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repo '.venv/Scripts/python.exe'
$fixture = Join-Path $PSScriptRoot 'build_windows_profile_fixture.py'
$productKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F3D9E2A-6C4B-4D1E-9B8A-2E7F4A1C5D3E}_is1'
$flags = @(
    '/CURRENTUSER', '/SP-', '/LANG=french', '/VERYSILENT', '/SUPPRESSMSGBOXES',
    '/NORESTART', '/CLOSEAPPLICATIONS', '/NORESTARTAPPLICATIONS', '/NOFORCECLOSEAPPLICATIONS'
)
$appDigest = (Get-FileHash -LiteralPath (Join-Path $repo 'dist/Sellbird/Lodége Prospection.exe')).Hash
$vendorManifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'windows_codex_assets.json') -Raw |
    ConvertFrom-Json -AsHashtable

function Invoke-Installer(
    [string]$Path,
    [string]$Log,
    [string]$Destination
) {
    $arguments = $flags + @('/LOG="' + (Join-Path $WorkDirectory $Log) + '"')
    if ($Destination) {
        $arguments += '/DIR="' + $Destination + '"'
    }
    $result = Start-Process -FilePath $Path -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if ($result.ExitCode -ne 0) {
        throw "Setup failed with exit code $($result.ExitCode). See $Log."
    }
}

function Get-InstalledApp([string]$ExpectedVersion, [string]$ExpectedDirectory) {
    $record = Get-ItemProperty -LiteralPath $productKey
    if ($record.DisplayVersion -ne $ExpectedVersion -or $record.InstallLocation.TrimEnd('\') -ine $ExpectedDirectory) {
        throw "The installation registration does not match $ExpectedVersion at $ExpectedDirectory."
    }
    $fileName = if ($ExpectedVersion -eq $Version) { 'Lodége Prospection.exe' } else { 'Sellbird.exe' }
    $app = Join-Path $ExpectedDirectory $fileName
    if ($ExpectedVersion -eq $Version) {
        if ((Get-FileHash -LiteralPath $app).Hash -ine $appDigest) {
            throw 'The installed executable differs from the compiled Lodége Prospection.exe.'
        }
        $info = (Get-Item -LiteralPath $app).VersionInfo
        if ($info.ProductName -ne 'Lodége Prospection' -or $info.ProductVersion -ne $Version) {
            throw 'Installed executable identity mismatch.'
        }
        foreach ($name in $vendorManifest.Keys) {
            $installed = Join-Path $ExpectedDirectory "_internal/sellbird/vendor/$name"
            if ((Get-FileHash -LiteralPath $installed).Hash -ine $vendorManifest[$name].sha256) {
                throw "Installed Codex asset checksum mismatch: $name."
            }
        }
    }
    return $app
}

function Test-InstalledDashboard([string]$App, [switch]$CheckCandidate, [switch]$CheckDraft) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    try {
        $port = $listener.LocalEndpoint.Port
    } finally {
        $listener.Stop()
    }
    $base = "http://127.0.0.1:$port"
    $start = @{
        FilePath = $App; WorkingDirectory = $WorkDirectory
        ArgumentList = @('dashboard', '--host', '127.0.0.1', '--port', "$port")
        WindowStyle = 'Hidden'; PassThru = $true
    }
    $process = Start-Process @start
    try {
        $ready = $false
        for ($i = 0; $i -lt 30 -and -not $process.HasExited; $i++) {
            try {
                $null = Invoke-RestMethod "$base/api/instance" -TimeoutSec 2
                $ready = $true
                break
            } catch {
                Start-Sleep -Milliseconds 250
            }
        }
        if (-not $ready) {
            throw 'The installed dashboard did not start.'
        }
        $token = [IO.File]::ReadAllText((Join-Path $env:SELLBIRD_HOME 'data/dashboard-token')).Trim()
        $headers = @{ Authorization = "Bearer $token"; Origin = $base }
        $outbox = Invoke-RestMethod "$base/api/outbox" -Headers $headers -TimeoutSec 15
        if (-not $outbox.PSObject.Properties['pending']) {
            $diagnostic = $outbox | ConvertTo-Json -Compress -Depth 3
            throw "The installed dashboard could not open the outbox: $diagnostic"
        }
        if ($CheckDraft -and 'windows-setup-draft' -notin @($outbox.pending | ForEach-Object id)) {
            throw 'The migrated draft is missing from the installed dashboard.'
        }
        if ($CheckCandidate) {
            $settings = Invoke-RestMethod "$base/api/settings" -Headers $headers -TimeoutSec 15
            $page = Invoke-WebRequest "$base/" -TimeoutSec 15
            if (-not $settings.codex_login_available -or $page.Content -notmatch 'windows-update-install') {
                throw 'The installed dashboard is missing the Windows AI setup or update UI.'
            }
            $request = @{ Headers = $headers; Method = 'Post'; ContentType = 'application/json'; Body = '{}'; TimeoutSec = 20 }
            $codex = Invoke-RestMethod "$base/api/settings/test-codex" @request
            if ($codex.success -or $codex.kind -ne 'auth') {
                throw 'The installed dashboard did not reject the synthetic Codex login.'
            }
            $gemini = Invoke-RestMethod "$base/api/settings/test-gemini" @request
            if ($gemini.success -or $gemini.kind -ne 'missing') {
                throw 'The installed dashboard did not handle an unconfigured Gemini provider.'
            }
        }
    } finally {
        if (-not $process.HasExited) {
            Stop-Process -InputObject $process
            $process.WaitForExit()
        }
    }
}

if (Test-Path -LiteralPath $productKey) {
    throw 'A Sellbird installation is already registered on this runner.'
}

# The pilot always starts from the public installer that last shipped schema v24.
$baselineVersion = '0.5.7'
$baselineName = "Sellbird-Setup-$baselineVersion.exe"
$baselineDigest = 'a392e4aafcd29d857e843d959d9573d66747691633ccf84f124048d6dd111b5b'
$baselineUrl = "https://github.com/khalid84200/lodege-prospection/releases/download/v$baselineVersion-windows/$baselineName"
$baseline = Join-Path $WorkDirectory $baselineName
Invoke-WebRequest -Uri $baselineUrl -OutFile $baseline -TimeoutSec 180
if ((Get-FileHash -LiteralPath $baseline).Hash -ine $baselineDigest) {
    throw 'The previous public Setup checksum differs from the pilot baseline.'
}

$env:SELLBIRD_HOME = Join-Path $WorkDirectory 'profile-fresh'
$freshDirectory = Join-Path $WorkDirectory 'install-fresh'
Invoke-Installer $Candidate 'fresh-install.log' $freshDirectory
$freshApp = Get-InstalledApp $Version $freshDirectory
& $python -B $fixture codex-login $env:SELLBIRD_HOME
if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the synthetic Codex login.' }
Test-InstalledDashboard $freshApp -CheckCandidate

$uninstallFlags = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART')
$uninstall = Start-Process -FilePath (Join-Path $freshDirectory 'unins000.exe') -ArgumentList $uninstallFlags -WindowStyle Hidden -Wait -PassThru
if ($uninstall.ExitCode -ne 0 -or (Test-Path -LiteralPath $productKey)) {
    throw 'The clean-install recipe could not unregister Sellbird for the upgrade test.'
}

$env:SELLBIRD_HOME = Join-Path $WorkDirectory 'profile-upgrade'
$upgradeDirectory = Join-Path $WorkDirectory 'install-upgrade'
Invoke-Installer $baseline 'baseline-install.log' $upgradeDirectory
Test-InstalledDashboard (Get-InstalledApp $baselineVersion $upgradeDirectory)
& $python -B $fixture seed $env:SELLBIRD_HOME
if ($LASTEXITCODE -ne 0) { throw 'Could not seed the profile created by the installed baseline.' }

# No /DIR override on upgrade: require Setup to reuse the registered location.
Invoke-Installer $Candidate 'upgrade-install.log'
Test-InstalledDashboard (Get-InstalledApp $Version $upgradeDirectory) -CheckDraft
& $python -B $fixture verify $env:SELLBIRD_HOME
if ($LASTEXITCODE -ne 0) { throw 'The migrated profile or its backup did not match the fixture.' }

Write-Output @{
    baseline_setup = $baselineName
    baseline_sha256 = $baselineDigest
    baseline_url = $baselineUrl
    clean_install = 'passed'
    upgrade_install = 'passed'
    dashboard = 'passed'
    profile_draft_rules_gemini_count_and_backup = 'passed'
    desktop_session = 'pending'
}
