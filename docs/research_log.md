# Diario de pesquisa -- win-quant-lab

## 2026-11-29 -- V1: pipeline ponta-a-ponta (9 agentes, backtest, Monte Carlo, simulacao)

### O que foi implementado

- Dataclasses puras (`agents/base.py`) para os 5 contratos entre agentes:
  `MarketRead`, `ContextRead`, `WinSignal`, `RiskDecision`,
  `CommitteeDecision`. Sem framework externo de agentes -- decisao
  deliberada para manter o pipeline simples e auditavel nesta fase.
- `MarketAgent` generico (`agents/market_agent.py`), reusado pelos 5
  mercados globais (S&P 500, Nasdaq, Bitcoin, Ouro, Petroleo) e pela
  leitura propria do WIN. Cada leitura e independente: tendencia (SMA20 x
  SMA50), momentum (ROC 10d), regime de vol (percentil de vol realizada
  vs. 2 anos, em tercis), anomalia (z-score do retorno do dia, limiar
  |z|>2), forca relativa (retorno 20d vs. propria media historica).
- `ContextAgent` (`agents/context_agent.py`): consolida as 5 leituras
  globais via contagem de pontos risk-on/risk-off + deteccao de
  divergencia entre pares historicamente correlacionados (S&P x Nasdaq).
- `WinAgent` (`agents/win_agent.py`): logica de Breakout/False Breakout
  diario sobre o proxy `^BVSP` (rompimento de maxima/minima de N=20
  barras + filtro de volume 1.2x media 20d). Recebe o `ContextRead` como
  filtro -- confirma ou diverge, nunca bloqueia por si so.
- `RiskAgent` (`agents/risk_agent.py`): risco fixo de 1% por operacao,
  limite de perda diaria 3%, circuit breaker apos 3 perdas consecutivas.
- `CommitteeAgent` (`agents/committee_agent.py`): consolida tudo em
  `CommitteeDecision`, com justificativa linha a linha. Risco vetado =>
  acao sempre "nenhuma", sem excecao.
- `engine/data_loader.py`: download + cache parquet dos 6 tickers, 10
  anos de historico diario via yfinance.
- `engine/backtest.py`: itera dia a dia sobre a intersecao de datas dos 6
  ativos, roda os 9 agentes, simula trade ficticio no WIN (holding de 1
  barra, custo fixo de 5 pontos + slippage de 2 pontos), produz DataFrame
  de trades + log de decisoes + equity curve.
- `engine/metrics.py`: win rate, profit factor, expectancy, max drawdown,
  Sharpe anualizado (aproximado), distribuicao de ganhos/perdas, maior
  sequencia de perdas, desempenho por regime de contexto.
- `engine/montecarlo.py`: bootstrap de 5.000 cenarios sobre os retornos
  por trade, percentis de retorno final e drawdown maximo.
- `engine/simulate.py`: modo sombra com dinheiro ficticio, sem nenhuma
  conexao a corretora/MT5. Reaplica o pipeline sobre o dado mais recente
  e persiste em `data/processed/sim_state.json`, de forma idempotente
  (chamadas repetidas atualizam o mesmo estado, nao duplicam).
- `dashboard/app.py`: Streamlit lendo `sim_state.json` e
  `backtest_summary.json`, com aviso explicito de simulacao/proxy em
  destaque na interface.
- `research/001-breakout-false-breakout/hypothesis.md`: hipoteses H1
  (volume confirma continuacao), H2 (regime de contexto importa), H3
  (reteste rapido reduz confiabilidade -- documentada, nao implementada
  como filtro ativo nesta V1), variaveis e criterio objetivo de
  confirmado/falso.
- `tests/test_agents.py` e `tests/test_backtest.py`: 8 testes cobrindo
  tendencia/vol_regime sinteticos, consenso/divergencia do Contexto, veto
  do Comite quando Risco reprova, e execucao ponta-a-ponta do backtest.

### Decisoes de design relevantes

- Dados diarios (nao intraday): yfinance so oferece intraday rico para
  ~60 dias; diario tem ~10 anos, essencial para Monte Carlo robusto.
- Custos do backtest sao expressos em PONTOS do indice, nao em R$, porque
  o ativo operado na V1 e o proxy `^BVSP` (cotado em pontos), nao o
  contrato WIN real (que tem valor financeiro por ponto definido pela
  B3). Isso precisa ser recalculado quando a fonte de dados for
  substituida pelo WIN real.
- `ContextAgent` usa uma regra de contagem simples (pontua +1/-1/0 por
  mercado) em vez de um score continuo -- mantem o raciocinio facil de
  explicar na justificativa do Comite.
- Saida de trade fixada em 1 barra de holding (sem stop/alvo dinamico)
  para manter o pipeline da V1 simples; refinamento de saida fica para
  pesquisa futura.

### Resultado do backtest real (10 anos, 6 tickers, diario) -- evidencia desta entrega

Rodado em 2026-11-29 via `python -m engine.backtest`:

- Decisoes avaliadas: 2.156 (dias com historico suficiente nos 6 ativos)
- Trades executados: 10 (sinal raro -- breakout de 20 dias + volume 1.2x
  + nao vetado pelo Risco e um filtro bastante restritivo, como esperado
  de uma hipotese de ponto de partida)
- Win rate: 50% | Profit factor: 1.82 | Expectancy: R$ 0.31/trade
- Max drawdown: -0.02% | Sharpe (aprox.): 4.03
- Maior sequencia de perdas consecutivas: 3
- Desempenho por regime: risk-on (5 trades, win rate 60%, profit factor
  2.79) superou neutro (5 trades, win rate 40%, profit factor 1.15) --
  direcao compativel com H2, mas amostra de 10 trades e estatisticamente
  pequena demais para qualquer conclusao.
- Monte Carlo (5.000 cenarios, bootstrap sobre os 10 trades): retorno
  final p5/p50/p95 = -0.03%/+0.03%/+0.09%; drawdown maximo p5/p50/p95 =
  -0.05%/-0.02%/-0.01%.

**Leitura honesta:** com apenas 10 trades em 10 anos, nenhuma dessas
metricas e conclusiva -- o valor desta rodada e validar que o pipeline
ponta-a-ponta funciona sem erro, nao validar a estrategia. Proximas
entregas devem considerar relaxar os filtros (N menor, volume menor) ou
ampliar o universo de setups para gerar amostra suficiente para
conclusoes estatisticas.

### Limitacoes conhecidas (ver tambem README.md)

- WIN = proxy `^BVSP`, nao o contrato futuro real.
- Granularidade diaria, nao intraday.
- Sinal de breakout e raro com os parametros padrao (N=20, volume 1.2x) --
  amostra de trades pequena no periodo testado.
- Sem stop/alvo dinamico; saida fixa em 1 barra.
- Sem conexao a corretora/MT5 -- fora de escopo desta V1.
