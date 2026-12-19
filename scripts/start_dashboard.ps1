<#
.SYNOPSIS
Avvia la dashboard interattiva locale Streamlit per Finance Tracker.
#>

$ProjectDir = (Get-Item $PSScriptRoot).Parent.FullName
$DashboardScript = Join-Path $ProjectDir "dashboard.py"

Write-Host "Avvio Finance Tracker Dashboard su http://localhost:8501..." -ForegroundColor Cyan
streamlit run "$DashboardScript"
