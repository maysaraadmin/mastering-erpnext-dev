# ============================================================
# run-tests.ps1
# Runs the book's test suite inside the frappe_docker container.
# A thin wrapper: the work is done by run-tests.sh, so this needs
# bash on PATH (Git for Windows provides it).
#
# Usage (run from repo root in PowerShell):
#   .\environment\run-tests.ps1
#   .\environment\run-tests.ps1 -App asset_management_app
#   .\environment\run-tests.ps1 -SiteName frontend -Container frappe_docker-backend-1
# ============================================================

param(
    [string]$SiteName  = "frontend",
    [string]$Container = "frappe_docker-backend-1",
    [string]$App       = ""
)

Push-Location $PSScriptRoot
try { bash ./run-tests.sh $SiteName $Container $App }
finally { Pop-Location }
exit $LASTEXITCODE
