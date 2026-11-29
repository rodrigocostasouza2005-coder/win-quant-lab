# Correção Fase 1 — win-quant-lab V1

Data: 2026-11-29
Base: `docs/auditoria_v1_2026-11-29.md` (auditoria já aprovada por Rodrigo).
Escopo: apenas os itens aprovados na Fase 1 (circuit breaker do RiskAgent + metodologia do Sharpe). Nenhuma mudança de lógica de trading (breakout N=20, volume 1.2x, entradas/saídas/stops, parâmetros de risco).

**Nenhum commit foi feito.** Todas as mudanças estão no working tree, aguardando revisão.

---

## 1. Arquivos modificados

- `agents/risk_agent.py` — correção do bug do circuit breaker (`EstadoRisco.novo_dia()`).
- `engine/metrics.py` — correção da metodologia do Sharpe (`sharpe_ratio()` e `resumo_metricas()`).
- `engine/backtest.py` — `_salvar_resumo_json()` passa a série diária de equity para `sharpe_ratio()` e grava `sharpe_indisponivel_motivo`.
- `dashboard/app.py` — exibição do Sharpe tolerante a `None` ("indisponível"), rótulo atualizado para refletir a nova metodologia.
- `tests/test_risk_agent.py` (novo) — 6 testes do circuit breaker.

Arquivos **não** tocados (conforme restrição): `data/raw/*.parquet`, `agents/market_agent.py`, `agents/win_agent.py`, `agents/context_agent.py`, `agents/committee_agent.py`, `engine/montecarlo.py`, qualquer parâmetro de estratégia ou de risco (N=20, volume 1.2x, 1% por operação, 3% perda diária, 3 perdas consecutivas).

---

## 2. Bugs corrigidos

### 2.1 — Circuit breaker nunca revertido (`agents/risk_agent.py`, auditoria seção 2.1/3.1)

`EstadoRisco.novo_dia()` zerava `perda_do_dia` e `bloqueado_no_dia`, mas nunca `perdas_consecutivas`. Como nenhuma operação é aprovada com `perdas_consecutivas >= 3`, e a única outra forma de zerá-lo é um trade **ganhador** (que exige aprovação prévia), o bloqueio, uma vez disparado, nunca mais se revertia. A auditoria confirmou: primeiro veto em 2018-08-21, bloqueio ininterrupto até 2026 (110 sinais válidos vetados).

### 2.2 — Sharpe inflado por anualização incorreta (`engine/metrics.py`, auditoria seção 3.3)

O código calculava média/desvio dos retornos **por trade** e multiplicava por `sqrt(252)`, como se cada trade fosse 1 dia de pregão. A frequência real era de ~1,17 trades/ano, não 1/dia — isso inflava o Sharpe em ~14,7x (4,03 relatado vs. ~0,27 com anualização correta pela frequência real).

---

## 3. Correções realizadas

### 3.1 — `agents/risk_agent.py`

Antes:
```python
def novo_dia(self) -> None:
    self.perda_do_dia = 0.0
    self.bloqueado_no_dia = False
```

Depois:
```python
def novo_dia(self) -> None:
    """... (docstring explicando a correção e a garantia de idempotência) ..."""
    self.perda_do_dia = 0.0
    self.perdas_consecutivas = 0
    self.bloqueado_no_dia = False
```

A mensagem de motivo do veto ("bloqueado até o proximo dia") **não precisou mudar de texto** — ela já descrevia o comportamento pretendido; agora o código cumpre essa promessa.

Verificado que a chamada de `novo_dia()` já era determinística nos dois chamadores (nenhuma mudança adicional foi necessária neles):
- `engine/backtest.py:96-98`: chama `estado_risco.novo_dia()` sempre que `data_atual.normalize() != dia_anterior.normalize()`, a cada iteração do loop diário.
- `engine/simulate.py:78-80`: chama `estado_risco.novo_dia()` sempre que `data_referencia` salva em `sim_state.json` difere da data atual.

A função é idempotente por construção (sempre atribui os mesmos valores fixos — 0.0/0/False — nunca incrementa nem depende de estado anterior), então chamá-la duas vezes no mesmo "dia" nunca produz efeito diferente de chamá-la uma vez.

### 3.2 — `engine/metrics.py`

`sharpe_ratio()` passou a receber `equity_curve` (série diária completa, uma observação por dia avaliado pelo backtest, com retorno 0 nos dias sem trade) e calcular:

```
retorno_diario[t] = (equity[t] - equity[t-1]) / equity[t-1]
Sharpe = (média / desvio dos retornos diários) * sqrt(252)
```

Se `equity_curve` não for fornecida ou tiver menos de 2 pontos, a função retorna `None` (nunca inventa uma anualização alternativa) — o chamador (dashboard) exibe "indisponível". `engine/backtest.py` já produz e repassa essa série diária completa (um ponto de equity por dia do backtest, já existente em `ResultadoBacktest.equity_curve`), então, na prática, o Sharpe real do pipeline sempre consegue ser calculado pela nova metodologia.

`resumo_metricas()` foi ajustado para só usar a série diária real (se fornecida pelo chamador) no Sharpe — o fallback interno de equity (soma cumulativa por trade, usado só para o `max_drawdown` de conveniência) **não** alimenta o Sharpe, porque não é uma série diária.

### 3.3 — `engine/backtest.py` / `dashboard/app.py`

`_salvar_resumo_json()` agora chama `sharpe_ratio(trades, capital_inicial, resultado.equity_curve)` e grava `sharpe_indisponivel_motivo` (`None` quando o Sharpe foi calculado). O dashboard exibe "indisponível" se `sharpe_ratio` vier `null`, e o rótulo do metric foi atualizado para "Sharpe (série diária, anualizado)".

---

## 4. Testes criados (`tests/test_risk_agent.py`)

6 testes novos, todos focados em `agents/risk_agent.py` (`EstadoRisco`/`RiskAgent`):

1. `test_tres_perdas_consecutivas_bloqueiam_no_mesmo_dia` — 3 perdas seguidas (sem troca de dia) bloqueiam uma nova avaliação.
2. `test_vetado_enquanto_bloqueio_ativo_no_mesmo_dia` — múltiplas avaliações seguidas, ainda no mesmo dia, continuam vetadas.
3. `test_mudanca_de_dia_reseta_perdas_consecutivas_perda_do_dia_e_bloqueio` — `novo_dia()` zera os 3 campos (`perdas_consecutivas`, `perda_do_dia`, `bloqueado_no_dia`).
4. `test_depois_do_reset_volta_a_aprovar_setup_valido` — após o reset, um setup válido volta a ser aprovado normalmente.
5. `test_novo_dia_chamado_duas_vezes_e_idempotente_e_nao_abre_brecha` — chamar `novo_dia()` duas vezes produz o mesmo estado final que uma vez; e o reset nunca cria uma aprovação além do que as regras normais já permitiriam.
6. `test_reset_diario_nao_permite_ultrapassar_limite_de_perda_diaria` — o reset diário não "estica" o limite de 3% de perda diária; o limite (`LIMITE_PERDA_DIARIA`) continua o mesmo após o reset, só a contagem acumulada é zerada.

---

## 5. Resultado dos testes

```
14 passed in ~3-4s
```

Os 8 testes antigos continuam passando (7 em `tests/test_agents.py` + 1 em `tests/test_backtest.py`), mais os 6 novos de `tests/test_risk_agent.py` — 14 no total. Caches (`__pycache__`, `.pytest_cache`) foram limpos antes da execução.

---

## 6. Reexecução do backtest completo (pós-correção)

```
Decisoes avaliadas: 2156
Setups válidos detectados pelo WinAgent: 120  (compatível com os 120 que a auditoria já havia contado)
Trades executados: 120
Vetados: 0  (circuit_breaker: 0, perda_diaria: 0, confianca_baixa: 0)
```

**Achado crítico a reportar (ver seção 10) — todos os 120 setups válidos se tornaram trade, nenhum foi vetado pelo risco.**

---

## 7. Métricas novas

| Métrica | Valor novo |
|---|---|
| N trades | 120 |
| Win rate | 55,00% |
| Profit factor | 1,10 |
| Expectancy por trade | R$ 0,06 |
| Max drawdown | -0,19% |
| Maior sequência de perdas consecutivas | 5 |
| Sharpe (série diária completa, anualizado por sqrt(252)) | **0,089** |

Desempenho por regime de contexto: neutro (n=50, win rate 60%, PF 1,67), risk-off (n=14, win rate 64,3%, PF 0,62), risk-on (n=56, win rate 48,2%, PF 1,13).

### Metodologia do Sharpe usada

Série de retornos diários da equity simulada (`ResultadoBacktest.equity_curve`, 2.156 pontos — um por dia avaliado pelo backtest, não só dias de trade). Em dias sem trade, retorno = 0 (capital não muda); no dia em que o resultado de um trade é computado, o retorno reflete esse resultado sobre a equity do dia anterior. `Sharpe = (média/desvio dos retornos diários) * sqrt(252)`. Anualizar por `sqrt(252)` agora é correto porque a série usada é de fato diária — ao contrário da versão anterior, que tratava cada *trade* como 1 dia.

---

## 8. Monte Carlo (novo, 5.000 cenários, bootstrap sobre os 120 trades novos)

```
Retorno final acumulado -- p5: -0,41%  p50: +0,07%  p95: +0,54%
Drawdown máximo        -- p5: -0,54%  p50: -0,24%  p95: -0,10%
```

**Mesma ressalva da auditoria original continua válida**: reamostrar os 120 resultados reais 5.000 vezes não cria 5.000 observações independentes de novas condições de mercado — é a mesma distribuição empírica de 120 pontos sendo reordenada e repetida. É uma medida de sensibilidade à ordem dos trades observados, não uma prova de robustez da estratégia em cenários não vistos.

---

## 9. Comparação numérica explícita: antigo vs. novo

| Métrica | Antigo (bug) | Novo (corrigido) |
|---|---|---|
| N trades | 10 | 120 |
| Win rate | 50,0% | 55,0% |
| Profit factor | 1,82 | 1,10 |
| Expectancy por trade | R$ 0,31 | R$ 0,06 |
| Max drawdown | -0,022% | -0,19% |
| Sharpe reportado | 4,03 (metodologia por-trade × sqrt(252), inflado ~14,7x) | **0,089** (metodologia correta, série diária × sqrt(252)) |
| Período efetivamente coberto pelos trades | 7 meses (2018-01 a 2018-08, um único regime) | ~8,9 anos (2016-11 a 2026-11, todos os regimes do período) |
| Setups vetados pelo risco | 110 de 120 (circuit breaker, bug) | 0 de 120 (ver achado crítico, seção 10) |

A amostra cresceu de 10 para 120 trades e passou a cobrir quase 9 anos (vs. 7 meses concentrados em 2018), o que é a correção mais relevante em termos de representatividade histórica — mas o Profit Factor caiu de 1,82 para 1,10 e o Sharpe corrigido (0,089) confirma a suspeita da auditoria: o "edge" não é estatisticamente distinguível de zero (ver seção 11).

---

## 10. Achado crítico inesperado (reportado, não resolvido unilateralmente)

**O circuit breaker de "3 perdas consecutivas" e o limite de "perda diária de 3%" agora NUNCA vetam nenhuma operação no backtest histórico completo — 0 de 120 setups válidos foram vetados.** Isso não é um bug introduzido por mim nem uma correção de código incompleta; é uma consequência matemática inevitável de combinar dois elementos que eu não deveria alterar sem autorização:

1. **O que foi pedido na Fase 1** (e que implementei): `novo_dia()` deve resetar `perdas_consecutivas`, `perda_do_dia` e `bloqueado_no_dia` a cada transição de dia, de forma determinística.
2. **A arquitetura já existente e confirmada correta pela própria auditoria** (`engine/backtest.py:93-98`): o loop processa exatamente 1 decisão por dia (1 barra = 1 dia = no máximo 1 trade), e chama `estado_risco.novo_dia()` no **início** de cada iteração, **antes** de `risk_agent.decide()` ser avaliado para aquele dia.

Como todo dia do backtest é, por construção, um "novo dia" diferente do anterior (barras diárias, sem repetição de data), `novo_dia()` dispara em **toda** iteração, sempre antes da checagem de risco daquele dia. Isso significa que `perdas_consecutivas` é sempre zerado exatamente antes de ser lido por `decide()` — nunca sobrevive de um dia para o seguinte. Resultado: é matematicamente impossível, nesta estrutura (1 trade/dia), que 3 perdas em dias consecutivos sejam vistas acumuladas no momento da checagem — o contador já foi zerado antes de qualquer checagem do dia seguinte. Confirmei isso empiricamente: reexecutando o backtest completo, **todos os 120 setups válidos se tornaram trade, sem nenhum veto de nenhum tipo** (circuit_breaker: 0, perda_diaria: 0, confianca_baixa: 0).

Isto é logicamente consistente com a especificação literal pedida ("bloqueado até o próximo dia" = o bloqueio nunca deveria sobreviver à troca de dia) e com os testes unitários da seção 4 (que comprovam que o circuit breaker FUNCIONA corretamente dentro de um mesmo "dia", e é corretamente liberado na troca de dia) — mas, combinado com "1 trade por dia" do motor de backtest histórico, o circuit breaker de perdas consecutivas e o limite de perda diária **não têm, na prática, nenhum efeito possível** sobre o resultado do backtest histórico. Eles continuam plenamente funcionais e testados para qualquer uso futuro com múltiplas decisões por dia (ex: `engine/simulate.py` chamado várias vezes no mesmo dia, ou uma futura versão intraday).

**Não decidi sozinho mudar a ordem das chamadas em `engine/backtest.py`** (ex: resetar só ao *liberar* um bloqueio em vez de todo dia, ou mover o reset para o fim do dia) porque isso alteraria a semântica do RiskAgent além do que foi pedido na Fase 1 — exatamente o tipo de decisão que a "regra mais importante" desta tarefa me instruiu a não tomar por conta própria. Fica para Rodrigo decidir, com uma das opções possíveis sendo, por exemplo:
- Aceitar que, para este backtest diário de 1 trade/dia, o circuit breaker de perdas consecutivas é estruturalmente inerte (e documentar isso), já que o "dia" aqui coincide exatamente com "1 oportunidade de trade";
- Ou redefinir a regra para persistir `perdas_consecutivas` entre dias e resetá-la apenas no dia seguinte a um bloqueio efetivamente acionado (não todo dia) — o que seria uma mudança de lógica de risco e está fora do escopo autorizado desta Fase 1.

---

## 11. Limitações que ainda permanecem (fora do escopo desta Fase 1 — apenas listadas)

- Proxy `^BVSP` para o WIN (sem rolagem de contrato, sem ajuste diário B3, valor por ponto incompatível com o contrato real).
- Granularidade diária (sem dado intraday).
- Execução no mesmo candle que gera o sinal (entrada no fechamento do dia do sinal).
- Calendário de feriados: interseção pura de datas entre os 6 ativos descarta ~3,9% dos dias de pregão do WIN (feriados de outros mercados).
- Timezone naive em todos os índices (mistura fechamentos de fusos diferentes no "mesmo dia").
- RiskAgent binário (aprova com tamanho fixo de 1% ou veta) — sem tamanho de posição graduado por confiança/volatilidade.
- `ContextRead.detalhes` (raciocínio por-mercado dos 5 agentes globais) continua computado e nunca exposto na justificativa do comitê nem no dashboard.
- Holding não-determinístico em `engine/simulate.py` (depende de quando a função é chamada, não de uma barra fixa) — não foi alterado, conforme instrução explícita desta tarefa.
- Inconsistência entre capital corrente (dimensionamento da posição) e capital inicial fixo (base do limite de perda diária) em `engine/backtest.py:131-133`.
- **Novo item, descoberto nesta Fase 1 (ver seção 10)**: circuit breaker de perdas consecutivas e limite de perda diária são estruturalmente inertes no backtest histórico de 1 trade/dia — não vetam nenhuma operação, mesmo corrigidos.

---

## 12. Nota final sobre significância estatística — este backtest novo NÃO é prova de rentabilidade

Com os 120 trades novos (win rate 55,0%, PF 1,10, Sharpe 0,089):

- **Erro padrão do win rate** (binomial, n=120, p=0,55): `SE ≈ 4,54%`. Intervalo de confiança de 95% (Wilson): **~46,1% a ~63,6%**. O intervalo ainda inclui 50% — não é possível rejeitar estatisticamente a hipótese de que a estratégia não tem edge de direção.
- **Profit factor de 1,10** é modesto e, dado o tamanho da amostra e a dispersão dos resultados (desvio padrão de R$ 2,67 contra expectancy de R$ 0,06 por trade), está longe de ser estatisticamente distinguível de 1,0 (sem edge).
- **O Sharpe corrigido (0,089)** é baixo e consistente com a suspeita já levantada pela auditoria original: o "4,03" antigo era puramente um artefato de anualização incorreta, não evidência de uma estratégia com retorno ajustado ao risco relevante.
- **O Monte Carlo (seção 8)**, mesmo com 120 trades (12x mais que antes), continua sendo reamostragem da MESMA amostra empírica — não testa a estratégia contra cenários de mercado não observados.

**Este backtest novo (120 trades, ~8,9 anos, todas as correções aplicadas) não deve ser interpretado como prova de rentabilidade da estratégia.** A amostra é maior e mais representativa do que a anterior (que estava artificialmente restrita a 7 meses de 2018 por causa do bug do circuit breaker), mas o profit factor de 1,10 e o Sharpe de 0,089 — ambos modestos e com intervalos de confiança largos — são, no mínimo, tão compatíveis com "sem edge detectável" quanto com qualquer leitura otimista. Qualquer decisão de avançar para capital real deve continuar tratando estes números como um ponto de partida de pesquisa, não como validação.
