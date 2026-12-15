' WIN Quant Lab -- wrapper para rodar tick_e_sincronizar.ps1 SEM NUNCA
' criar janela de console, nem por uma fracao de segundo.
'
' Por que isto existe: "powershell.exe -WindowStyle Hidden" ainda pisca
' uma janela visivel por um instante em varias versoes do Windows --
' o conhost.exe cria a janela ANTES do PowerShell processar a flag
' -WindowStyle e esconde-la. WScript.Shell.Run com windowStyle=0 nao tem
' esse problema: o processo nasce sem janela, nunca chega a mostrar nada.
'
' Terceiro parametro True = espera o processo terminar e repassa o exit
' code real, pra Get-ScheduledTaskInfo continuar refletindo sucesso/falha
' de verdade (o log detalhado de cada tick continua em logs/sync_streamlit.log).

Set objShell = CreateObject("WScript.Shell")
strComando = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""C:\Users\Dell\Projects\win-quant-lab\scripts\tick_e_sincronizar.ps1"""
intCodigoSaida = objShell.Run(strComando, 0, True)
WScript.Quit intCodigoSaida
