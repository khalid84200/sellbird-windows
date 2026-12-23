# Build an unsigned TEST or Store candidate from a clean PyInstaller dist folder.
# Compatible with PowerShell 7+ (recommended) and Windows PowerShell 5.1.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$DistDir,
    [Parameter(Mandatory)][string]$OutputDir,
    [string]$CollectToc = '',
    [ValidateSet('Test', 'Store')][string]$Mode = 'Test',
    [string]$PackageName = '',
    [string]$Publisher = '',
    [string]$PublisherDisplayName = '',
    [string]$DisplayName = '',
    [string]$PreviousMsixVersion = '',
    [string]$MakeAppxPath = '',
    [string]$PythonPath = ''
)

$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Builder = Join-Path $RepoRoot 'packaging\msix\msix_builder.py'
if (-not $CollectToc) {
    $CollectToc = Join-Path $RepoRoot 'build\msix-work\sellbird\COLLECT-00.toc'
}

function Get-VerifiedSdkTool([string]$Path, [string]$ExpectedName) {
    $item = Get-Item -LiteralPath $Path
    $sig = Get-AuthenticodeSignature -LiteralPath $item.FullName
    if ($item.Name -ine $ExpectedName -or $item.VersionInfo.OriginalFilename -ine $ExpectedName -or
        $item.VersionInfo.CompanyName -ne 'Microsoft Corporation' -or !$item.VersionInfo.FileVersion -or
        $sig.Status -ne 'Valid' -or !$sig.SignerCertificate -or
        $sig.SignerCertificate.GetNameInfo('SimpleName', $false) -ne 'Microsoft Corporation') {
        throw "Untrusted Windows SDK tool: $ExpectedName ($($sig.Status))."
    }
    return $item.FullName
}

if (-not $PythonPath) {
    $venvPy = Join-Path $RepoRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPy) {
        $PythonPath = $venvPy
    } else {
        $PythonPath = 'python'
    }
}

$env:PYTHONPATH = $RepoRoot
$env:PYTHONDONTWRITEBYTECODE = '1'

$prepareArgs = @(
    '-B', $Builder, 'prepare',
    '--dist-dir', $DistDir,
    '--output-dir', $OutputDir,
    '--collect-toc', $CollectToc,
    '--mode', $Mode.ToLowerInvariant(),
    '--check-exe-version'
)
if ($PackageName) { $prepareArgs += @('--package-name', $PackageName) }
if ($Publisher) { $prepareArgs += @('--publisher', $Publisher) }
if ($PublisherDisplayName) { $prepareArgs += @('--publisher-display-name', $PublisherDisplayName) }
if ($DisplayName) { $prepareArgs += @('--display-name', $DisplayName) }
if ($PreviousMsixVersion) { $prepareArgs += @('--previous-msix-version', $PreviousMsixVersion) }

Write-Host '[1/4] Preparing clean MSIX staging, icons, and manifest...'
$prepRaw = & $PythonPath @prepareArgs
if ($LASTEXITCODE -ne 0) {
    throw "MSIX preparation failed (exit $LASTEXITCODE)."
}
$prep = Get-Content -LiteralPath (Join-Path $OutputDir 'prepare-report.json') -Raw -Encoding UTF8 | ConvertFrom-Json

Write-Host '[2/4] Inspecting binary versions and Authenticode signatures...'
$appDir = [string]$prep.app_dir
$sigMap = @{}
$binaryExts = @('.exe', '.dll', '.pyd', '.so', '.node')
Get-ChildItem -LiteralPath $appDir -Recurse -File -Force | Where-Object { $binaryExts -contains $_.Extension.ToLowerInvariant() } | ForEach-Object {
    $rel = $_.FullName.Substring($appDir.Length).TrimStart('\', '/').Replace('\', '/')
    $sig = Get-AuthenticodeSignature -LiteralPath $_.FullName
    $fileVer = ''
    try { $fileVer = [string]$_.VersionInfo.FileVersion } catch { $fileVer = '' }
    $signer = ''
    if ($sig.SignerCertificate) { $signer = [string]$sig.SignerCertificate.Subject }
    $sigMap[$rel] = @{
        status = [string]$sig.Status
        signer = $signer
        file_version = $fileVer.Trim()
    }
}
$sigJsonPath = Join-Path $OutputDir 'signatures.json'
$sigMap | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $sigJsonPath -Encoding UTF8

$invJson = Join-Path $OutputDir 'component-inventory.json'
$invCsv = Join-Path $OutputDir 'component-inventory.csv'
& $PythonPath -B $Builder inventory --app-dir $appDir --out-json $invJson --out-csv $invCsv --signatures-json $sigJsonPath | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Component inventory failed (exit $LASTEXITCODE)."
}

# Locate MakeAppx (never bypass validation with /nv)
$resolvedMakeAppx = $MakeAppxPath
if (-not $resolvedMakeAppx) {
    $cmd = Get-Command makeappx.exe -ErrorAction SilentlyContinue
    if ($cmd) { $resolvedMakeAppx = $cmd.Source }
}
if (-not $resolvedMakeAppx) {
    $kitsRoot = 'C:\Program Files (x86)\Windows Kits\10\bin'
    if (Test-Path -LiteralPath $kitsRoot) {
        $found = Get-ChildItem -LiteralPath $kitsRoot -Recurse -Filter 'makeappx.exe' -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match '\\x64\\makeappx\.exe$' } |
            Sort-Object FullName -Descending | Select-Object -First 1
        if ($found) { $resolvedMakeAppx = $found.FullName }
    }
}

$msixPath = Join-Path $OutputDir ([string]$prep.package_filename)
$stagingDir = [string]$prep.staging_dir
if (-not $resolvedMakeAppx -or -not (Test-Path -LiteralPath $resolvedMakeAppx)) {
    Write-Warning "MakeAppx was not found. Staging, icons, manifest, and inventory are ready in: $OutputDir"
    Write-Host "Rerun with MakeAppx and MakePri from the same SDK and a new output directory."
    throw 'MakeAppx.exe not available; MSIX archive was not created.'
}

$resolvedMakeAppx = Get-VerifiedSdkTool $resolvedMakeAppx 'makeappx.exe'
$makePri = Get-VerifiedSdkTool (Join-Path (Split-Path $resolvedMakeAppx -Parent) 'makepri.exe') 'makepri.exe'
$priFile = Join-Path $stagingDir 'resources.pri'
$priDump = Join-Path $OutputDir 'resources.xml'
$packageResources = Join-Path $RepoRoot 'packaging\msix'
& $makePri new /pr (Join-Path $packageResources 'resources') /cf (Join-Path $packageResources 'priconfig.xml') /in $prep.manifest.package_name /of $priFile | Out-Null
if ($LASTEXITCODE -ne 0) { throw "MakePri new failed (exit $LASTEXITCODE)." }
& $makePri dump /if $priFile /of $priDump | Out-Null
if ($LASTEXITCODE -ne 0) { throw "MakePri dump failed (exit $LASTEXITCODE)." }
[xml]$resources = Get-Content -LiteralPath $priDump -Raw -Encoding UTF8
$map = $resources.PriInfo.ResourceMap
if ($map.name -cne $prep.manifest.package_name) { throw 'Unexpected resource map identity.' }
foreach ($lang in @('fr-FR','en-US')) {
    $candidate = $map.SelectSingleNode("ResourceMapSubtree[@name='Resources']/NamedResource[@name='AppDescription']/Candidate[@qualifiers='Language-$lang']/Value")
    if (!$candidate -or !$candidate.InnerText.Trim()) { throw "Missing app description for $lang." }
}
$toolSig = Get-AuthenticodeSignature -LiteralPath $resolvedMakeAppx
$toolVer = [string](Get-Item -LiteralPath $resolvedMakeAppx).VersionInfo.FileVersion
Write-Host "[3/4] Packing MSIX with MakeAppx ($toolVer, signature: $($toolSig.Status))..."
& $resolvedMakeAppx pack /d $stagingDir /p $msixPath
if ($LASTEXITCODE -ne 0) {
    throw "MakeAppx pack failed (exit $LASTEXITCODE)."
}

Write-Host '[4/4] Unpacking and verifying SHA-256 integrity...'
$unpackedDir = Join-Path $OutputDir 'unpacked'
& $resolvedMakeAppx unpack /p $msixPath /d $unpackedDir
if ($LASTEXITCODE -ne 0) {
    throw "MakeAppx unpack failed (exit $LASTEXITCODE)."
}

$verifyJson = Join-Path $OutputDir 'unpack-verification.json'
& $PythonPath -B $Builder verify-unpack --staging-dir $stagingDir --unpacked-dir $unpackedDir --out-json $verifyJson | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Unpacked MSIX verification failed (exit $LASTEXITCODE)."
}

$msixHash = (Get-FileHash -LiteralPath $msixPath -Algorithm SHA256).Hash.ToLowerInvariant()
$msixSize = (Get-Item -LiteralPath $msixPath).Length
$buildReport = [ordered]@{
    mode = $Mode
    product_version = [string]$prep.product_version
    msix_version = [string]$prep.msix_version
    msix_path = $msixPath
    msix_size_bytes = $msixSize
    msix_sha256 = $msixHash
    signed = $false
    makepri_version = (Get-Item -LiteralPath $makePri).VersionInfo.FileVersion
    resources_sha256 = (Get-FileHash -LiteralPath $priFile).Hash.ToLowerInvariant()
    collect_sha256 = $prep.collect_sha256
    skipped_upstream_tests = $prep.skipped_upstream_tests
    makeappx_path = $resolvedMakeAppx
    makeappx_version = $toolVer
    makeappx_signature_status = [string]$toolSig.Status
    makeappx_signer = if ($toolSig.SignerCertificate) { [string]$toolSig.SignerCertificate.Subject } else { '' }
}
$reportPath = Join-Path $OutputDir 'build-report.json'
$buildReport | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $reportPath -Encoding UTF8

Write-Host "MSIX ready (unsigned): $msixPath" -ForegroundColor Green
Write-Host "SHA-256: $msixHash ($msixSize bytes)"
