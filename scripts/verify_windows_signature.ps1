#requires -Version 7.0
<#
.SYNOPSIS
Inspect a local build, or require a trusted, timestamped Authenticode signature.
.DESCRIPTION
Supply the SHA-256 of the approved leaf certificate from an independent source.
The file digest is a separate value used for desktop qualification and release.
InspectOnly reports evidence without accepting the binary for release.
#>
[CmdletBinding(DefaultParameterSetName='Verify')]
param(
    [Parameter(Mandatory)][string]$Path,
    [Parameter(Mandatory)][ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+\z')][string]$Version,
    [ValidateSet('Setup','Application')][string]$Kind = 'Setup',
    [Parameter(Mandatory, ParameterSetName='Verify')]
    [ValidatePattern('^[a-fA-F0-9]{64}\z')][string]$ExpectedSignerSha256,
    [Parameter(Mandatory, ParameterSetName='Inspect')][switch]$InspectOnly
)

$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'Windows is required for Authenticode verification.' }
$file = Get-Item -LiteralPath $Path
$expectedName = if ($Kind -eq 'Setup') { "Lodege-Prospection-Setup-$Version.exe" } else { 'Lodége Prospection.exe' }
if ($file -isnot [IO.FileInfo] -or $file.Name -cne $expectedName -or $file.LinkType) {
    throw "Expected a regular file named $expectedName."
}

# Keep the file read-only throughout metadata, hash and trust checks.
$handle = [IO.File]::Open($file.FullName, 'Open', 'Read', 'Read')
try {
    $meta = $file.VersionInfo
    if (([string]$meta.ProductName).Trim() -cne 'Lodége Prospection' -or
        ([string]$meta.CompanyName).Trim() -cne 'Lodége' -or
        ([string]$meta.ProductVersion).Trim() -cne $Version -or
        ([string]$meta.FileVersion).Trim() -cne $Version) {
        throw "Unexpected product, vendor or version in $expectedName."
    }
    $fileHash = (Get-FileHash -InputStream $handle -Algorithm SHA256).Hash
    $sig = Get-AuthenticodeSignature -LiteralPath $file.FullName
    $pin = if ($sig.SignerCertificate) {
        $sig.SignerCertificate.GetCertHashString([Security.Cryptography.HashAlgorithmName]::SHA256)
    }
    if (-not $InspectOnly) {
        if ($sig.Status -ne 'Valid' -or $sig.SignatureType -ne 'Authenticode' -or -not $pin) {
            throw "Authenticode verification failed ($($sig.Status)) for $expectedName."
        }
        if (-not $sig.TimeStamperCertificate) { throw 'Missing timestamp certificate.' }
        if ($pin -ine $ExpectedSignerSha256) { throw 'Unapproved signing certificate.' }
    }
    [pscustomobject]@{
        Mode = $PSCmdlet.ParameterSetName
        File = $file.Name
        Version = $Version
        FileSha256 = $fileHash
        Status = [string]$sig.Status
        SignatureType = [string]$sig.SignatureType
        Signer = $sig.SignerCertificate.Subject
        SignerCertificateSha256 = $pin
        TimestampAuthority = $sig.TimeStamperCertificate.Subject
        SignatureVerified = -not $InspectOnly
    }
} finally {
    $handle.Dispose()
}
