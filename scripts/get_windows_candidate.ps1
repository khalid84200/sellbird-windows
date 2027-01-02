param(
    [Parameter(Mandatory)][ValidatePattern('^[1-9][0-9]*$')][string]$RunId,
    [Parameter(Mandatory)][string]$Directory
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$repo = 'khalid84200/lodege-prospection'
$sha = '^[0-9a-f]{40}$'
$digest = '^[0-9a-f]{64}$'
$run = gh api "repos/$repo/actions/runs/$RunId" | ConvertFrom-Json
if ($run.path -ne '.github/workflows/build-windows.yml' -or $run.event -ne 'workflow_dispatch' -or
    $run.conclusion -ne 'success' -or $run.head_branch -ne 'main' -or
    $run.head_repository.full_name -ne $repo -or $run.head_sha -notmatch $sha) {
    throw 'The selected run is not a successful Lodége Prospection Windows build from main.'
}

$artifacts = gh api "repos/$repo/actions/runs/$RunId/artifacts" | ConvertFrom-Json
$available = @($artifacts.artifacts | Where-Object {
    -not $_.expired -and $_.name -match '^Lodege-Prospection-Windows-\d+\.\d+\.\d+-[0-9a-f]{12}$'
})
if ($available.Count -ne 1) { throw 'Expected one qualified Windows Setup artifact.' }
gh run download $RunId --repo $repo --name $available[0].name --dir $Directory

$report = Get-Content -Raw -LiteralPath (Join-Path $Directory 'build.json') | ConvertFrom-Json
$version = $report.product_version
if ($version -notmatch '^\d+\.\d+\.\d+$' -or $report.tag -ne "v$version-windows" -or
    $report.setup -ne "Lodege-Prospection-Setup-$version.exe" -or $report.sha256 -notmatch $digest -or
    $report.windows_commit -notmatch $sha -or $report.upstream_commit -notmatch $sha -or
    $report.build_workflow_commit -ne $run.head_sha -or
    $report.workflow_run -ne "https://github.com/$repo/actions/runs/$RunId/attempts/$($run.run_attempt)" -or
    $available[0].name -ne "Lodege-Prospection-Windows-$version-$($report.windows_commit.Substring(0,12))") {
    throw 'The build report, successful workflow run and artifact disagree.'
}
if ($report.qualification.clean_install -ne 'passed' -or $report.qualification.upgrade_install -ne 'passed' -or
    $report.qualification.profile_draft_rules_gemini_count_and_backup -ne 'passed') {
    throw 'The build is missing a passing clean-install and upgrade recipe.'
}
$officialHistory = @(git rev-list --first-parent HEAD)
if ($report.windows_commit -notin $officialHistory) { throw 'The Setup commit is not on main.' }
git merge-base --is-ancestor $report.upstream_commit $report.windows_commit

$setup = Get-Item -LiteralPath (Join-Path $Directory $report.setup)
if ($setup.Length -ne $report.size -or $setup.VersionInfo.ProductVersion.Trim() -ne $version -or
    (Get-FileHash -LiteralPath $setup.FullName).Hash -ine $report.sha256) {
    throw 'The verified installer differs from the build manifest.'
}

"artifact=$Directory" >> $env:GITHUB_OUTPUT
"setup=$($setup.FullName)" >> $env:GITHUB_OUTPUT
"sha256=$($report.sha256)" >> $env:GITHUB_OUTPUT
