# Fase 5 — Portfolio Manager + Risk Engine agregado (escopo ajustado)

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 5, "Fase 5"),
`docs/fase4b_trend_following_2026-11-29.md` (achado estrutural que
motivou o ajuste de escopo desta fase).

**Ajuste de escopo, declarado antes dos resultados**: a premissa original
do roadmap ("2+ estratégias em estados diferentes, uma possivelmente em
PAPER_TRADING") não se confirmou — das 3 famílias tentadas (Fases 0-4b),
nenhuma chegou a `PAPER_TRADING`. Construir o Portfolio Manager como se
essa premissa existisse seria simular um cenário que não é real. Em vez
disso, esta fase entrega a **arquitetura completa** (pronta para N
estratégias, seguindo o mesmo precedente da Fase 0: abstração antes de
multiplicar é mais barato que depois), **validada com estratégias
sintéticas** (prova de que a lógica funciona) e **integrada com o estado
real do projeto hoje** (prova de que o gate de segurança funciona
corretamente mesmo sem nenhum bot elegível).

---

## 1. O que foi construído

- `engine/portfolio_manager.py` — `Bot` (id, família, `EstadoEstrategia`,
  retornos opcionais por trade), `DecisaoAlocacao` (fração por bot +
  caixa + justificativa + correlações altas detectadas),
  `calcular_correlacoes()`, `alocar_capital()`.
- `tests/test_portfolio_manager.py` — 9 testes (elegibilidade, 0 bots
  elegíveis, 1 bot, 2 bots sem correlação, 2 bots com correlação alta,
  limite de concentração por bot, limite de exposição agregada,
  integração com o breakout real).

Nenhum outro arquivo tocado — módulo inteiramente novo e aditivo.

---

## 2. Regras de decisão (documentadas, não arbitrárias)

| Regra | Valor padrão | Por quê |
|---|---|---|
| Estados elegíveis para capital real | `PAPER_TRADING`, `APPROVED` | Única leitura consistente com a Fase 3 — `VALIDATION` (ainda não promovida), `RESEARCH`, `BACKTEST`, `REJECTED`, `QUARANTINED` nunca recebem capital, nem ficcional. |
| Fração máxima por bot | 50% | Evita concentração extrema mesmo com 1 único bot elegível e capital sobrando. |
| Limiar de correlação alta | 0,7 (Pearson) | Convenção comum em gestão de portfólio para "correlação relevante" — acima disso, 2 estratégias não diversificam risco de verdade. |
| Exposição agregada máxima | 80% | Mantém um buffer de caixa mínimo mesmo com todos os bots elegíveis no limite — nunca 100% investido por padrão. |
| Alocação entre elegíveis | Equal-weight (com os 2 limites acima) | Baseline deliberadamente simples — um alocador por volatilidade/Sharpe é uma extensão futura, não desta fase (ver limitações). |

---

## 3. Validação com estratégias sintéticas

9 testes cobrem: nenhum bot elegível → 100% caixa; 1 bot elegível →
limitado pelo MENOR dos 2 limites de concentração (por bot vs. agregado);
2 bots sem correlação → dividem igualmente até o limite agregado; 2 bots
com correlação **igual a 1,0** (série idêntica) → exposição combinada
**reduzida** em relação a 2 bots com correlação baixa (séries
desenhadas para correlação próxima de zero); exposição agregada nunca
excede o limite configurado em nenhum cenário testado.

---

## 4. Integração com o estado real do projeto

```python
bot_breakout = Bot("breakout", "breakout_false_breakout", EstadoEstrategia.VALIDATION, ...)
bot_mean_reversion = Bot("mean_reversion", "mean_reversion_zscore", EstadoEstrategia.REJECTED, ...)
decisao = alocar_capital([bot_breakout, bot_mean_reversion])
```

Resultado real:

```
fracao_por_bot: {}
fracao_caixa: 1.0
- Bot 'breakout': estado VALIDATION -- NAO elegivel, 0% alocado.
- Bot 'mean_reversion': estado REJECTED -- NAO elegivel, 0% alocado.
- Nenhum bot elegivel ... 100% do capital em caixa. Isto e o comportamento
  CORRETO quando nenhuma estrategia passou pelos criterios de promocao
  da Fase 3, nao uma falha do Portfolio Manager.
```

**Isto é o resultado certo, não um resultado vazio por falta de dado.**
O Portfolio Manager está corretamente se recusando a arriscar capital
(mesmo fictício) em qualquer estratégia que não passou pelos critérios
objetivos da Fase 3 — essa é a prova de valor desta fase, mesmo sem
nenhuma alocação real ocorrendo hoje.

### 4.1 — Diagnóstico de correlação real (informativo, não usado para alocação hoje)

Correlação de Pearson entre os retornos por trade reais de breakout
(83 trades) e mean reversion (72 trades, mesmo período aproximado):

```
                breakout  mean_reversion
breakout        1.000000       -0.023345
mean_reversion -0.023345        1.000000
```

**Correlação praticamente zero (-0,02)** — confirma empiricamente a H2
registrada em `research/002-mean-reversion-zscore/hypothesis.md` (as 2
famílias foram desenhadas para serem conceitualmente opostas e, de
fato, não compartilham padrão de retorno). Isto é só um dado
diagnóstico — nenhuma das 2 recebe capital hoje (breakout VALIDATION,
mean reversion REJECTED), então esta baixa correlação não está sendo
"aproveitada" por nenhuma alocação real ainda.

---

## 5. O que este Portfolio Manager NÃO faz (limitações explícitas)

- **Não há mais de 1 bot elegível hoje para exercitar a alocação
  multi-estratégia com dado real** — a validação multi-bot é só
  sintética (seção 3). Quando (e se) uma 2ª estratégia alcançar
  `PAPER_TRADING`, a integração real passa a ter 2 bots de verdade.
- **Não reavalia `EstadoEstrategia` automaticamente** — se um bot em
  `PAPER_TRADING` degradar, este módulo não o move para `QUARANTINED`
  sozinho; isso exigiria chamar `engine/strategy_state.py` de novo
  (fora do escopo desta fase, mencionado no roadmap seção 9 como parte
  da autonomia operacional, Fase 7).
- **Alocação equal-weight é uma baseline, não um otimizador** — não
  pondera por Sharpe, volatilidade realizada, ou contribuição marginal
  de risco de cada bot (itens citados no roadmap seção 2, "avalia
  contribuição por bot") — ficam para quando houver bots elegíveis de
  verdade para justificar a complexidade adicional.
- **Correlação calculada por POSIÇÃO do trade, não por data real** — 2
  bots com número de trades diferente são truncados ao menor N e
  alinhados por ordem, não por data de calendário — simplificação
  documentada, não um alinhamento temporal real (ver docstring de
  `calcular_correlacoes`).
- **Nenhum caixa é "decidido" dinamicamente por sinal de mercado** — a
  fração em caixa hoje é sempre `1 - exposição_alocada`, não uma decisão
  ativa de "ficar em caixa porque o mercado está ruim" (isso seria uma
  camada adicional de julgamento, fora do escopo mecânico desta fase).

---

## 6. Resumo

Portfolio Manager + Risk Engine agregado implementado
(`engine/portfolio_manager.py`, 9 testes, 91 no total do projeto).
Escopo ajustado honestamente diante do achado da Fase 4b (nenhuma
estratégia em `PAPER_TRADING` ainda): arquitetura completa e testada com
dados sintéticos, integrada com o estado real do projeto — resultado
real é **100% caixa**, corretamente, porque nenhum bot passou pelos
critérios de promoção da Fase 3. Diagnóstico de correlação real entre
breakout e mean reversion confirma baixíssima correlação (-0,02),
coerente com o desenho conceitualmente oposto das 2 famílias — dado
informativo, não usado em alocação real hoje. Nenhuma alocação de
capital (nem fictício) ocorre sem passar pelo gate de estado da Fase 3.
