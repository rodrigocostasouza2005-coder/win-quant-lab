# WIN Quant Lab -- registra a tarefa agendada do Paper Trading INTRADAY.
# SEM dinheiro real, SEM corretora -- roda 1 tick (busca dado intraday
# real, gerencia posicao/decide entrada) a cada 5 minutos, seg-sex, das
# 10h00 as 17h00 (horario de pregao B3), e em seguida sincroniza o
# estado via git (commit+push) para o deploy do Streamlit Cloud poder
# refletir a sessao real -- ver scripts/tick_e_sincronizar.ps1.
#
# IMPORTANTE: agendar esta tarefa NAO inicia a sessao de paper trading
# por si so -- o motor so processa um tick de verdade depois que a
# sessao for iniciada 1x pelo botao "Iniciar" na aba Paper Trading do
# Streamlit (ou via `python -c "from engine.paper_trading_engine import iniciar_sessao; iniciar_sessao()"`).
# Ate la, cada tick agendado roda e simplesmente retorna "sessao_parada"
# sem custo nem efeito algum.
#
# Ver docs/auditoria_paper_trading_intraday_2026-11-30.md para kill
# switch (nao ha um arquivo-flag dedicado aqui -- use "Encerrar sessao"
# no Streamlit, ou `python -c "from engine.paper_trading_engine import encerrar_sessao; encerrar_sessao()"`
# a qualquer momento).

# wscript.exe + scripts/tick_oculto.vbs: evita que uma janela de console
# pipoque na tela a cada tick (a cada 5min, 10h-17h, seg-sex -- sem isso,
# ate 84x/dia). "-WindowStyle Hidden" sozinho (tentativa anterior) ainda
# deixava a janela piscar por uma fracao de segundo -- ver docstring de
# tick_oculto.vbs para o motivo.
$action = New-ScheduledTaskAction `
    -Execute "C:\Windows\System32\wscript.exe" `
    -Argument "`"C:\Users\Dell\Projects\win-quant-lab\scripts\tick_oculto.vbs`"" `
    -WorkingDirectory "C:\Users\Dell\Projects\win-quant-lab"

$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 10:00
# New-ScheduledTaskTrigger so aceita -RepetitionInterval/-RepetitionDuration
# junto com -Once -- por isso criamos um trigger "Once" temporario SO para
# extrair o objeto CIM de Repeticao ja formado, e copiamos para o trigger
# Weekly real (atribuir campo a campo, ex: $trigger.Repetition.Interval=...,
# falha com "propriedade nao encontrada" nesta versao do modulo).
$repeticao = (New-ScheduledTaskTrigger -Once -At 10:00 -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Hours 7)).Repetition
$trigger.Repetition = $repeticao

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -MultipleInstances IgnoreNew

Register-ScheduledTask `
    -TaskName "WinQuantLab-PaperTradingIntraday" `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "WIN Quant Lab: tick de paper trading intraday a cada 5min, seg-sex 10h-17h, sem dinheiro real, sem corretora" `
    -Force

Write-Host ""
Write-Host "Tarefa registrada. Proxima execucao:"
Get-ScheduledTaskInfo -TaskName "WinQuantLab-PaperTradingIntraday" | Select-Object NextRunTime
Write-Host ""
Write-Host "LEMBRETE: a sessao de paper trading precisa estar iniciada (botao 'Iniciar' no"
Write-Host "Streamlit, ou iniciar_sessao() via Python) para os ticks agendados processarem"
Write-Host "de verdade -- sem isso, cada tick agendado roda e nao faz nada."
Write-Host "rodam sozinhos mas nao fazem nada (status 'sessao_parada')."
