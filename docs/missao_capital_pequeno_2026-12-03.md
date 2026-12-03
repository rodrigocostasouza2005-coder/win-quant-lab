# MISSÃO — Preparação para operação real com capital pequeno (2026-12-03)

Resposta à missão "PREPARAÇÃO PARA OPERAÇÃO REAL COM CAPITAL PEQUENO". Trabalho feito diretamente no projeto principal, sem subagentes (conforme pedido), sem refatoração ampla, preservando tudo que já funcionava. Nenhuma operação real foi liberada; a trava PROXY permanece intacta.

---

## 1. DIAGNÓSTICO DO ESTADO ATUAL

### 1.1 Estratégias implementadas e dados que as alimentam

| Família | Classe | Estado formal (hoje) | Dado usado na validação formal |
|---|---|---|---|
| `breakout_false_breakout` | `EstrategiaBreakoutFalseBreakout` | VALIDATION (não promovida) | **Diário**, `^BVSP`, 10 anos |
| `mean_reversion_zscore` | `EstrategiaMeanReversion` | REJECTED | Diário, `^BVSP`, 10 anos |
| `trend_following_medias_moveis` | `EstrategiaTrendFollowingMediasMoveis` | RESEARCH (amostra insuficiente, 15 trades) | Diário, `^BVSP`, 10 anos |
| `volatility_expansion_contraction` | `EstrategiaVolatilityExpansion` | REJECTED | Diário, `^BVSP`, 10 anos |
| `momentum_absoluto` | `EstrategiaMomentumAbsoluto` | VALIDATION (não promovida) | Diário, `^BVSP`, 10 anos |
| `orb_opening_range_breakout` | não implementada | BLOQUEADA | n/a (bloqueada por falta de histórico intraday suficiente) |

### 1.2 ACHADO CRÍTICO — o backtest formal usa um horizonte diferente do que roda ao vivo

Confirmado por leitura direta do código (`grep` em todo `engine/` e `research/`): **nenhum módulo de backtest deste projeto (`engine/backtest.py`, `engine/simulate.py`, `research/orquestrador.py`) jamais usa dado intraday.** `run_backtest()` não tem nenhum parâmetro de granularidade — sempre consome `load_all()`, que é sempre diário (`engine/data_source.py`, `interval="1d"`).

Isso significa que **toda a evidência formal** (win rate, profit factor, drawdown, Monte Carlo, OOS, sensibilidade de parâmetro) por trás do estado `VALIDATION` de `breakout_false_breakout` — a família que efetivamente roda ao vivo no paper trading intraday (`engine/paper_trading_engine.py`) — foi produzida inteiramente em **barras diárias**, nunca nas barras de 5 minutos que o motor intraday realmente usa.

Pior: os parâmetros não só não foram re-validados no novo horizonte, foram **reaproveitados numericamente idênticos** sem ajuste:

| Parâmetro | Valor diário (`engine/position_manager.py`) | Valor intraday (`engine/paper_trading_engine.py`) |
|---|---|---|
| Período ATR | 14 **barras diárias** (~14 dias de pregão) | 14 **barras de 5min** (~70 minutos) |
| Lookback de rompimento | 20 **barras diárias** (~1 mês de pregão) | 20 **barras de 5min** (~100 minutos) |
| Multiplicador do stop | 2.0× ATR | 2.0× ATR (idêntico) |

"20 barras" no diário é um conceito de *swing trading* (rompimento de 1 mês). "20 barras" no intraday de 5min é *scalping* (rompimento de ~100 minutos). São regimes de mercado e horizontes de risco completamente diferentes — reaproveitar o número inteiro sem qualquer validação própria no novo horizonte é exatamente o problema que você descreveu na seção 3-B ("dados diários do Ibovespa podem ser úteis para estudar estratégias de horizonte diário, mas não validam uma estratégia intraday do WIN"). **Isso não é uma suposição teórica — é o estado real e confirmado do código hoje.**

Isto é a pendência estrutural mais importante encontrada nesta missão (ver seção 7).

### 1.3 Viés de look-ahead

**Ausente, confirmado por auditoria de código já feita em 2026-12-01** (reconfirmado aqui, não refeito): `tick()` e `run_backtest()` só usam barras já fechadas no momento da decisão; ATR/SMA nunca usam dado futuro. Esse é o único dos 4 vieses pedidos (look-ahead, survivorship, overfitting, dados inadequados ao horizonte) que já estava bem resolvido antes desta missão.

### 1.4 Viés de survivorship

**Não aplicável na forma clássica** (não há seleção de ações sobreviventes — os 6 "mercados" são 1 ticker fixo cada, não uma cesta escolhida a posteriori). Ressalva honesta: usar `^BVSP` como série de 10 anos carrega o viés leve e bem conhecido de qualquer índice reconstituído (a composição de hoje não é a de 10 anos atrás) — isso é uma característica inerente de usar qualquer índice de referência de longo prazo, não um defeito introduzido por este projeto.

### 1.5 Overfitting

**Controles estruturais já existentes e confirmados fortes** (ver missão de ontem): `research/orquestrador.py` nunca promove uma família a `PAPER_TRADING` automaticamente — os critérios `oos_degradou`/`parametro_robusto` ficam `None` no pipeline automatizado (nunca inventados), e o Gate 3 de `engine/strategy_state.py::avaliar_estado` exige **os 6 critérios simultaneamente** antes de considerar uma família pronta. Reforçado agora pelo painel de Prontidão (seção 4 desta missão): nenhuma família passa hoje.

### 1.6 Custos operacionais nas simulações

Confirmado em código (`engine/backtest.py`): `CUSTO_FIXO_PONTOS=5` + `SLIPPAGE_PONTOS=2` = 7 pontos = **R$1,40 por operação fechada** (a R$0,20/ponto, ver seção 5), aplicado de forma idêntica em TODO trade, backtest e paper trade — nunca omitido. Comparado à taxa real de emolumentos da B3 pesquisada nesta missão (~R$0,24-0,26 por ponta, ~R$0,50 ida-e-volta), o custo modelado é **conservador/superior** ao custo puro de bolsa — o que é o lado certo para errar (subestimar lucro, não sobrestimar), mas não inclui corretagem (que varia por corretora, de R$0 a alguns reais por operação) nem IR sobre o lucro.

### 1.7 Os resultados correspondem a operações efetivamente simuladas?

**Sim, confirmado por auditoria extensiva já feita em 2026-12-01/02** (reaproveitada, não refeita): replay candle-a-candle idempotente, sem trade duplicado, sem posição fantasma, saída sempre no preço/timestamp do candle real que disparou o fechamento (nunca no instante em que o tick processou). Ver `docs/auditoria_falsos_sucessos_coletores_2026-12-01.md` e os testes `tests/test_paper_trading_engine.py`.

---

## 2. PROCESSO DE VALIDAÇÃO (ETAPAS A-E) — o que já existe, mapeado explicitamente

| Etapa pedida | Onde já existe | Status |
|---|---|---|
| **A — Pesquisa** | `agents/research_agent.py::CATALOGO_FAMILIAS` (hipótese, descrição, justificativa, prioridade por família, documentado) | Existe |
| **B — Backtesting** | `engine/backtest.py` + `research/orquestrador.py::executar_proxima_pesquisa()` (custos/slippage aplicados, N mínimo exigido) | Existe, **mas só em dado diário** (ver 1.2 — limitação séria para qualquer família intraday) |
| **C — Robustez** | `engine/strategy_state.py` Gate 3 (6 critérios: N mínimo, profit factor, Monte Carlo p5, drawdown, OOS, sensibilidade de parâmetro) | Existe como **critério formal**, mas OOS/sensibilidade de parâmetro são hoje **só manuais** (feitos à mão nas Fases 2-4d) — o pipeline automatizado de ontem nunca os calcula sozinho, por decisão deliberada (evita inventar metodologia sem revisão humana) |
| **D — Paper Trading** | `engine/paper_trading_engine.py` (sinais, entradas, saídas, stops, custos, justificativa linha a linha, sinais bloqueados com motivo real — tudo em `paper_trading_events.jsonl`) | Existe, validado extensivamente (incidente de 2026-12-01, auditoria de recuperação) |
| **E — Prontidão operacional** | **Novo nesta missão**: `engine/readiness.py` (ver seção 4) | Implementado agora |

Não foi necessário criar nenhuma etapa do zero — a arquitetura de 2026-11-29/12-02 já cobria A, B, D estruturalmente. O gap real era (a) a métrica objetiva de prontidão consolidada (E, agora resolvida) e (b) o descasamento de horizonte dado/estratégia (1.2, documentado mas não corrigido nesta missão — corrigir isso é construir um backtest intraday novo, um projeto à parte, não uma correção pontual).

---

## 3. PAINEL "PRONTIDÃO OPERACIONAL" (implementado)

`engine/readiness.py` (276 testes passando, 12 novos, 0 regressão; `AppTest` confirma dashboard carrega sem exceção), exposto no dashboard (aba Paper Trading).

**4 classificações objetivas, nunca uma nota inventada:**

| Classificação | Critério exato |
|---|---|
| `BLOQUEADA_POR_QUALIDADE_DE_DADOS` | Família marcada `bloqueada=True` no catálogo (hoje só ORB, por histórico intraday curto demais) |
| `NÃO_VALIDADA` | Sem experimento registrado, OU `REJECTED`, OU amostra insuficiente, OU estado legado anterior ao sistema formal |
| `EM_VALIDAÇÃO` | Passou do mínimo de amostra e não foi rejeitada, mas pelo menos 1 dos 6 critérios do Gate 3 não está confirmado como verdadeiro nos dados reais do registro |
| `VALIDADA_EM_SIMULAÇÃO` | Os 6 critérios do Gate 3 **todos** explicitamente confirmados `True` no próprio registro — campo ausente nunca conta como sucesso |

**Resultado real, hoje (2026-12-03):**

| Família | Classificação | Motivo real |
|---|---|---|
| `breakout_false_breakout` | EM_VALIDAÇÃO | Monte Carlo p5 negativo (-0,10%); demais critérios passam |
| `momentum_absoluto` | EM_VALIDAÇÃO | N<50 (31), profit factor sem margem (1,11), Monte Carlo p5 negativo, parâmetro não robusto |
| `mean_reversion_zscore` | NÃO_VALIDADA | REJECTED (reprovação decisiva) |
| `trend_following_medias_moveis` | NÃO_VALIDADA | Amostra insuficiente (15 trades) |
| `volatility_expansion_contraction` | NÃO_VALIDADA | REJECTED |
| `orb_opening_range_breakout` | BLOQUEADA_POR_QUALIDADE_DE_DADOS | Histórico intraday curto demais (~60 dias via yfinance) |

**Nenhuma família está `VALIDADA_EM_SIMULAÇÃO` hoje.** Isso é esperado dado o rigor do Gate 3, não é um bug — e é consistente com `diagnosticar_catalogo()` de ontem, que já apontava "nenhuma família chegou a execução contínua".

---

## 4. R$ 500 É CAPITAL OPERACIONAL VIÁVEL? — Análise técnica

Fontes: pesquisa direta nesta missão, cruzada em 3+ fontes independentes ([blog Toro](https://blog.toroinvestimentos.com.br/trading/mini-indice-bovespa-win/), [Trader Brasil](https://www.traderbrasil.com/blog/como-operar-mini-indice-win-guia.php), InfoMoney sobre revisão de margem B3) + dados reais já observados nos próprios trades deste laboratório.

### 4.1 Especificações reais do contrato WIN

- **Valor do ponto**: R$ 0,20 por contrato.
- **Tick mínimo**: 5 pontos = R$ 1,00 por contrato.
- **Margem de garantia (day trade)**: **R$ 155,00 por contrato**, desde 02/02/2026 (B3 aumentou de R$100 — fonte: InfoMoney, cruzada com blogs de corretora). Day trade é o regime relevante aqui: o motor intraday fecha toda posição em até 12 barras de 5min (60 minutos, `MAX_BARRAS_HOLDING_INTRADAY`), sempre dentro do mesmo pregão — nunca precisa de margem overnight (que é tipicamente 3-5× maior).
- **Taxa B3**: ~R$0,25/ponta, ~R$0,50 ida-e-volta por contrato (fonte: pesquisa cruzada nesta missão).

### 4.2 Margem vs. risco — são 2 coisas DIFERENTES (você já sinalizou isso corretamente)

Com R$500, a **margem** cobre matematicamente até 3 contratos (500 ÷ 155 ≈ 3,2) — mas isso só diz quanto a B3/corretora exige para ABRIR a posição, não quanto você pode PERDER nela.

### 4.3 Risco real por operação — usando os stops REAIS já observados neste laboratório

Os 2 trades reais já executados no paper trading (dados do próprio projeto, não hipotéticos):

| Trade | Distância do stop (pontos) | Risco em R$ **por contrato** (× R$0,20/ponto) | Risco como % de R$500 |
|---|---|---|---|
| Trade 1 (30/11) | ~816 pontos | **R$ 163,20** | **32,6%** |
| Trade 2 (30/11) | ~246 pontos | **R$ 49,20** | **9,8%** |

Isso é **1 único contrato**, o mínimo negociável — não há como operar "meio contrato" no mercado real (diferente da simulação, que usa `tamanho_fracao_capital=0,01` fracionário, impossível na prática).

### 4.4 Conclusão técnica, direta

**Não presumir que R$500 é suficiente é a conclusão correta — e os dados confirmam isso.** Com a volatilidade real observada neste próprio laboratório:

- Um único trade perdedor pode custar entre **10% e 33% do capital de R$500** — muito acima de qualquer prática de gestão de risco responsável (referência comum: 1-2% de risco por trade).
- Para operar 1 contrato arriscando só 1-2% do capital por trade (prática recomendada), seria necessário um capital de **R$2.460 a R$16.320** dependendo do regime de volatilidade do dia (calculado a partir dos 2 stops reais já observados: R$49,20 ÷ 2% = R$2.460; R$163,20 ÷ 1% = R$16.320).
- Mesmo ignorando risco e olhando só a margem, R$500 dá margem pra no máximo 3 contratos — mas a essa alavancagem (3 contratos × R$0,20/ponto = R$0,60/ponto de exposição real vs. R$500 de capital), um movimento de **~280 pontos contra a posição já zera a conta inteira** (menos de 1 dia de volatilidade típica do WIN).

**R$500 não é capital operacional seguro para o mini índice, no regime de risco que este próprio laboratório já mediu em dados reais.** Isto não é uma opinião — é aritmética direta sobre os únicos 2 trades reais que já existem no projeto. Aumentar a alavancagem (operar sem considerar isso) não resolve o problema, só o esconde — e isso está explicitamente fora de questão ("não quero aumentar a alavancagem apenas para conseguir operar").

**Limitações desta estimativa, honestas**: é uma amostra de apenas 2 trades reais — não é uma distribuição estatisticamente robusta de stops, só os dados que realmente existem até agora. Mais trades em paper trading vão refinar essa distribuição (ver seção 6, critério 6).

---

## 5. CRITÉRIOS DE LIBERAÇÃO FUTURA (seção 6 do pedido) — checklist, não implementado em código

As 10 condições que você listou são de decisão humana, não de código — aqui está o status real de cada uma, hoje:

| # | Condição | Status hoje |
|---|---|---|
| 1 | Fonte de dados adequada e confiável | **Não atendida** — `PROXY`, sem fonte real e gratuita disponível (ver `docs/pesquisa_acesso_gratuito_genial_nelogica_2026-12-03.md`) |
| 2 | Estratégia documentada e reproduzível | Atendida para as famílias do catálogo (código + `research_memory.json`) |
| 3 | Backtest metodologicamente correto | **Parcialmente** — correto quanto a custos/look-ahead, mas no horizonte ERRADO para a estratégia intraday (ver 1.2) |
| 4 | Resultado fora da amostra | Existe para `breakout`/`momentum_absoluto` (manual, diário) — não existe para o horizonte intraday |
| 5 | Testes de robustez | Existe para `breakout`/`momentum_absoluto` (manual, diário) |
| 6 | Paper trading com amostra suficiente | **Não atendida** — só 2 trades reais até agora, muito abaixo de qualquer mínimo estatístico |
| 7 | Gestão de risco definida | Existe (`agents/risk_agent.py`: 1% fixo, circuit breaker de 3 perdas, limite diário 3%) |
| 8 | Limite de perda diária e por operação | Existe (ver item 7) |
| 9 | Procedimento de interrupção por dado inválido/falha | Existe e testado (`engine/data_provenance.py`, gate PROXY, incidente de 2026-12-01 resolvido com testes de regressão) |
| 10 | Aprovação explícita sua | Pendente — por definição, só você decide isso |

**6 de 10 condições não estão atendidas hoje.** As mais graves: (1) fonte de dados real, (3)/(4)/(5) no horizonte certo, e (6) amostra de paper trading.

---

## 6. O QUE FOI IMPLEMENTADO NESTA MISSÃO

- `engine/readiness.py` (novo) — painel de Prontidão Operacional, 4 classificações objetivas.
- `tests/test_readiness.py` (novo) — 12 testes, incluindo 2 testes de não-regressão contra o catálogo real do projeto.
- `dashboard/theme.py` — novo `badge_prontidao()`.
- `dashboard/app.py` — novo painel "PRONTIDÃO OPERACIONAL" na aba Paper Trading.
- Este documento.

**Nada foi alterado em**: estratégias, parâmetros de entrada/stop, gestão de risco, trava de segurança PROXY, dados históricos, motor de paper trading. 276 testes passando no total (264 pré-existentes + 12 novos), 0 regressão.

---

## 7. PRÓXIMO PASSO RECOMENDADO

**Não é mais pesquisa de fornecedor de dados** (isso já foi exaustivamente concluído: não existe fonte real e gratuita, e as opções pagas foram todas descartadas por você). O gap mais crítico e mais barato de resolver agora é **técnico, não comercial**: construir uma versão do motor de backtest que rode sobre as mesmas barras de 5 minutos que o paper trading intraday realmente usa, e revalidar os parâmetros (`n_lookback`, ATR) especificamente nesse horizonte — hoje nenhum número formal existe para a estratégia do jeito que ela realmente opera. Isso é maior que uma correção pontual (é um motor de backtest novo, não uma função a mais), então não foi implementado nesta missão (ela pediu para não fazer refatoração ampla) — mas é, com evidência concreta, a pendência estrutural mais importante antes de qualquer consideração de dinheiro real.

---

## CONCLUSÃO FINAL

1. **R$500 não é capital operacional viável** para o mini índice, com a volatilidade real já observada neste laboratório — um único trade perdedor pode consumir 10-33% do capital. Seria necessário algo entre R$2.460 e R$16.320 para operar 1 contrato com risco de 1-2% por trade, nos regimes de stop já vistos.
2. **Nenhuma estratégia está `VALIDADA_EM_SIMULAÇÃO` hoje** — e a validação que existe (`breakout`/`momentum_absoluto`, estado VALIDATION) foi feita no horizonte diário, não no horizonte intraday que de fato roda ao vivo.
3. **6 das 10 condições de liberação (seção 6) não estão atendidas.**
4. O laboratório continua, corretamente, 100% em simulação, com a trava PROXY intacta — e deveria continuar assim por bastante tempo ainda, dado o que este diagnóstico encontrou.
