$ErrorActionPreference = "Stop"

# Run this script from Windows Task Scheduler.
Set-Location -Path $PSScriptRoot

Write-Host "Fetching the latest OGD mandi prices..."
& python fetch_mandi.py
if ($LASTEXITCODE -ne 0) {
    throw "The Python fetch failed (exit code $LASTEXITCODE)."
}

git add -- latest_snapshot.json
if ($LASTEXITCODE -ne 0) {
    throw "git add failed."
}

git diff --cached --quiet
$diffExitCode = $LASTEXITCODE

if ($diffExitCode -eq 0) {
    Write-Host "Snapshot is unchanged; nothing to publish."
    exit 0
}
if ($diffExitCode -ne 1) {
    throw "git diff failed (exit code $diffExitCode)."
}

git commit -m "Refresh mandi price snapshot"
if ($LASTEXITCODE -ne 0) {
    throw "git commit failed. Check your Git author name and email."
}

git push origin main
if ($LASTEXITCODE -ne 0) {
    throw "git push failed. Check your GitHub sign-in and network connection."
}

Write-Host "Snapshot published successfully."
