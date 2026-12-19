<#
.SYNOPSIS
Esegue un backup cifrato on-demand con parametri identici a quelli del task pianificato.
#>

[CmdletBinding()]
param (
    [string]$SecondaryDir = "$env:OneDrive\FinanceTracker_Backups",
    [int]$RetentionDays = 14,
    [int]$KeepLast = 5,
    [string]$CredTarget = "FinanceTracker_MasterPassphrase"
)

$ProjectDir = (Get-Item $PSScriptRoot).Parent.FullName
$BackupScript = Join-Path $ProjectDir "backup.py"

Write-Host "Esecuzione manuale backup cifrato..." -ForegroundColor Cyan
python "$BackupScript" --backup --secondary "$SecondaryDir" --retention-days $RetentionDays --keep-last $KeepLast --cred-target "$CredTarget"
