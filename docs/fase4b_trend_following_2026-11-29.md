# Fase 4b — Terceira família de estratégia (Trend Following) + achado estrutural para a Fase 5

Data: 2026-11-29
Contexto: depois da Fase 4 (mean reversion, REJECTED), o `agents/research_agent.py`
sugeriu `trend_following_medias_moveis` como próxima família não tentada.
Implementada para tentar obter uma **segunda estratégia viável**, pré-condição
explícita da Fase 5 do roadmap ("2+ estratégias em estados diferentes").

---

## 1. O que foi construído

- `agents/strategy.py` — `EstrategiaTrendFollowingMediasMoveis` (nova):
  cruzamento de SMA curta x SMA longa ("golden/death cross"), confirmado
  por inclinação da SMA longa na mesma direção do cruzamento.
- `tests/test_strategy.py` — 7 testes novos (golden cross, death cross,
  série flat sem cruzamento, cruzamento sem inclinação confirmada,
  histórico insuficiente, validação de construtor, integração via
  `WinAgent`). Total: 82 testes no projeto, 0 falhas.
- `data/processed/research_memory.json` — experimento #5 registrado.

Nenhum outro arquivo tocado. `research/003-trend-following-medias-moveis/`
não foi criado como pasta separada com `hypothesis.md` completo (diferente
das 2 anteriores) — ver seção 3 sobre por quê.

---

## 2. Resultado: RESEARCH (amostra insuficiente, não REJECTED nem VALIDATION)

Parâmetros escolhidos **antes** de rodar o backtest (SMA10/SMA50, o par
"golden/death cross" mais citado na literatura — escolha não ajustada
depois para produzir mais trades):

| Métrica | Valor |
|---|---|
| N trades | **15** |
| Período coberto | 2018-04-27 a 2026-09-09 (~8,4 anos) |
| Win rate | 60,0% |
| Profit factor | 2,454 |
| Expectancy | +R$1,26 |
| Sharpe anualizado | 0,598 |
| Saídas por motivo | 12 tempo_máximo / 3 stop |

```
ESTADO: RESEARCH
- RESEARCH: 15 trade(s) < minimo de 30 para qualquer leitura estatistica
  ter sentido -- estrategia permanece em pesquisa, nao avaliada alem disso.
```

**Leitura honesta**: os números nominais parecem bons (Sharpe 0,60 é o
melhor das 3 famílias tentadas até agora), mas **15 trades em 8,4 anos**
(cruzamentos de SMA10/50 são eventos raros — ~1,8/ano) é uma amostra
pequena demais para qualquer leitura estatística (Wilson CI, Monte Carlo,
out-of-sample) ter sentido — o próprio gate `N_MINIMO_BACKTEST=30` da
Fase 3 bloqueia a avaliação antes de chegar lá. **Isto não é um resultado
"quase bom que precisa de ajuste de parâmetro"** — testar outros pares de
SMA até achar um que gere mais sinais seria exatamente o tipo de
otimização pós-hoc proibida pela integridade quantitativa do projeto.
Fica registrado como está: promissor, mas não avaliável ainda.

---

## 3. Achado estrutural: a premissa da Fase 5 não está satisfeita

Com as 3 famílias tentadas até agora:

| Família | Estado | N trades |
|---|---|---|
| `breakout_false_breakout` (Fase 0-3) | **VALIDATION** (não promovida a PAPER_TRADING) | 83 |
| `mean_reversion_zscore` (Fase 4) | **REJECTED** (degradação OOS severa) | 72 |
| `trend_following_medias_moveis` (Fase 4b) | **RESEARCH** (amostra insuficiente) | 15 |

**Nenhuma das 3 chegou a PAPER_TRADING.** A Fase 5 do roadmap
(`docs/roadmap_autonomia_2026-11-29.md`, seção 5) parte explicitamente da
premissa "Com 2+ estratégias em estados diferentes (uma possivelmente em
PAPER_TRADING, outra em VALIDATION)" para construir o Portfolio Manager —
e o próprio roadmap já avisa: "com 1 única estratégia... não há o que
alocar/comparar/colocar em quarentena... Construí-lo antes seria código
sem caso de uso real para validar."

Essa premissa **não se confirmou** depois de 3 tentativas reais. Isto não
é um bloqueio sem solução (não é o gatilho 5 de interrupção — "sem
solução técnica razoável após investigação") nem uma mudança de direção
estratégica (gatilho 1) — é a arquitetura em si (camada `EstrategiaSinal`
pluggable, sistema de estados, memória de pesquisa) funcionando
exatamente como deveria: ela está IMPEDINDO que eu force uma 2ª
estratégia "viva" artificialmente só para desbloquear a Fase 5 no papel.

**Decisão tomada (técnica, reversível, documentada — não presumo
resolver a questão estratégica por trás)**: a Fase 5 segue, mas com
escopo ajustado honestamente — construir a ARQUITETURA do Portfolio
Manager/Risk Engine agregado (pronta para N estratégias, seguindo o
mesmo precedente já usado na Fase 0: "introduzir abstração é mais barato
antes de multiplicar estratégias do que depois"), validada com:
(a) testes com estratégias SINTÉTICAS (mesmo padrão de
`tests/test_strategy_state.py`) para provar que a LÓGICA de alocação
funciona corretamente, e (b) integração real com a ÚNICA estratégia
viva hoje (breakout, VALIDATION). **Sem fingir que há alocação
multi-estratégia real validada em dado real** — isso fica documentado
como limitação explícita, não escondido. Ver
`docs/fase5_portfolio_manager_2026-11-29.md`.

---

## 4. Resumo

Terceira família de estratégia (trend following, cruzamento de médias
móveis) implementada e testada (7 testes novos, 82 no total). Resultado:
**RESEARCH** — amostra de 15 trades insuficiente para qualquer leitura
estatística, não ajustada a posteriori para parecer "aprovável". Com 3
famílias tentadas e nenhuma em PAPER_TRADING, a premissa da Fase 5 do
roadmap (2+ estratégias em estados diferentes/vivas) não se confirma na
prática — achado estrutural documentado, não escondido. Fase 5 segue com
escopo ajustado: arquitetura pronta para múltiplas estratégias, validada
com dados sintéticos + a única estratégia real viva hoje.
