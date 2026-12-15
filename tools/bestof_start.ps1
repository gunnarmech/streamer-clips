<#
Startet den Best-of-Lauf fuer die geplante Aufgabe und reicht dessen Exitcode durch.

Python schreibt das Log selbst (UTF-8, mit --log); PowerShell sieht von der Ausgabe nichts. So
macht PS 5.1 aus stderr-Zeilen keine NativeCommandError mehr, und die Aufgabe meldet 0, wenn der
Lauf gelang. Parameter nur fuer die Aufgabe und den Test.
#>
param(
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Projekt,
    [string]$Logs = "",
    [string[]]$Argumente = @()
)

if ($Argumente.Count -eq 0) {
    $Argumente = @("-m", "clips.bestof_lauf", "--log", ('"{0}"' -f $Logs))
}
$Prozess = Start-Process -FilePath $Python -ArgumentList $Argumente -WorkingDirectory $Projekt `
    -WindowStyle Hidden -Wait -PassThru
exit $Prozess.ExitCode
