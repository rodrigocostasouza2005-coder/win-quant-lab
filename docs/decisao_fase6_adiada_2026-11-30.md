# Decisão: Fase 6 (competição entre estratégias) adiada deliberadamente

Data: 2026-11-30, ~11h10 (horário de Brasília)

## Contexto

A missão autônoma pede evolução progressiva para múltiplas estratégias
operando simultaneamente em contas simuladas independentes (Fase 6).
`engine/paper_trading_engine.py` hoje gerencia **1 única sessão**
(`STATE_PATH`/`TRADES_LOG_PATH`/etc. fixos) com a estratégia de
breakout hardcoded dentro de `tick()`.

## Decisão

**Não iniciar o refactor de multi-sessão agora.** Motivo: a sessão de
produção real (ativada nesta mesma sessão de trabalho, via Agendador
de Tarefas do Windows) tem, neste momento, **uma posição real aberta**
(compra, entrada às 10h45, ainda sendo gerenciada pelo motor atual —
ver evento `entrada_executada` nos logs). Qualquer refactor estrutural
do módulo que gerencia essa posição — mesmo cuidadoso — introduz risco
real de:

- Mudar acidentalmente o caminho de `STATE_PATH` padrão, órfãnizando a
  posição real já aberta (a tarefa agendada do Windows chama
  `python -m engine.paper_trading_engine` sem argumentos, usando os
  caminhos padrão — se eles mudarem de significado, o próximo tick
  simplesmente não encontraria mais o estado real).
- Introduzir uma regressão na lógica de gestão de posição (stop/tempo
  máximo) durante a janela em que ela mais importa — enquanto há
  capital (fictício) de verdade em risco.

Isso é exatamente o tipo de risco que as regras absolutas da missão
pedem para evitar: "não destrua funcionalidades existentes", "não
fazer refatoração desnecessária", "não force operações".

## Quando retomar

Depois que a posição atual fechar (por stop ou por tempo máximo — no
máximo ~60 minutos de tempo de candle após a entrada, mais o atraso
estrutural de ~20min da fonte de dados, ver
`docs/auditoria_operacional_paper_trading_2026-11-30.md`), com a
sessão de volta a "sem posição aberta", o refactor de multi-sessão
pode ser feito com segurança total.

## Esboço do design (para quando for retomado)

- Parametrizar `tick()`/estado persistido por `nome_sessao` (ex:
  `"breakout"`, `"momentum_absoluto"`) — cada sessão com seu próprio
  `STATE_PATH`/`TRADES_LOG_PATH`/`EVENTS_LOG_PATH`/`LOCK_PATH`
  derivados do nome (ex: `paper_trading_state_breakout.json`).
- **Manter os nomes de arquivo ATUAIS (sem sufixo) como o default**
  para `nome_sessao="breakout"` — preserva compatibilidade total com a
  tarefa do Windows já agendada (`python -m engine.paper_trading_engine`
  sem argumentos continua funcionando exatamente como hoje).
- Nova tarefa agendada separada para cada estratégia adicional (ex:
  `python -m engine.paper_trading_engine --sessao momentum_absoluto`),
  cada uma com seu próprio capital fictício inicial, sem compartilhar
  estado.
- Dashboard: nova visão de comparação lado a lado (reaproveitando
  `engine/paper_trading_analytics.py`, já pronto para múltiplos
  `agente_origem`/`estrategia` quando esses dados existirem de
  múltiplas sessões).
