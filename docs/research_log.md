# Diario de pesquisa -- win-quant-lab

> **CLASSIFICACAO: PROXY DATA** -- TODOS os resultados de backtest
> registrados neste documento (120 trades, win rate 55%, e todos os
> experimentos subsequentes de outras familias de estrategia) foram
> calculados com `^BVSP` (Ibovespa a vista) como SUBSTITUTO do contrato
> futuro WIN (mini-indice B3), via `yfinance`. `^BVSP` NAO e o contrato
> futuro real -- nao tem o mesmo valor por ponto, nao tem vencimento, e
> cotado em unidade de indice, nao em pontos do contrato. **Nao comparar
> diretamente estes numeros com resultados futuros que usem dados reais
> do WIN** (mesmo que a metodologia/estrategia seja identica, mudar a
> fonte de preco pode mudar os resultados). Ver
> `docs/decisao_fonte_dados_win_2026-11-30.md` (pesquisa de fontes reais
> disponiveis, concluindo que nenhuma fonte real/gratuita/automatizavel
> existe hoje para dado intraday do WIN) e `engine/data_provenance.py`
> (camada de codigo que classifica esse status explicitamente como
> `PROXY`, nunca `REAL`, e bloqueia novas entradas do paper trading
> intraday enquanto esse for o caso). Os numeros abaixo NAO foram
> apagados nem recalculados -- esta nota e so uma classificacao adicional
> e visivel, nao uma correcao dos resultados.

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

**Nota de correcao (2026-11-29, Fase 1b):** a rodada original relatada
abaixo ("10 trades") refletia um BUG no circuit breaker do `RiskAgent`
(`EstadoRisco.novo_dia()` nunca resetava `perdas_consecutivas`), nao
"raridade do sinal" como foi descrito aqui na entrega inicial. O bug
bloqueava permanentemente novas entradas apos a primeira sequencia de 3
perdas (ocorrida em 2018-08), vetando os 110 setups validos restantes dos
8,7 anos seguintes. Corrigido em duas etapas -- ver
`docs/auditoria_v1_2026-11-29.md`, `docs/correcao_fase1_2026-11-29.md` e
`docs/correcao_fase1b_circuitbreaker_2026-11-29.md` para o diagnostico e a
correcao completos. Os numeros abaixo sao os FINAIS, pos-correcao
(circuit breaker com cooldown de 1 dia, persistente entre dias, e
metodologia de Sharpe sobre a serie diaria de equity):

- Decisoes avaliadas: 2.156 (dias com historico suficiente nos 6 ativos)
- Setups validos detectados pelo WinAgent: 120 (o setup de breakout+volume
  NAO e raro -- dispara ~13,3x/ano em media, de forma estavel ano a ano)
- Trades executados: 120 | Vetados pelo Risco: 0 (circuit_breaker: 0,
  perda_diaria: 0, confianca_baixa: 0) -- ver nota abaixo sobre o circuit
  breaker
- Win rate: 55,00% | Profit factor: 1,10 | Expectancy: R$ 0,06/trade
- Max drawdown: -0,19% | Sharpe (anualizado sobre serie diaria completa): 0,089
- Maior sequencia de perdas consecutivas: 5
- Desempenho por regime: neutro (n=50, win rate 60,00%, profit factor
  1,67), risk-off (n=14, win rate 64,29%, profit factor 0,62), risk-on
  (n=56, win rate 48,21%, profit factor 1,13) -- nenhum subgrupo tem
  amostra suficiente para conclusao estatistica.
- Monte Carlo (5.000 cenarios, bootstrap sobre os 120 trades): retorno
  final p5/p50/p95 = -0,41%/+0,07%/+0,54%; drawdown maximo p5/p50/p95 =
  -0,54%/-0,24%/-0,10%. Reamostragem da MESMA distribuicao empirica de 120
  pontos -- nao testa a estrategia contra cenarios de mercado nao
  observados.

**Nota sobre o circuit breaker (achado da Fase 1b):** com o bug corrigido
(contador de perdas consecutivas persiste entre dias; o bloqueio em si usa
um cooldown fixo e desacoplado de exatamente 1 dia), o circuit breaker
funciona corretamente de forma isolada (comprovado por 8 testes
unitarios em `tests/test_risk_agent.py`) e efetivamente disparou varias
vezes durante esta rodada (sequencias de 3+ perdas em 2018-08, 2021-02,
2023-01 e 2024-12/2025-01). Mesmo assim, 0 trades foram vetados nesta
rodada especifica: o menor intervalo real entre dois setups validos
consecutivos no historico de 8,7 anos e de 4 dias corridos, sempre maior
que o cooldown de 1 dia -- ou seja, o cooldown sempre termina ANTES do
proximo sinal valido aparecer, dado que o setup de breakout e esparso
(~13x/ano). Isso nao e um bug: e uma consequencia estrutural de combinar
"cooldown medido em dias corridos" com "sinais esparsos neste dataset
especifico" -- diferente do bug da V1 original (bloqueio permanente) e
diferente do bug intermediario da Fase 1 (contador resetado todo dia,
tornando o circuit breaker logicamente inerte). Ver
`docs/correcao_fase1b_circuitbreaker_2026-11-29.md` para o detalhamento
completo; esta observacao foi reportada para decisao do Rodrigo, nao
resolvida unilateralmente.

**Leitura honesta:** com 120 trades, a amostra e maior e cobre quase 9
anos (vs. os 7 meses de 2018 da rodada com bug), mas o profit factor de
1,10 e o Sharpe de 0,089 sao modestos, e o intervalo de confianca de 95%
(Wilson) do win rate -- aproximadamente 46,1% a 63,6% -- ainda inclui 50%.
Isso NAO permite rejeitar estatisticamente a hipotese de que a estrategia
nao tem edge de direcao. Este resultado nao deve ser interpretado como
prova de rentabilidade; e um ponto de partida de pesquisa, nao validacao.

### Limitacoes conhecidas (ver tambem README.md)

- WIN = proxy `^BVSP`, nao o contrato futuro real.
- Granularidade diaria, nao intraday.
- O setup de breakout nao e raro (~13x/ano), mas 120 trades em 8,7 anos
  ainda e uma amostra pequena para conclusoes estatisticas robustas (IC95
  do win rate inclui 50%).
- Sem stop/alvo dinamico; saida fixa em 1 barra.
- Circuit breaker de 3 perdas consecutivas (cooldown de 1 dia) funciona
  corretamente de forma isolada, mas nao vetou nenhum trade neste dataset
  especifico -- ver nota acima.
- Sem conexao a corretora/MT5 -- fora de escopo desta V1.
