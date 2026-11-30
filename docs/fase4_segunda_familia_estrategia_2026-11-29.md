# Fase 4 — Segunda família de estratégia + Strategy Research Agent (supervisionado)

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 5, "Fase 4"),
`docs/fase3_sistema_estados_2026-11-29.md` (sistema de estados usado
para classificar a nova estratégia).

---

## 1. O que foi construído

- `agents/strategy.py` (novo) — camada de abstração `EstrategiaSinal`
  (Protocol) + `ResultadoDeteccao` (contrato comum) + 2 implementações:
  `EstrategiaBreakoutFalseBreakout` (lógica **movida 1:1** de
  `WinAgent._detecta_breakout`, comportamento byte-a-byte idêntico — ver
  seção 2) e `EstrategiaMeanReversion` (**nova**, segunda família).
- `agents/win_agent.py` — refatorado para delegar a detecção de setup à
  `self.estrategia` (default: breakout, preservando 100% o comportamento
  anterior). `WinAgent.read()` continua responsável só pela lógica
  genérica (combinar setup detectado + `ContextRead` → confiança final).
- `engine/backtest.py` — `run_backtest()` ganhou parâmetro opcional
  `estrategia_win` (default `None` = breakout de produção, inalterado).
- `agents/research_agent.py` (novo) — Strategy Research Agent, primeira
  versão, **supervisionada**: consulta `engine/research_memory.py` e
  sugere a próxima família de hipótese a testar, sem nunca implementar
  nada sozinho.
- `research/002-mean-reversion-zscore/hypothesis.md` — hipótese completa
  da segunda família.
- Testes novos: `tests/test_strategy.py` (10, incluindo prova de
  regressão do breakout), `tests/test_research_agent.py` (5).
- `data/processed/research_memory.json` — experimentos #4 (mean
  reversion, REJECTED) registrado.

Arquivos não tocados: `agents/market_agent.py`, `agents/context_agent.py`,
`agents/risk_agent.py`, `agents/committee_agent.py`,
`engine/position_manager.py`, `engine/execution.py`,
`engine/data_source.py`, `engine/simulate.py`, `engine/metrics.py`,
`engine/montecarlo.py`. Nenhum parâmetro do breakout de produção mudou.

---

## 2. Prova de regressão do breakout (nenhuma mudança de comportamento)

`tests/test_strategy.py::test_estrategia_breakout_isolada_mesmo_resultado_que_via_win_agent`
e os demais testes de `WinAgent` default confirmam: chamar
`EstrategiaBreakoutFalseBreakout` isoladamente produz o MESMO
setup/direção que `WinAgent()` (sem `estrategia` explícita) produzia
antes da extração. A suíte completa (75 testes, incluindo os 70
anteriores das Fases 0-3) passa sem nenhuma alteração nos arquivos de
teste já existentes.

---

## 3. Segunda família: Reversão à Média (z-score)

Ver `research/002-mean-reversion-zscore/hypothesis.md` para o racional
completo. Resumo: aposta na reversão do preço de volta à média móvel
depois de um desvio extremo (`|z| >= 2`, `z = (Close - SMA20)/STD20`),
confirmada por volume **não elevado** (oposto do filtro do breakout —
aqui, volume alto é um alerta de mudança de regime real, não ruído que
reverte).

### 3.1 — Resultado do backtest

| Métrica | Valor |
|---|---|
| N trades | 72 |
| Período coberto | 2017-12-28 a 2026-11-06 |
| Win rate | 52,78% (IC95% Wilson [41,40%, 63,87%] — inclui 50%) |
| Profit factor | 1,1205 |
| Expectancy | +R$0,112 |
| Max drawdown | -0,13% |
| Sharpe anualizado | 0,135 |
| Sortino anualizado | 0,055 |
| Monte Carlo retorno p5/p50/p95 | -0,27% / +0,08% / +0,43% |
| Saídas por motivo | 59 tempo_máximo / 13 stop |

### 3.2 — Out-of-sample: degradação severa (achado principal desta fase)

| | In-sample | Out-of-sample |
|---|---|---|
| N trades | 50 | 22 |
| Período | 2017-12-28 a 2024-04-17 | 2024-05-23 a 2026-10-29 |
| Win rate | 58,00% | 40,91% |
| Profit factor | **1,265** | **0,788** |
| Expectancy | **+R$0,25** | **-R$0,20** |

A estratégia era lucrativa no período de desenvolvimento e **perdedora**
no período mais recente — o oposto do que aconteceu com o breakout na
Fase 3 (que não degradou, até melhorou nominalmente). Isso é o sinal
clássico de overfitting/instabilidade de regime, não de uma estratégia
com edge real.

### 3.3 — Sensibilidade de parâmetro: caótica, não robusta

| Variação | N trades | Win rate | PF | Expectancy | Sharpe |
|---|---|---|---|---|---|
| **Produção (janela=20, z=2,0)** | 72 | 52,8% | 1,120 | +0,112 | 0,135 |
| janela=15 | 63 | 49,2% | 1,237 | +0,235 | 0,251 |
| janela=25 | 78 | 50,0% | 1,060 | +0,063 | 0,076 |
| z=1,5 | 188 | 47,3% | **0,947** | **-0,052** | **-0,021** |
| z=2,5 | **11** | 72,7% | 3,901 | +1,698 | 0,735 |

**Leitura honesta**: ao contrário do breakout (Fase 3, variação suave),
aqui a variação é **caótica** — `z=1,5` produz expectancy e Sharpe
**negativos**; `z=2,5` produz números aparentemente excelentes, mas com
apenas **11 trades** (abaixo do mínimo de 30 definido na Fase 3 para
qualquer leitura estatística ter sentido). Isso não é "achamos o
parâmetro certo" — é exatamente o padrão de uma amostra pequena produzir
um resultado vistoso por acaso. **O parâmetro de produção NÃO foi
alterado para z=2,5** com base nesse resultado — fazer isso seria a
otimização de parâmetro pós-hoc que a integridade quantitativa do
projeto proíbe explicitamente (ver `AGENTS`/instruções do Rodrigo,
seção 4: "Não otimize parâmetros para produzir resultados
artificialmente bonitos").

### 3.4 — Comparação com benchmark

Buy-and-hold `^BVSP` no mesmo período (2017-12-28 a 2026-11-06):
**+120,54%**. Retorno da estratégia no mesmo período: **+0,08%**.
Exposição: 19,0% dos dias de pregão (mesma ressalva da Fase 3 — não é
comparável 1:1 por diferença de exposição/risco assumido).

### 3.5 — Estado final: REJECTED

```
ESTADO: REJECTED
```

Justificativa (gerada por `engine/strategy_state.py::avaliar_estado`):

1. BACKTEST: 72 trades >= mínimo de 30, look-ahead auditado como ausente — segue para avaliação.
2. **REJECTED: desempenho fora da amostra degradou de forma relevante em relação ao in-sample — sinal de overfitting, não de estratégia robusta.**

Diferente do breakout (Fase 3, que ficou em VALIDATION — não REJECTED,
porque não teve reprovação decisiva), a reversão à média **é** reprovada
decisivamente pelo gate de degradação out-of-sample, antes mesmo de
chegar aos critérios de promoção. Registrado como experimento #4 em
`data/processed/research_memory.json` (`estado="REJECTED"`).

---

## 4. Strategy Research Agent (primeira versão, supervisionada)

`agents/research_agent.py::sugerir_proxima_pesquisa()`:

- **Responsabilidade única**: sugerir a próxima família de hipótese a
  testar, 1 por chamada, nunca mais.
- **Input estruturado**: `consultar_experimentos()` (memória real) +
  `CATALOGO_FAMILIAS` (catálogo de candidatas conhecidas, com
  justificativa e prioridade documentadas no código).
- **Output estruturado**: `SugestaoPesquisa` (família sugerida,
  justificativa linha a linha, famílias já tentadas, `requer_aprovacao_humana`
  sempre `True`).
- **Critério de decisão**: nunca sugere família já tentada (evita
  pesquisa redundante — critério 6 da seção 7 do roadmap); prioriza por
  `prioridade` entre as restantes; se todas já tentadas, diz isso
  explicitamente em vez de inventar uma nova.
- **Limites explícitos**: não implementa, não roda backtest, não decide
  estado de estratégia, não se auto-aprova.

Rodado sobre a memória real do projeto hoje (4 experimentos: breakout
VALIDATION, Fase 2 Position Manager, avaliação formal Fase 3, mean
reversion REJECTED — 2 famílias distintas tentadas:
`breakout_false_breakout`, `mean_reversion_zscore`):

> Sugestão: **trend_following_medias_moveis** (cruzamento de médias
> móveis). Justificativa: família clássica, baixa complexidade,
> complementa as 2 já testadas (continuação de curto prazo + reversão) ao
> cobrir tendência de prazo mais longo. Outras candidatas de prioridade
> menor: `volatility_expansion_contraction`, `orb_opening_range_breakout`
> (esta última bloqueada por depender de dados intraday reais, que o
> projeto não tem — documentado no catálogo).

Esta sugestão **não foi implementada nesta fase** — fica registrada para
decisão humana (ou para uma fase futura, se o Rodrigo concordar com a
priorização). O agente, por construção, nunca avança sozinho além da
sugestão.

---

## 5. Avaliação crítica dos agentes (item 6 das instruções do Rodrigo)

- `EstrategiaSinal`/implementações: responsabilidade única (detectar
  setup bruto), sem sobreposição com `WinAgent` (que cuida só da
  ponderação por contexto) nem com `RiskAgent`/`CommitteeAgent`. Não é
  "mais um agente" redundante — é uma camada de abstração que around 2
  famílias de hipótese já concretas, sem duplicar lógica.
- `agents/research_agent.py`: responsabilidade única e deliberadamente
  limitada (só sugere, nunca executa) — evita exatamente o risco citado
  pelo Rodrigo de "multiplicação de agentes" sem função clara. Não vota,
  não delibera com outros agentes (ainda não há "comitê de pesquisa" —
  isso seria sobre-engenharia nesta fase, com só 2 famílias testadas).
- Nenhum agente novo foi criado "porque parecia interessante" — os 2
  (camada de estratégia + research agent) são exigências diretas do
  roadmap da Fase 4, não adições por iniciativa própria.

---

## 6. Limitações explícitas

- **N=72 trades da reversão à média, com degradação OOS confirmada, não
  é "prova de que reversão à média não funciona no WIN"** — é prova de
  que ESTA formulação específica (z-score simples sobre SMA/STD de 20
  dias, com este filtro de volume) não mostrou edge robusto nesta
  amostra. Uma reformulação de hipótese (outro filtro, outra definição
  de "extremo") seria uma pesquisa NOVA, não uma continuação desta.
- **O catálogo de famílias candidatas (`CATALOGO_FAMILIAS`) é uma lista
  fixa, mantida manualmente** — o Research Agent não gera candidatas
  novas por conta própria (isso seria uma capacidade maior, fora do
  escopo "ainda supervisionada" desta fase).
- **A análise de sensibilidade desta fase, para ambas as famílias, é uma
  tabela pequena (5-7 pontos), não uma superfície de resposta completa**
  — suficiente para detectar caos grosseiro (como no caso de z=1,5 vs.
  z=2,5), não para uma análise de robustez formal completa.
- **Ainda não existe Portfolio Manager** (Fase 5) — com 1 estratégia em
  VALIDATION (breakout) e 1 REJECTED (mean reversion), ainda não há "2
  estratégias vivas simultaneamente" para alocar capital entre — a
  segunda família construída aqui serviu para provar a arquitetura
  pluggable e o sistema de estados, mas não "sobreviveu" para a Fase 5
  testar alocação de portfólio com ela. Isso é um resultado válido, não
  um bloqueio — a Fase 5 pode seguir com 1 estratégia viva e desenhar a
  arquitetura de Portfolio Manager já pensando em múltiplas (via a
  sugestão do Research Agent: trend following seria a próxima candidata
  a tentar se o Rodrigo quiser uma 2ª estratégia viva antes da Fase 5).

---

## 7. Resumo

Camada `EstrategiaSinal` implementada (`agents/strategy.py`), com
`WinAgent` refatorado para delegar a ela — regressão do breakout provada
byte-a-byte idêntica (75 testes totais, 0 falhas, 0 mudança de
comportamento de produção). Segunda família (reversão à média via
z-score) implementada, testada e avaliada formalmente via o sistema de
estados da Fase 3: **REJECTED** por degradação severa fora da amostra
(in-sample PF 1,27 → out-of-sample PF 0,79) e sensibilidade de parâmetro
caótica — resultado honesto, não suavizado, não escondido. Strategy
Research Agent (primeira versão, supervisionada) implementado e
validado contra a memória real: sugere `trend_following_medias_moveis`
como próxima candidata, sem nunca implementar nada sozinho. Nenhum
parâmetro de produção alterado. Nenhuma estratégia promovida a
PAPER_TRADING (infraestrutura de execução contínua ainda não existe —
Fase 7).
