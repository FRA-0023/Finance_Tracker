<#
.SYNOPSIS
Registra il task pianificato in Windows Task Scheduler per l'esecuzione notturna dei backup cifrati.

.DESCRIPTION
Configura un job in Windows Task Scheduler per eseguire backup.py ad orario prestabilito.
La passphrase viene risolta in modo sicuro da Windows Credential Manager, garantendo
zero esposizione di secret in chiaro su file di log o script.
I backup cifrati (.enc) vengono replicati nella cartella OneDrive con applicazione
delle politiche di ritenzione automatica.
#>

[CmdletBinding()]
param (
    [string]$TaskName = "FinanceTracker_NightlyBackup",
    [string]$Time = "03:00",
    [string]$SecondaryDir = "$env:OneDrive\FinanceTracker_Backups",
    [int]$RetentionDays = 14,
    [int]$KeepLast = 5,
    [string]$CredTarget = "FinanceTracker_MasterPassphrase"
)

$ErrorActionPreference = "Stop"

$ProjectDir = (Get-Item $PSScriptRoot).Parent.FullName
$PythonExe = (Get-Command python.exe).Source
$PythonDir = Split-Path $PythonExe
$PythonwExe = Join-Path $PythonDir "pythonw.exe"
$RunnerExe = if (Test-Path $PythonwExe) { $PythonwExe } else { $PythonExe }
$BackupScript = Join-Path $ProjectDir "backup.py"

if (-not (Test-Path $BackupScript)) {
    Write-Error "Script non trovato: $BackupScript"
    exit 1
}

Write-Host "Configurazione Task Scheduler per Finance Tracker..." -ForegroundColor Cyan
Write-Host "  Directory progetto: $ProjectDir"
Write-Host "  Interprete Python : $RunnerExe (modalità silente senza popup)"
Write-Host "  Destinazione Cloud: $SecondaryDir"
Write-Host "  Orario esecuzione : $Time"
Write-Host "  Politica ritenzione: Minimo $KeepLast copie, massimo $RetentionDays giorni"

# Argomenti per l'azione pianificata
$Arguments = "`"$BackupScript`" --backup --secondary `"$SecondaryDir`" --retention-days $RetentionDays --keep-last $KeepLast --cred-target `"$CredTarget`""

$Action = New-ScheduledTaskAction `
    -Execute $RunnerExe `
    -Argument $Arguments `
    -WorkingDirectory $ProjectDir

$Trigger = New-ScheduledTaskTrigger -Daily -At $Time

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

$Principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

try {
    # Unregister se gia presente per garantire aggiornamento deterministico
    if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Task preesistente rimosso per aggiornamento configurazione." -ForegroundColor Yellow
    }

    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action $Action `
        -Trigger $Trigger `
        -Settings $Settings `
        -Principal $Principal | Out-Null

    Write-Host "Task '$TaskName' registrato con successo in Windows Task Scheduler." -ForegroundColor Green
    Write-Host "Prossima esecuzione pianificata: Giornaliera alle $Time" -ForegroundColor Green
}
catch {
    Write-Error "Impossibile registrare il task pianificato: $_"
}
