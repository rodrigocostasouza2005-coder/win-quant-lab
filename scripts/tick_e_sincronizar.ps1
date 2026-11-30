# WIN Quant Lab -- roda 1 tick real do Paper Trading e, se o estado
# mudou, sincroniza via git (commit+push) para o deploy do Streamlit
# Cloud (container separado da maquina local, sem acesso aos arquivos
# locais) poder refletir a sessao real com poucos minutos de atraso.
#
# Decisao do usuario (2026-11-30): "Sincronizar via git (Recomendado)".
# So sincroniza os 3 arquivos de ESTADO real (posicoes/trades/eventos).
# NUNCA sincroniza paper_trading.lock nem paper_trading_kill_switch.flag
# -- sao mecanismos transientes, locais, sem sentido num container cloud
# read-only.
#
# Falha de git (rede fora, push rejeitado etc) e logada mas NUNCA deve
# interromper ou afetar o resultado do tick -- a integridade do motor de
# trading nao pode depender de sincronizacao com o GitHub.

$repo = "C:\Users\Dell\Projects\win-quant-lab"
$python = "C:\Users\Dell\AppData\Local\Programs\Python\Python314\python.exe"
$logDir = Join-Path $repo "logs"
$logFile = Join-Path $logDir "sync_streamlit.log"

if (-not (Test-Path $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

function Log($msg) {
    $linha = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $logFile -Value $linha
}

Set-Location $repo

# 1) Roda o tick real -- isto NAO deve ser afetado pelo que acontece depois.
& $python -m engine.paper_trading_engine
$tickExitCode = $LASTEXITCODE
Log "tick executado, exit code = $tickExitCode"

# 2) Sincroniza via git, de forma best-effort.
try {
    $arquivos = @(
        "data/processed/paper_trading_state.json",
        "data/processed/paper_trading_trades.jsonl",
        "data/processed/paper_trading_events.jsonl"
    )

    foreach ($arq in $arquivos) {
        $caminhoCompleto = Join-Path $repo $arq
        if (Test-Path $caminhoCompleto) {
            git add -- $arq 2>&1 | Out-Null
        }
    }

    git diff --cached --quiet
    $semMudanca = $?

    if ($semMudanca) {
        Log "sem mudanca no estado -- nada para commitar"
    } else {
        $mensagem = "sync(paper-trading): estado em {0} UTC" -f (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd HH:mm:ss")
        git commit -m $mensagem --quiet 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            git push origin master --quiet 2>&1 | Out-Null
            if ($LASTEXITCODE -eq 0) {
                Log "commit+push ok: $mensagem"
            } else {
                Log "ALERTA: commit ok mas push falhou (exit $LASTEXITCODE)"
            }
        } else {
            Log "ALERTA: commit falhou (exit $LASTEXITCODE)"
        }
    }
} catch {
    Log "ALERTA: excecao durante sincronizacao git -- $($_.Exception.Message)"
}

exit $tickExitCode
