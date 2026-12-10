# Agenda a rodada do PC (lojas que bloqueiam o GitHub) de hora em hora, das 7h às 0h.
# Uso (PowerShell, uma vez):  powershell -ExecutionPolicy Bypass -File scripts\agendar_pc.ps1
# Remover:                    Unregister-ScheduledTask -TaskName "Monitor de precos (PC)" -Confirm:$false
$raiz = Split-Path -Parent $PSScriptRoot
$py = Join-Path $raiz ".venv\Scripts\python.exe"
$acao = New-ScheduledTaskAction -Execute $py -Argument "-m monitor --pc" -WorkingDirectory $raiz
$gatilho = New-ScheduledTaskTrigger -Daily -At 7:00am
$gatilho.Repetition = (New-ScheduledTaskTrigger -Once -At 7:00am -RepetitionInterval (New-TimeSpan -Hours 1) `
    -RepetitionDuration (New-TimeSpan -Hours 17)).Repetition
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName "Monitor de precos (PC)" -Action $acao -Trigger $gatilho -Settings $config `
    -Description "Consulta as lojas que bloqueiam o GitHub e avisa no Telegram" -Force | Out-Null
Write-Host "Tarefa criada: roda de hora em hora, 7h as 0h, com o PC ligado."
