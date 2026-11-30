# Fase 4d — Quinta família de estratégia (Momentum Absoluto)

Data: 2026-11-30
Contexto: seguindo a sugestão do `agents/research_agent.py` após a
expansão de volatilidade (Fase 4c, REJECTED) esgotar as candidatas de
prioridade mais alta — `momentum_absoluto` foi adicionada ao catálogo
nesta mesma missão por decisão técnica (fator clássico, viável com
dado diário existente).

---

## 1. O que foi construído

- `agents/strategy.py` — `EstrategiaMomentumAbsoluto`: travessia do
  retorno acumulado de 252 dias (~1 ano) acima/abaixo de um limiar de
  10% — evento discreto (1 entrada por travessia), não um estado
  contínuo, deliberadamente (evita reabertura repetida enquanto o
  regime persiste).
- `tests/test_strategy.py` — 6 testes novos, incluindo um que prova
  explicitamente que o sinal não dispara repetidamente depois da
  travessia (confirma a semântica de "evento", não "estado").
- `data/processed/research_memory.json` — experimento #7 registrado.

159 testes no projeto, 0 falhas.

---

## 2. Resultado: VALIDATION (mesmo status do breakout, não REJECTED)

| Métrica | Valor |
|---|---|
| N trades | 31 |
| Período | 2018-10-03 a 2025-10-27 |
| Win rate | 58,06% (IC95% Wilson [40,77%, 73,58%] — inclui 50%) |
| Profit factor | 1,115 |
| Expectancy | +R$0,116 |
| Sharpe anualizado | 0,044 |
| Monte Carlo retorno p5 | -0,20% |
| Saídas por motivo | 27 tempo_máximo / 4 stop |

```
ESTADO: VALIDATION
```

3 de 6 critérios de promoção falham: N<50 (31), profit factor sem
margem (1,11 < 1,2), Monte Carlo com cauda negativa, **e** sensibilidade
de parâmetro não robusta (seção 4). Não é REJECTED — profit factor e
expectancy agregados são positivos, sem degradação severa out-of-sample.

---

## 3. Achado atípico, registrado sem suavizar

| | In-sample | Out-of-sample |
|---|---|---|
| N trades | 21 | 10 |
| Profit factor | **0,8865** (perdedor) | **3,0231** |
| Expectancy | -R$0,152 | +R$0,680 |

O período de desenvolvimento (in-sample) foi **perdedor isoladamente**,
e o out-of-sample foi forte — o **oposto** do padrão clássico de
overfitting (que degrada no OOS). Isso não é motivo de rejeição pelo
sistema de estados (o agregado dos 31 trades é positivo, e não houve
degradação), mas também não é evidência de robustez — com apenas 10
trades no out-of-sample, não há como distinguir isso de sorte de
amostra pequena. Registrado como está, não escondido.

---

## 4. Sensibilidade de parâmetro: NÃO robusta

| Variação | N trades | Win rate | PF | Expectancy | Sharpe |
|---|---|---|---|---|---|
| **Produção (janela=252, limiar=10%)** | 31 | 58,1% | 1,115 | +0,116 | 0,044 |
| limiar=5% | 51 | 45,1% | 1,003 | +0,004 | 0,064 |
| limiar=15% | 36 | 38,9% | **0,714** | **-0,317** | **-0,133** |
| janela=210 | 40 | 47,5% | 1,297 | +0,425 | 0,188 |
| janela=300 | 37 | 54,1% | 1,106 | +0,102 | 0,046 |

**Leitura**: variar o limiar de 5%→10%→15% não é monotônico nem suave —
15% inverte completamente o sinal (de levemente positivo para
claramente perdedor). `janela` é mais estável. `parametro_robusto`
avaliado como `False` com base nessa instabilidade do limiar. **Nenhum
parâmetro de produção foi alterado** por esse achado.

---

## 5. Comparação com benchmark

Buy-and-hold `^BVSP` no mesmo período: **+76,49%**. Retorno da
estratégia: **+0,04%**. Exposição: 10,2% dos dias — a mais baixa de
todas as 5 famílias tentadas até aqui (consistente com um sinal de
prazo muito mais longo, poucos eventos).

---

## 6. Placar atualizado (5 famílias)

| Família | Estado |
|---|---|
| `breakout_false_breakout` | VALIDATION |
| `mean_reversion_zscore` | REJECTED |
| `trend_following_medias_moveis` | RESEARCH |
| `volatility_expansion_contraction` | REJECTED |
| `momentum_absoluto` | **VALIDATION** |

Nenhuma em PAPER_TRADING. Catálogo do Research Agent sem mais
candidatas acionáveis hoje — resta só `orb_opening_range_breakout`,
bloqueada por falta de dado intraday real do WIN (não o proxy diário).

---

## 7. Resumo

Quinta família (momentum absoluto, fator clássico de série temporal)
implementada, testada (6 testes novos, 159 no total) e avaliada:
**VALIDATION**, mesmo status do breakout — nem reprovada nem promovida.
Achado atípico (in-sample perdedor, out-of-sample forte) documentado
sem suavização, junto com sensibilidade de parâmetro instável no
limiar. Benchmark reforça a mesma leitura das famílias anteriores:
nenhuma estratégia testada até agora captura uma fração relevante do
retorno do mercado no período. Catálogo de famílias conhecidas
efetivamente esgotado até surgir dado intraday real ou uma nova
hipótese proposta por um ser humano.
