param(
    [Parameter(Mandatory)][string]$Artifact,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{64}$')][string]$DesktopSha256
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$repo = 'khalid84200/sellbird-windows'
$report = Get-Content -Raw -LiteralPath (Join-Path $Artifact 'build.json') | ConvertFrom-Json
$setup = Join-Path $Artifact $report.setup
if ($report.sha256 -ne $DesktopSha256 -or (Get-FileHash -LiteralPath $setup).Hash -ine $DesktopSha256) {
    throw 'The installer differs from the one that passed the desktop qualification.'
}
$tag = $report.tag
if ($tag -notmatch '^v\d+\.\d+\.\d+-windows$') { throw 'Invalid Windows release tag.' }

function Get-Draft {
    $match = '.[] | select(.tag_name == "' + $tag + '")'
    $response = gh api "repos/$repo/releases?per_page=100" --paginate --jq $match
    if ($response) { return ($response -join "`n" | ConvertFrom-Json) }
}

$release = Get-Draft
if (-not $release) {
    $notes = @(
        'Windows installer verified in a clean install, an upgrade from 0.5.7, and an interactive Windows session.'
        ''
        "- Windows commit: $($report.windows_commit)"
        "- Official Sellbird commit: $($report.upstream_commit)"
        "- Installer SHA-256: $DesktopSha256"
        "- Build and automated recipe: $($report.workflow_run)"
        "- Desktop qualification: https://github.com/$repo/actions/runs/$env:GITHUB_RUN_ID"
    ) -join "`n"
    $payload = @{
        tag_name = $tag
        target_commitish = $report.windows_commit
        draft = $true
        name = "Sellbird Windows $($report.product_version)"
        body = $notes
    } | ConvertTo-Json -Compress
    # Use the response immediately. A newly created draft may not yet appear in the list.
    $release = $payload | gh api --method POST "repos/$repo/releases" --input - | ConvertFrom-Json
}
if (-not $release.id -or -not $release.draft -or $release.tag_name -ne $tag -or $release.target_commitish -ne $report.windows_commit) {
    throw 'The tag is already published or the draft points to a different commit.'
}

$asset = @($release.assets | Where-Object name -eq $report.setup)
if ($asset.Count -gt 1) { throw 'Several assets have the candidate name.' }
if ($asset.Count -eq 1 -and $asset[0].state -eq 'starter' -and $asset[0].size -eq 0) {
    # A failed GitHub upload can leave a zero-byte placeholder in this draft.
    gh api --method DELETE "repos/$repo/releases/assets/$($asset[0].id)"
    $asset = @()
}
if ($asset.Count -eq 0) { gh release upload $tag $setup --repo $repo }

$release = gh api "repos/$repo/releases/$($release.id)" | ConvertFrom-Json
$verified = @($release.assets | Where-Object name -eq $report.setup)
if (-not $release.draft -or $verified.Count -ne 1 -or $verified[0].state -ne 'uploaded' -or
    $verified[0].size -ne $report.size -or $verified[0].digest -ine "sha256:$DesktopSha256") {
    throw 'GitHub did not report exactly one matching Setup in the draft.'
}
"Verified Windows release draft: $($release.html_url)" >> $env:GITHUB_STEP_SUMMARY
