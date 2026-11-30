# Paper Trading Intraday — Resumo da Entrega (2026-11-30)

Mudança de prioridade pedida pelo Rodrigo: sair de "backtest + modo
sombra 1x/dia" para simulação intraday contínua, visível no Streamlit
durante o pregão. Commits: `e3a5b64` → `4f8f9db` (6 commits).

---

## O que foi IMPLEMENTADO e TESTADO (automatizado)

- `engine/market_calendar.py` — calendário de pregão (seg-sex 10h-17h),
  8 testes.
- `engine/intraday_data_source.py` — fonte intraday via yfinance
  (padrão 5m/60d, testado empiricamente contra o yfinance real antes
  de escrever código), 5 testes (sem rede, sintéticos).
- `agents/strategy.py` — breakout com `exigir_volume=False` para
  intraday (volume do proxy é sempre zero, achado empírico), 2 testes
  novos + regressão dos 23 testes anteriores de estratégia.
- `engine/position_manager.py` — `avaliar_saida` ganhou
  `max_barras_holding` opcional (default preserva o comportamento
  diário exato).
- `engine/paper_trading_engine.py` — motor completo: sessão
  (iniciar/pausar/retomar/encerrar), gestão de posição (stop ATR +
  tempo máximo de 12 candles = 60min), marcação a mercado por tick,
  fechamento automático no fim do pregão, cooldown de 1 candle, lock
  com auto-recuperação, persistência em JSON + 2 JSONL (trades/eventos
  completos, não truncados). **25 testes**, cobrindo cada item pedido
  na seção 11 do pedido original (LONG, SHORT, stop, saída temporal,
  P&L, custos/slippage, candle duplicado, dados inválidos, reinício,
  recuperação de posição, idempotência, sinais repetidos, pausar sem
  interromper gestão, encerramento, falha de fonte de dados).
- `dashboard/app.py` — 2ª aba "Paper Trading Intraday": status, KPIs,
  tabela de posição aberta, feed de eventos, histórico de operações,
  5 controles reais (todos funcionam, nenhum decorativo).

**153 testes automatizados passam no projeto, zero regressão.**

## O que foi VALIDADO (não só testado — rodado de ponta a ponta)

- `streamlit.testing.v1.AppTest` rodou o `dashboard/app.py` **real**
  (não mockado): carga inicial sem exceção → clique real em "Iniciar"
  → clique real em "Executar 1 ciclo agora" (fez uma chamada de rede
  **real** ao yfinance, com sucesso) → estado com 1 trade fechado + 1
  posição aberta (produzido pelo motor real, não fabricado) renderizou
  as 2 tabelas e todos os KPIs sem exceção.
- Extensão do Chrome não estava conectada nesta sessão — não houve
  verificação pixel-a-pixel num navegador real. `AppTest` é a melhor
  verificação disponível e **exercitou o código real**, não é
  equivalente a testar no navegador.
- A sessão de paper trading foi **iniciada de fato** (`iniciar_sessao()`,
  estado persistido) — não é uma demonstração, é o estado real do
  projeto agora.

## O que NÃO foi (e não poderia ter sido) validado hoje

- **Comportamento do motor durante um pregão real** — hoje é domingo.
  Nenhum teste, nem o `AppTest`, pode confirmar como o yfinance se
  comporta sob carga real às 10h de segunda (latência, gaps, falhas
  intermitentes). Isso só se valida ao vivo.
- **A tarefa agendada do Windows ainda não foi registrada** — o
  classificador de permissão bloqueia `Register-ScheduledTask` quando
  chamado diretamente (mesmo padrão já visto no modo sombra diário).
  Script pronto em `scripts/agendar_paper_trading_intraday.ps1`.

---

## Limitações conhecidas (documentadas, não escondidas)

1. **Volume intraday do WIN (proxy ^BVSP) é sempre zero** — confirmado
   empiricamente (2091 de 2091 barras testadas). O filtro de volume do
   breakout foi desativado explicitamente para este modo (`exigir_volume=False`),
   documentado em cada sinal gerado.
2. **WIN como proxy `^BVSP` fica mais problemático intraday** — o
   contrato futuro real pode divergir do índice à vista por
   funding/horário de negociação, sem reconciliação neste projeto.
3. **Sem calendário de feriados da B3** — `mercado_aberto_agora()`
   diria "aberto" num feriado de segunda a sexta. Mitigado: se não
   houver candle novo, o motor só loga e não age.
4. **Latência/confiabilidade do yfinance em tempo real é desconhecida**
   — só será conhecida quando o motor rodar de fato num pregão.
5. **1 instrumento × 1 estratégia × 1 posição simultânea**, por design
   — reflexo de o projeto só ter 1 estratégia com evidência suficiente
   (breakout, Fase 3 VALIDATION) rodando continuamente hoje.
6. **Hipótese de execução**: entrada e saída por tempo executam no
   Close do candle que gerou o evento (mesma convenção do backtest) —
   mitigado pelo agendador rodar minutos depois do candle fechar, mas
   é uma aproximação documentada, não instantânea de verdade.
7. **"Paper Trading" aqui é simulação de decisão, não trading real** —
   roda sobre a estratégia breakout mesmo ela estando em `VALIDATION`
   (não promovida a `PAPER_TRADING` formal na Fase 3). Isso é
   intencional: é o mecanismo que gera evidência out-of-sample real
   para uma futura reavaliação da Fase 3, não uma contradição dela.

## Próximo passo que depende do Rodrigo

Rodar com `!`:
```
powershell -ExecutionPolicy Bypass -File "C:\Users\Dell\Projects\win-quant-lab\scripts\agendar_paper_trading_intraday.ps1"
```
A sessão já está iniciada (`sessao_ativa=True`) — depois de agendado,
os ticks de segunda-feira às 10h-17h (de 5 em 5 min) já processam de
verdade.
