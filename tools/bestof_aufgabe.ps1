<#
Nutzung: tools\bestof_aufgabe.ps1 an | aus

an   legt die geplante Windows-Aufgabe "streamer-clips Best-of" an (taeglich 14:00 Uhr)
aus  entfernt sie wieder

Die Aufgabe startet tools\bestof_start.ps1, das die Python-Umgebung des Hauptordners mit
"-m clips.bestof_lauf" im Repo-Ordner startet, in dem dieses Skript liegt, und den Exitcode
durchreicht. Das Log (UTF-8) schreibt Python nach %LOCALAPPDATA%\streamer-clips\logs\bestof-<datum>.log.
Sie laeuft nur bei angemeldetem Benutzer und holt einen verpassten Start nach (StartWhenAvailable).
Schluessel stehen in der .env des Projekts (oder per STREAMER_CLIPS_ENV); hier kommt keiner vor.
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("an", "aus")]
    [string]$Modus
)

$ErrorActionPreference = "Stop"
$Name = "streamer-clips Best-of"
$Projekt = Split-Path $PSScriptRoot -Parent
$Python = "C:\Users\gunna\projects\streamer-clips\.venv\Scripts\python.exe"
$Logs = Join-Path $env:LOCALAPPDATA "streamer-clips\logs"

if ($Modus -eq "aus") {
    if (Get-ScheduledTask -TaskName $Name -ErrorAction SilentlyContinue) {
        Unregister-ScheduledTask -TaskName $Name -Confirm:$false
        Write-Host "Aufgabe '$Name' entfernt."
    } else {
        Write-Host "Aufgabe '$Name' war nicht angelegt."
    }
    return
}

if (-not (Test-Path $Python)) { throw "Python-Umgebung fehlt: $Python" }
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

# bestof_start.ps1 startet Python versteckt, Python schreibt das Log selbst, der Exitcode wird durchgereicht.
$Start = Join-Path $PSScriptRoot "bestof_start.ps1"
$Aktion = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument ("-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$Start`" " +
        "-Python `"$Python`" -Projekt `"$Projekt`" -Logs `"$Logs`"") `
    -WorkingDirectory $Projekt
$Ausloeser = New-ScheduledTaskTrigger -Daily -At "14:00"
$Einstellungen = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$Prinzipal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $Name -Action $Aktion -Trigger $Ausloeser -Settings $Einstellungen `
    -Principal $Prinzipal -Force | Out-Null
Write-Host "Aufgabe '$Name' angelegt (taeglich 14:00, Projekt: $Projekt, Logs: $Logs)."
