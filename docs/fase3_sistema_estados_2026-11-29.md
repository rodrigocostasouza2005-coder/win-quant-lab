# Fase 3 — Sistema de estados de estratégia + critérios de promoção

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 5, "Fase 3"),
`docs/fase2_position_manager_2026-11-29.md` (estado numérico de
referência: 83 trades, win rate 57,83%, PF 1,53, Sharpe 0,37, max
drawdown -0,23%).

**Ordem real dos eventos (importante para credibilidade do resultado)**:
os critérios de promoção entre estados (seção 2 abaixo) foram definidos e
escritos em código **antes** de serem aplicados ao breakout atual — não
foram ajustados a posteriori para produzir um resultado específico. O
resultado da aplicação (seção 5) é reportado como saiu, sem suavização.

---

## 1. O que foi construído

- `engine/strategy_state.py` — `EstadoEstrategia` (enum: `RESEARCH`,
  `BACKTEST`, `VALIDATION`, `PAPER_TRADING`, `APPROVED`, `REJECTED`,
  `QUARANTINED`), `CriteriosEstrategia` (dataclass de entrada),
  `avaliar_estado()` (função pura, retorna `AvaliacaoEstado` com estado +
  critérios avaliados + justificativa linha a linha, no mesmo estilo de
  `agents/committee_agent.py`).
- `tests/test_strategy_state.py` — 13 testes com números **sintéticos**
  (não depende do backtest real), cobrindo cada gate isoladamente.
- `engine/metrics.py` — nova função `sortino_ratio` (mesma metodologia do
  `sharpe_ratio`: série diária da equity, não por-trade; denominador =
  downside deviation em vez de desvio total). `tests/test_metrics.py` — 5
  testes novos, incluindo um caso calculado à mão.
- `engine/backtest.py` — `run_backtest` ganhou um parâmetro opcional
  `multiplicador_atr_stop` (passa adiante para `abrir_posicao`), usado
  **só** para a análise de sensibilidade desta fase (seção 4). `None`
  (padrão) preserva o comportamento de produção exatamente como estava —
  nenhum resultado de produção muda por essa adição.
- `data/processed/research_memory.json` — experimento #3 registrado
  (avaliação formal de estado do breakout atual).

Arquivos não tocados: `agents/*`, `engine/position_manager.py`,
`engine/execution.py`, `engine/data_source.py`, `engine/simulate.py`.
Nenhum parâmetro de produção mudou (N=20, ATR 2x, holding 5 barras,
filtro de volume 1.2x, risco 1%, custo 5pts, slippage 2pts).

---

## 2. Critérios de promoção definidos (com justificativa)

| Transição | Critério | Valor/limiar | Por quê |
|---|---|---|---|
| →BACKTEST | `n_trades >= N_MINIMO_BACKTEST` | 30 | Regra prática comum para qualquer leitura estatística ter sentido mínimo (aproximação assintótica tipo CLT começa a ser razoável). |
| →BACKTEST | Look-ahead auditado como ausente | booleano, vem de auditoria de código (não de número) | Sem isso, nenhum número abaixo é confiável — é um gate absoluto, não um "soft fail". |
| →REJECTED (qualquer estado) | `profit_factor <= 1.0` OU `expectancy <= 0` | — | Reprovação decisiva e inambígua — breakeven ou pior depois de custos/slippage reais. |
| →REJECTED (qualquer estado) | `oos_degradou is True` | — | Sinal de overfitting: desempenho que não sobrevive fora da amostra não é uma estratégia, é ruído ajustado ao passado. |
| VALIDATION→PAPER_TRADING | `n_trades >= N_MINIMO_VALIDACAO` | 50 | Mais exigente que o mínimo de BACKTEST — amostra de 30-49 trades pode ser lida, mas não é suficiente para arriscar execução contínua, nem em modo sombra. |
| VALIDATION→PAPER_TRADING | `profit_factor > 1.2` | 1,2 | Margem relevante sobre o breakeven — PF entre 1,0 e 1,2 é estatisticamente indistinguível de sorte nas amostras pequenas deste projeto. |
| VALIDATION→PAPER_TRADING | Monte Carlo (bootstrap, 5000 cenários) retorno p5 `> 0` | 0 | Proxy para "o Sharpe exclui zero com razoável confiança" sem precisar computar uma CI de Sharpe fechada (que exigiria premissas de normalidade não verificadas aqui) — se até o cenário de 5º percentil (sob reamostragem da ordem dos mesmos trades) é negativo, a estratégia não é robusta à sorte de ordenação. |
| VALIDATION→PAPER_TRADING | `max_drawdown >= -5%` | -5% | Limiar generoso dado que o risco por operação hoje é 1% fixo — ver nota de interpretação na seção 6. |
| VALIDATION→PAPER_TRADING | `oos_degradou is False` | — | Consistência fora da amostra — não exige melhora, só ausência de degradação relevante. |
| VALIDATION→PAPER_TRADING | `parametro_robusto is True` | — | Sensibilidade de parâmetro (seção 4) não mostra comportamento caótico/descontínuo. |
| (informativo, não-gate) | IC95% Wilson do win rate exclui 50% | — | Alerta, não critério isolado — uma estratégia pode ser lucrativa com win rate < 50% (payoff assimétrico); mas se o IC inclui 50%, a taxa de acerto por si só não distingue a estratégia de uma moeda honesta. |
| PAPER_TRADING→APPROVED | (não avaliável hoje) | — | Depende de execução contínua real (Fase 7 do roadmap) — infraestrutura inexistente neste projeto. Critério fica definido no código (estado `PAPER_TRADING` existe no enum) mas não há como a estratégia alcançá-lo hoje, independente dos números de backtest. |

Todos os 6 critérios de promoção (VALIDATION→PAPER_TRADING) são
**obrigatórios em conjunto** — falhar 1 já bloqueia a promoção, mesmo que
os outros 5 passem.

---

## 3. Validação fora da amostra (out-of-sample)

Split cronológico simples: primeiros ~70% dos 83 trades (ordenados por
`data_entrada`) = in-sample; últimos ~30% = out-of-sample.

| | In-sample | Out-of-sample |
|---|---|---|
| N trades | 58 | 25 |
| Período | 2018-01-04 a 2024-08-05 | 2024-08-09 a 2026-10-26 |
| Win rate | 56,90% | 60,00% |
| Profit factor | 1,267 | 2,488 |
| Expectancy (R$) | +0,26 | +0,92 |

**Leitura honesta**: não há degradação — o período out-of-sample
performou nominalmente melhor que o in-sample nas 3 métricas. Isso é
diferente de "prova de robustez": com apenas 25 trades no out-of-sample,
essa melhora também pode ser ruído de uma amostra pequena em um regime de
mercado específico (2024-2026), não necessariamente generalização real.
O critério `oos_degradou` foi avaliado como `False` (não degradou) com
base nesse resultado — essa é uma leitura qualitativa de código, não um
teste estatístico formal de diferença entre as duas amostras (um teste
formal, com N=25 no grupo menor, teria pouco poder estatístico de
qualquer forma).

---

## 4. Comparação com benchmark

Benchmark: buy-and-hold do próprio proxy do WIN (`^BVSP`) no período exato
coberto pelos trades (2018-01-04 a 2026-11-03).

| | Benchmark (buy-and-hold ^BVSP) | Estratégia (equity curve) |
|---|---|---|
| Retorno total no período | **+110,47%** | **+0,38%** |
| Exposição ao mercado | 100% dos dias | ~21,8% dos dias (soma de dias com posição aberta / dias de pregão no período) |

**O que essa comparação NÃO captura (dito explicitamente, não escondido)**:
a estratégia aloca só 1% do capital por trade (parâmetro de risco fixo,
não desta fase) e fica exposta a mercado em ~1 a cada 5 dias — o
benchmark fica 100% exposto 100% do tempo, com risco de mercado completo
(incluindo todos os drawdowns reais do Ibovespa no período, que não estão
sendo mostrados aqui). Comparar retorno TOTAL nominal entre os dois é
apples-to-oranges em termos de risco assumido. Dito isso, a magnitude da
diferença (110% vs. 0,4%) é grande o suficiente para ser um dado honesto
a registrar: mesmo ajustando por exposição (ex: anualizando só os dias
com posição aberta), a estratégia não está gerando um retorno por unidade
de capital alocado que se aproxime do que o mercado entregou no mesmo
período. Isso não reprova a estratégia (ela não é vendida como substituta
de buy-and-hold — é um sistema de day-trade de baixo risco por operação),
mas contextualiza o que "+0,38% em ~8,9 anos" significa.

---

## 5. Sensibilidade de parâmetro (diagnóstico — parâmetros de produção NÃO mudaram)

Cada parâmetro variado isoladamente, mantendo os outros fixos no valor de
produção (N=20, ATR=2,0x, holding=5):

| Variação | N trades | Win rate | Profit factor | Expectancy | Max DD | Sharpe |
|---|---|---|---|---|---|---|
| **Produção (N=20, ATR=2,0x, hold=5)** | 83 | 57,8% | 1,527 | +0,461 | -0,23% | 0,366 |
| N=15 | 89 | 56,2% | 1,422 | +0,382 | -0,23% | 0,321 |
| N=25 | 77 | 57,1% | 1,469 | +0,425 | -0,22% | 0,319 |
| ATR=1,5x | 85 | 55,3% | 1,349 | +0,332 | -0,28% | 0,273 |
| ATR=2,5x | 82 | 58,5% | 1,540 | +0,475 | -0,23% | 0,369 |
| holding=3 | 88 | 54,5% | 1,383 | +0,278 | -0,26% | 0,247 |
| holding=10 | 71 | 52,1% | 1,621 | +0,718 | -0,20% | 0,402 |

**Leitura**: as métricas variam **suavemente** conforme cada parâmetro
muda — sem saltos descontínuos nem inversão de sinal (todas as 7
combinações mantêm win rate >50%, PF >1,2 e expectancy positiva). Isso é
evidência de que o resultado de produção não é um "ponto de sorte"
isolado cercado de vizinhos ruins — mas também é evidência de que
**nenhuma** das variações testadas produz um resultado claramente mais
forte (Sharpe segue na faixa 0,25-0,40 em todas, o que é fraco em
qualquer leitura). `parametro_robusto` foi avaliado como `True` (sem
caos/descontinuidade) — isso é sobre ESTABILIDADE do resultado, não sobre
FORÇA do resultado (que continua modesta em qualquer configuração).
Nenhum parâmetro de produção foi alterado com base nesta tabela.

---

## 6. Risco de ruína e Sortino (via Monte Carlo + nova métrica)

Monte Carlo (bootstrap, 5.000 cenários, mesmo método de
`engine/montecarlo.py`, seed=42):

| Métrica | p5 | p50 | p95 |
|---|---|---|---|
| Retorno final acumulado | **-0,10%** | +0,38% | +0,89% |
| Drawdown máximo | -0,38% | -0,18% | -0,09% |

Probabilidade (nos 5.000 cenários) de drawdown máximo pior que -1%, -2%,
-3%, -5%: **0,00% em todos os limiares**. Sortino anualizado: **0,164**
(vs. Sharpe 0,366 — mais que o dobro de penalidade quando se olha só para
o downside).

**Nota de interpretação crítica (não amenizada)**: "risco de ruína ≈ 0%"
aqui é largamente um reflexo do dimensionamento de risco **conservador**
(1% de capital por operação, parâmetro que não é desta fase) — com esse
tamanho de posição, seria necessária uma sequência extremamente longa e
improvável de perdas consecutivas para sequer chegar perto de um
drawdown de 5%. Isso NÃO deve ser lido como "a estratégia é robusta" — é
"o tamanho de posição é pequeno o suficiente para que o risco de ruína
não seja o fator limitante aqui". O fator limitante real é a fragilidade
estatística já documentada (IC95% do win rate incluindo 50%, Monte Carlo
p5 de retorno negativo, Sortino fraco).

---

## 7. Estado final resultante (aplicação ao breakout atual)

```
ESTADO: VALIDATION
```

Justificativa completa (gerada pelo próprio `avaliar_estado()`, não
editada manualmente):

1. BACKTEST: 83 trades >= mínimo de 30, look-ahead auditado como ausente — números são legíveis, segue para avaliação de VALIDATION.
2. Profit factor 1,527 > 1,00 e expectancy +0,4610 > 0 — sem reprovação decisiva. Segue para critérios de promoção.
3. Win rate 57,83%, IC95% Wilson [47,09%, 67,88%] — **inclui 50%** (não decisivo isoladamente, mas é um alerta de que a taxa de acerto por si só não distingue a estratégia de uma moeda honesta).
4. Sharpe anualizado (série diária): 0,366. Sortino anualizado (série diária): 0,164.
5. Critério de promoção `n_trades >= 50` (83) → **PASSA**
6. Critério de promoção `profit_factor > 1,2` (1,527) → **PASSA**
7. Critério de promoção `Monte Carlo retorno p5 > 0` (-0,001) → **FALHA**
8. Critério de promoção `max_drawdown >= -5,00%` (-0,2300%) → **PASSA**
9. Critério de promoção `out-of-sample não degradou` (False = não degradou) → **PASSA**
10. Critério de promoção `parâmetro robusto na sensibilidade` (True) → **PASSA**
11. **Pelo menos 1 critério de promoção falhou** (Monte Carlo retorno p5 > 0) — estratégia permanece em VALIDATION, **NÃO promovida** a PAPER_TRADING. Isto **não é REJECTED**: não houve reprovação decisiva (profit factor e expectancy positivos, sem degradação severa fora da amostra), só evidência estatística insuficiente para confiar em execução contínua ainda.

Registrado como experimento #3 em `data/processed/research_memory.json`
(`estado="VALIDATION_nao_promovida"`), com todos os números desta seção.

---

## 8. Limitações explícitas (não amenizadas)

- **N=83 trades ainda é uma amostra pequena** mesmo com todo este aparato estatístico — Wilson CI, Monte Carlo e split out-of-sample não criam informação que não está nos dados; só deixam a incerteza real visível em vez de escondida.
- **PAPER_TRADING→APPROVED não é avaliável hoje** — depende de infraestrutura de execução contínua (Fase 7) que não existe. O enum/estado existe no código, mas nenhuma estratégia deste projeto pode alcançá-lo ainda.
- **Split out-of-sample é 1 único corte cronológico**, não walk-forward com múltiplas janelas — um walk-forward real (múltiplos cortes, re-treino incremental) teria mais poder de detectar instabilidade de regime, mas exigiria rodar o backtest em várias janelas (custo computacional maior) e não foi feito aqui. Fica como melhoria natural para quando houver uma segunda estratégia (Fase 4) e mais necessidade de comparação metodológica.
- **O "parametro_robusto" é uma leitura qualitativa de uma tabela de 7 linhas**, não um teste estatístico formal de sensibilidade (ex: não há superfície de resposta nem teste de significância sobre a variação entre configurações).
- **Risco de ruína ≈ 0% é sobre o dimensionamento de posição, não sobre a estratégia** (ver seção 6) — não deve ser citado isoladamente como evidência de qualidade.
- **Benchmark buy-and-hold não é ajustado por exposição/risco** (ver seção 4) — é um dado de magnitude, não uma prova de inferioridade.

---

## 9. Resumo

Sistema de estados (`engine/strategy_state.py`) implementado e testado
(13 testes sintéticos + 5 de `sortino_ratio`, 60 testes totais no
projeto, incluindo os 42 das fases anteriores, sem regressão). Critérios
de promoção definidos **antes** de serem aplicados. Aplicado
retroativamente ao breakout/Position Manager atual: **estado final
VALIDATION, não promovido a PAPER_TRADING** — 5 de 6 critérios de
promoção passam, mas o Monte Carlo bootstrap mostra uma cauda de 5% de
cenários com retorno final negativo, e o IC95% do win rate inclui 50%.
Out-of-sample não mostrou degradação (até melhorou nominalmente, com
amostra pequena). Sensibilidade de parâmetro mostrou comportamento
suave/não-caótico nas 3 dimensões testadas (N do breakout, multiplicador
ATR, holding máximo) — sem alterar nenhum parâmetro de produção.
Comparação com benchmark (buy-and-hold ^BVSP: +110,47% vs. +0,38% da
estratégia no mesmo período) registrada com a ressalva honesta de que não
é ajustada por exposição/risco. Nenhum "edge" forte foi encontrado nem
reivindicado — a conclusão desta fase é que a evidência atual é
insuficiente para avançar a execução contínua, não que a estratégia seja
inválida.
