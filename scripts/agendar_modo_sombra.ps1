# WIN Quant Lab -- registra a tarefa agendada do modo sombra (Fase 7).
# SEM dinheiro real, SEM corretora -- so roda `python -m engine.scheduler`
# (1 ciclo de leitura/decisao/log) de segunda a sexta, 18h30.
# Ver docs/fase7_scheduler_2026-11-29.md para kill switch e detalhes.

# pythonw.exe (nao python.exe) para nao pipocar janela de console na tela.
$action = New-ScheduledTaskAction `
    -Execute "C:\Users\Dell\AppData\Local\Programs\Python\Python314\pythonw.exe" `
    -Argument "-m engine.scheduler" `
    -WorkingDirectory "C:\Users\Dell\Projects\win-quant-lab"

$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 18:30

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask `
    -TaskName "WinQuantLab-ModoSombra" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "WIN Quant Lab: ciclo diario de modo sombra, sem dinheiro real, sem corretora" `
    -Force

Write-Host ""
Write-Host "Tarefa registrada. Proxima execucao:"
Get-ScheduledTaskInfo -TaskName "WinQuantLab-ModoSombra" | Select-Object NextRunTime
