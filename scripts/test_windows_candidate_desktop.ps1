param(
    [Parameter(Mandatory)][string]$Artifact,
    [Parameter(Mandatory)][string]$WorkDirectory
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$session = (Get-Process -Id $PID).SessionId
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_OS -ne 'Windows' -or
    -not [Environment]::UserInteractive -or $session -eq 0) {
    throw 'A disposable Windows runner with an interactive desktop session is required.'
}
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{8F3D9E2A-6C4B-4D1E-9B8A-2E7F4A1C5D3E}_is1'
if (Test-Path -LiteralPath $key) { throw 'Sellbird is already installed in this test session.' }

function Wait-InstalledWindow([string]$PreviousInstance) {
    for ($i = 0; $i -lt 45; $i++) {
        if (Test-Path -LiteralPath $instancePath) {
            try {
                $info = Get-Content -Raw -LiteralPath $instancePath | ConvertFrom-Json
                if ($info.host -ne '127.0.0.1') { throw 'Unexpected dashboard address.' }
                $process = Get-Process -Id $info.pid -ErrorAction SilentlyContinue
                if ($info.instance -ne $PreviousInstance -and $process -and
                    $process.SessionId -eq $session -and $process.Path -ieq $app -and
                    $process.MainWindowHandle -ne 0) {
                    $url = "http://127.0.0.1:$($info.port)"
                    $live = Invoke-RestMethod "$url/api/instance" -TimeoutSec 2
                    if ($live.instance -eq $info.instance) {
                        return @{ Process = $process; Instance = $info.instance; Url = $url }
                    }
                }
            } catch {
                # The dashboard may be starting or replacing its instance file.
            }
        }
        Start-Sleep -Seconds 1
    }
    throw 'The registered Sellbird did not open a native window and a live dashboard in this session.'
}

function Install-Sellbird([string]$Path, [string]$Log, [string[]]$Extra) {
    $args = $flags + @('/LOG="' + (Join-Path $WorkDirectory $Log) + '"') + $Extra
    $process = Start-Process -FilePath $Path -ArgumentList $args -WindowStyle Hidden -PassThru
    # Wait for Setup alone. The relaunched Sellbird is expected to keep running.
    if (-not $process.WaitForExit(120000)) { throw "Setup did not finish. See $Log." }
    if ($process.ExitCode -ne 0) { throw "Setup returned $($process.ExitCode). See $Log." }
}

New-Item -ItemType Directory -Path $WorkDirectory | Out-Null
$report = Get-Content -Raw -LiteralPath (Join-Path $Artifact 'build.json') | ConvertFrom-Json
$baselineName = 'Sellbird-Setup-0.5.7.exe'
$baselineUrl = "https://github.com/khalid84200/lodege-prospection/releases/download/v0.5.7-windows/$baselineName"
$baselineDigest = 'a392e4aafcd29d857e843d959d9573d66747691633ccf84f124048d6dd111b5b'
$baseline = Join-Path $WorkDirectory $baselineName
Invoke-WebRequest -Uri $baselineUrl -OutFile $baseline -TimeoutSec 180
if ((Get-FileHash -LiteralPath $baseline).Hash -ine $baselineDigest -or
    $report.qualification.baseline_sha256 -ne $baselineDigest) { throw 'Unexpected 0.5.7 baseline.' }

$env:SELLBIRD_HOME = Join-Path $WorkDirectory 'profile'
$env:PYTHONPATH = (Get-Location).Path
$instancePath = Join-Path $env:SELLBIRD_HOME 'data/dashboard.json'
$token = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$env:SELLBIRD_TEST_TOKEN = $token
python -B -c "import os; from sellbird.dashboard_auth import _publish_token; from sellbird.paths import PROJECT_ROOT; p=PROJECT_ROOT / 'data' / 'dashboard-token'; p.parent.mkdir(parents=True); _publish_token(p, os.environ['SELLBIRD_TEST_TOKEN'])"
Remove-Item Env:SELLBIRD_TEST_TOKEN
$install = Join-Path $WorkDirectory 'install'
$app = Join-Path $install 'Sellbird.exe'
$flags = @('/CURRENTUSER','/SP-','/LANG=french','/VERYSILENT','/SUPPRESSMSGBOXES',
    '/NORESTART','/RESTARTEXITCODE=3010','/NORESTARTAPPLICATIONS','/CLOSEAPPLICATIONS','/NOFORCECLOSEAPPLICATIONS')
Install-Sellbird $baseline 'desktop-baseline.log' @('/DIR="' + $install + '"')
if ((Get-ItemProperty -LiteralPath $key).DisplayVersion -ne '0.5.7') { throw 'The 0.5.7 baseline was not registered.' }

Start-Process -FilePath $app -WorkingDirectory $install
$before = Wait-InstalledWindow ''
$headers = @{ Authorization = "Bearer $token"; Origin = $before.Url }
$lockSource = Join-Path $WorkDirectory 'engine_fixture.py'
@'
import time
from sellbird.pidfile import hold_loop_lock, write_pid_file

lock = hold_loop_lock()
if lock is None:
    raise RuntimeError("Could not hold the engine fixture lock")
write_pid_file()
time.sleep(60)
'@ | Set-Content -LiteralPath $lockSource -Encoding utf8
$python = (Get-Command python.exe).Source
$engineFixture = Start-Process -FilePath $python -ArgumentList @('-B', ('"' + $lockSource + '"')) -WindowStyle Hidden -PassThru
try {
    $pidPath = Join-Path $env:SELLBIRD_HOME 'data/sellbird.pid'
    $ready = $false
    for ($i = 0; $i -lt 20 -and -not $engineFixture.HasExited; $i++) {
        if ((Test-Path -LiteralPath $pidPath) -and (Get-Content -LiteralPath $pidPath) -eq "$($engineFixture.Id)") {
            $ready = $true
            break
        }
        Start-Sleep -Milliseconds 250
    }
    if (-not $ready) { throw 'The synthetic engine did not acquire the real loop lock.' }
    $body = @{ version = $report.product_version; sha256 = $report.sha256 } | ConvertTo-Json -Compress
    $refused = Invoke-RestMethod "$($before.Url)/api/windows-update/install" -Method Post -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 15
    if ($refused.success -or $refused.message -ne 'Stop the Sellbird engine before installing the update.') {
        throw 'The installed dashboard did not refuse the update while the engine lock was held.'
    }
} finally {
    if (-not $engineFixture.HasExited) { Stop-Process -InputObject $engineFixture }
    $engineFixture.WaitForExit()
}

$candidate = Join-Path $Artifact $report.setup
if ((Get-FileHash -LiteralPath $candidate).Hash -ine $report.sha256) { throw 'The desktop candidate changed.' }
Install-Sellbird $candidate 'desktop-upgrade.log' @('/SELLBIRDUPDATE')
if (-not $before.Process.WaitForExit(10000)) { throw 'The original Sellbird window did not exit cooperatively.' }
$app = Join-Path $install 'Lodége Prospection.exe'
$after = Wait-InstalledWindow $before.Instance
$registered = Get-ItemProperty -LiteralPath $key
if ($registered.DisplayVersion -ne $report.product_version -or $registered.InstallLocation.TrimEnd('\') -ine $install -or
    (Get-FileHash -LiteralPath $app).Hash -ine $report.sellbird_exe_sha256) {
    throw 'The automatically reopened Lodége Prospection is not the verified candidate installation.'
}
if (-not $after.Process.CloseMainWindow()) { throw 'Could not close the test window.' }
@(
    "The exact Setup $($report.setup) passed an interactive Windows session (session $session)."
    "SHA-256: $($report.sha256)"
    'The installed 0.5.7 refused the update while a test process held the engine lock.'
    'Setup closed the previous window cooperatively and reopened the new installed version.'
    'The silent test completed on this hosted Windows image without an installation block.'
) >> $env:GITHUB_STEP_SUMMARY
