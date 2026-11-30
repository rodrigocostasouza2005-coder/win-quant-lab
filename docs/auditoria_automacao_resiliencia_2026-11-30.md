# AUDITORIA — Automação e resiliência (Fase 8)

Baseada em evidência já coletada hoje (auditoria da sessão de paper trading + auditoria técnica do motor, ambas 2026-11-30) — sem necessidade de nova investigação, só síntese sob a ótica de automação/resiliência.

## Scheduler

- Windows Task Scheduler roda `scripts/tick_e_sincronizar.ps1` a cada ~5 minutos durante o pregão.
- Cada ciclo: 1 tick real do motor (`python -m engine.paper_trading_engine`) + sync git dos 3 arquivos de estado.
- 2 eventos `gap_de_candles_detectado` hoje (10:55 e 11:40 BRT) — o agendador às vezes perde um ciclo. **Não é um bug do motor**: quando isso acontece, o motor reprocessa cada barra perdida em sequência pra gestão de posição (stop é verificado barra a barra, não só na mais recente) — confirmado por código (`position_manager.py`). Só a avaliação de NOVA entrada olha apenas a barra mais recente, por decisão de design documentada, não por limitação.

## Locks e concorrência

- Lock de arquivo (`_lock_adquirir`/`_lock_liberar`, `paper_trading_engine.py:294-320`) impede 2 ticks simultâneos de rodar o motor ao mesmo tempo.
- Gate adicional por `candle_novo` (`:582-583`) impede reavaliar/reabrir o mesmo candle 2x.
- O evento `lock_obsoleto_sobrescrito` de hoje às 15h BRT (que na auditoria anterior eu tinha marcado como "anomalia, falta campo sessao_id") **foi esclarecido na auditoria técnica de hoje**: não é bug — essa chamada de log ocorre *antes* de `estado` ser lido no fluxo do código, então o campo simplesmente não existe ainda naquele ponto. Correção de uma hipótese de pesquisa aberta anteriormente (ver nota no fim deste doc).
- Risco residual (teórico, não observado): o lock considera "morto" um processo com mais de 300s de idade e o sobrescreve. Se um processo estiver só lento (não morto), duas execuções podem se sobrepor por uma janela curta. Nenhuma evidência de isso ter ocorrido hoje.

## Recuperação após falhas

- Falha de rede no `git push` do sync script é só logada, nunca interrompe o motor (`scripts/tick_e_sincronizar.ps1`).
- Dados atrasados/gaps são absorvidos corretamente na gestão de posição (ver acima).
- Não há (confirmado — não encontrado em nenhum lugar do código) **nenhum mecanismo proativo de alerta** (e-mail, push, Slack) quando algo falha de verdade — a única forma de saber é olhar o log ou o dashboard. Isso é uma lacuna real: o sistema se recupera bem de falhas previsíveis, mas não avisa ninguém quando algo sai do esperado.

## Persistência e sincronização

- 3 arquivos de estado (`paper_trading_state.json`, `*_trades.jsonl`, `*_events.jsonl`) sincronizados via commit+push automático a cada ciclo — padrão simples e até aqui confiável (596+ testes passando, sem incidente de corrupção hoje).
- Duplicidade de execução: **confirmada como protegida** (lock + gate de candle novo), ver seção anterior.

## Gap identificado nesta auditoria (novo)

Com a entrada em vigor do bloqueio de novas entradas por fonte de dados `PROXY` (ver `docs/decisao_fonte_dados_win_2026-11-30.md` e a implementação em andamento), o sistema vai silenciosamente deixar de abrir novas posições — sem alertar ninguém. Combinado com a ausência de alertas proativos (seção anterior), isso significa que o laboratório pode ficar "parado" (sem novos trades) por dias sem que isso fique evidente fora do dashboard. Recomendação: o badge de status do feed (Fase 7, dashboard) precisa ser bem visível — não é suficiente só logar o bloqueio.

---

**Nota de correção**: a auditoria de hoje mais cedo (`docs/daily_quant_review_2026-11-30.md`, item de research log #7) tinha deixado como hipótese aberta que o evento sem `sessao_id` poderia indicar concorrência. A auditoria técnica do motor (mais tarde no mesmo dia) encontrou a causa raiz real no código — não é concorrência, é ordem de execução do log. Deixo essa nota aqui em vez de editar retroativamente o relatório anterior, para preservar o rastro de como a hipótese evoluiu.
