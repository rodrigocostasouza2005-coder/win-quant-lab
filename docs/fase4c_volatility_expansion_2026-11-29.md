# Fase 4c — Quarta família de estratégia (Expansão de Volatilidade)

Data: 2026-11-29
Contexto: seguindo a sugestão de prioridade 4 do `agents/research_agent.py`
(a próxima candidata não tentada após mean reversion/REJECTED e trend
following/RESEARCH).

---

## 1. O que foi construído

- `agents/strategy.py` — `EstrategiaVolatilityExpansion`: detecta
  squeeze (volatilidade de 20d no percentil <= 20% dos últimos 100d)
  seguido de um dia de retorno >= 2× essa volatilidade contraída.
- `tests/test_strategy.py` — 6 testes novos (expansão de alta/baixa,
  sem squeeze, squeeze sem expansão, histórico insuficiente, integração
  via `WinAgent`). Total: 111 testes no projeto.
- `research/004-volatility-expansion-contraction/hypothesis.md`.
- `data/processed/research_memory.json` — experimento #6 registrado.

---

## 2. Resultado: REJECTED (reprovação decisiva, sem ambiguidade)

Parâmetros escolhidos antes de rodar o backtest (`janela_vol=20`,
`janela_percentil=100`, `percentil_squeeze_maximo=0.20`,
`multiplicador_expansao=2.0`):

| Métrica | Valor |
|---|---|
| N trades | 52 |
| Período | 2018-01-24 a 2026-10-09 |
| Win rate | 38,46% (IC95% Wilson [26,47%, 52,04%]) |
| Profit factor | **0,818** |
| Expectancy | **-R$0,19** |
| Sharpe anualizado | -0,179 |
| Sortino anualizado | -0,066 |
| Monte Carlo retorno p5 | -0,39% |
| Saídas por motivo | 37 tempo_máximo / 15 stop |

```
ESTADO: REJECTED
- BACKTEST: 52 trades >= minimo de 30, look-ahead auditado como ausente.
- REJECTED: profit factor 0.818 <= 1.00 ou expectancy -0.1899 <= 0 --
  reprovacao decisiva, nao e ambiguo.
```

Diferente do breakout (VALIDATION, evidência insuficiente) e mais parecido
com a mean reversion (REJECTED), mas por um motivo **mais direto**: aqui
nem é preciso out-of-sample ou Monte Carlo para reprovar — o resultado já
é perdedor (PF < 1) na amostra completa. **Nenhum parâmetro foi ajustado
após ver o resultado negativo** — essa é a prova de integridade mais
simples de todas as 4 famílias: a hipótese simplesmente não mostrou edge
e isso foi aceito como está.

---

## 3. Placar atualizado das 4 famílias tentadas

| Família | Estado | N trades |
|---|---|---|
| `breakout_false_breakout` | VALIDATION (não promovida) | 83 |
| `mean_reversion_zscore` | REJECTED (degradação OOS) | 72 |
| `trend_following_medias_moveis` | RESEARCH (amostra insuficiente) | 15 |
| `volatility_expansion_contraction` | **REJECTED** (PF<1 na amostra completa) | 52 |

Continua nenhuma em PAPER_TRADING. O catálogo do Research Agent ainda
tem `orb_opening_range_breakout` como última candidata não tentada —
bloqueada por depender de dados intraday reais (limitação já documentada
desde a Fase 4b).

---

## 4. Resumo

Quarta família (expansão de volatilidade pós-squeeze) implementada,
testada (6 testes novos, 111 no total) e avaliada: **REJECTED**, de forma
decisiva e inequívoca (profit factor < 1, expectancy negativa), sem
necessidade de análise estatística mais profunda para chegar a essa
conclusão. Catálogo do Research Agent esgotado, exceto pela família
bloqueada por limitação de dado (ORB/intraday).
