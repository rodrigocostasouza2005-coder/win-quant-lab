# Correção Fase 1b — circuit breaker com cooldown (win-quant-lab V1)

Data: 2026-11-29
Base: `docs/auditoria_v1_2026-11-29.md` (auditoria original) e
`docs/correcao_fase1_2026-11-29.md` (Fase 1, que corrigiu o bug do
circuit breaker e a metodologia do Sharpe, mas revelou um problema de
design: zerar `perdas_consecutivas` em TODO `novo_dia()` tornava o
circuit breaker logicamente inerte num backtest de 1 decisão/dia — 120
trades, 0 vetos). Esta Fase 1b implementa a decisão final do Rodrigo
sobre esse problema, discutida fora deste documento.

**Nenhum commit foi feito.** Todas as mudanças estão no working tree,
aguardando revisão.

---

## 1. Arquivos modificados nesta Fase 1b

- `agents/risk_agent.py` — redesenho do circuit breaker: contador de
  perdas persistente + cooldown de bloqueio desacoplado.
- `engine/backtest.py` — `EstadoRisco.novo_dia()` passa a receber a data
  atual; `registrar_resultado()` passa a receber o limite de perdas
  consecutivas do `RiskAgent`.
- `engine/simulate.py` — idem (novo_dia com data, registrar_resultado com
  limite) + persistência dos 2 novos campos de `EstadoRisco` em
  `sim_state.json`.
- `tests/test_risk_agent.py` — reescrito do zero: 8 testes novos cobrindo
  o cooldown (os 6 testes da Fase 1, que validavam o comportamento
  "resetar tudo todo dia", não se aplicam mais ao novo design e foram
  substituídos, não apenas complementados).
- `docs/research_log.md` — números e explicação atualizados para esta
  versão final; a frase "sinal raro" (identificada como factualmente
  incorreta pela auditoria) foi removida.

Arquivos **não** tocados (conforme restrição): `data/raw/*.parquet`,
`agents/market_agent.py`, `agents/win_agent.py`, `agents/context_agent.py`,
`agents/committee_agent.py`, `engine/montecarlo.py`, `engine/metrics.py`
(inalterado nesta fase — a correção do Sharpe já foi feita na Fase 1 e
não precisou mudar aqui), N=20, volume 1.2x, 1% por operação, 3% perda
diária, 3 perdas consecutivas, cooldown de 1 dia (nenhum parâmetro de
risco teve seu VALOR alterado, só a mecânica de como o bloqueio é
derivado).

---

## 2. O problema de design (contexto, recapitulado)

A Fase 1 corrigiu o bug original (circuit breaker nunca revertia —
bloqueio permanente após a 1ª sequência de 3 perdas) fazendo
`EstadoRisco.novo_dia()` zerar `perdas_consecutivas` todo dia. Isso
funcionou — testes passaram, nenhum bloqueio permanente — mas como o
motor de backtest avalia exatamente 1 decisão por dia e chama
`novo_dia()` no início de toda iteração (sempre antes de `decide()`), o
contador é **sempre** zerado antes de qualquer checagem do dia seguinte.
Resultado: é matematicamente impossível, nessa estrutura, que 3 perdas em
dias consecutivos sejam vistas acumuladas no momento da checagem — o
circuit breaker nunca mais tinha efeito algum (0 vetos em 120 trades).

Decisão final do Rodrigo (implementada aqui): separar duas coisas que a
V1 original misturava em um único contador:

1. **`perdas_consecutivas`** — um contador que mede a SEQUÊNCIA de
   perdas, e que só faz sentido se **persistir** entre dias (senão nunca
   acumula nada).
2. **A duração do bloqueio** — que precisa ser limitada no tempo (senão
   recria o deadlock da V1 original: se o bloqueio dependesse só do
   contador, e nenhum trade pudesse ocorrer enquanto bloqueado, nunca
   haveria trade vencedor para resetá-lo, e travaria para sempre de
   novo).

A solução: um **cooldown fixo de exatamente 1 dia**, controlado por um
campo novo e independente (`dias_bloqueio_restantes`), disparado toda vez
que uma perda leva o contador a atingir o limite (3) e não há cooldown já
ativo. `bloqueado_no_dia` passa a ser sempre **derivado** desse cooldown,
nunca mais checado diretamente contra `perdas_consecutivas >= limite`
dentro de `decide()`.

---

## 3. Design implementado

### 3.1 — `EstadoRisco` (antes / Fase 1 → depois / Fase 1b)

Antes (Fase 1):
```python
@dataclass
class EstadoRisco:
    perdas_consecutivas: int = 0
    perda_do_dia: float = 0.0
    bloqueado_no_dia: bool = False

    def registrar_resultado(self, resultado_fracao_capital: float) -> None:
        if resultado_fracao_capital < 0:
            self.perdas_consecutivas += 1
            self.perda_do_dia += -resultado_fracao_capital
        else:
            self.perdas_consecutivas = 0

    def novo_dia(self) -> None:
        self.perda_do_dia = 0.0
        self.perdas_consecutivas = 0   # <- isto torna o circuit breaker inerte
        self.bloqueado_no_dia = False
```

Depois (Fase 1b):
```python
@dataclass
class EstadoRisco:
    perdas_consecutivas: int = 0
    perda_do_dia: float = 0.0
    bloqueado_no_dia: bool = False
    dias_bloqueio_restantes: int = 0   # cooldown, campo novo
    ultima_data_processada: str | None = None  # guarda de idempotencia

    def registrar_resultado(
        self,
        resultado_fracao_capital: float,
        limite_perdas_consecutivas: int = LIMITE_PERDAS_CONSECUTIVAS,
    ) -> None:
        if resultado_fracao_capital < 0:
            self.perdas_consecutivas += 1
            self.perda_do_dia += -resultado_fracao_capital
            if self.perdas_consecutivas >= limite_perdas_consecutivas and self.dias_bloqueio_restantes == 0:
                self.dias_bloqueio_restantes = DIAS_COOLDOWN_CIRCUIT_BREAKER  # = 1
                self.bloqueado_no_dia = True
        else:
            self.perdas_consecutivas = 0   # só um trade VENCEDOR zera o contador

    def novo_dia(self, data) -> None:
        chave = _chave_dia(data)
        if self.ultima_data_processada == chave:
            return  # idempotente: mesma data, no-op
        self.ultima_data_processada = chave

        self.perda_do_dia = 0.0                        # sempre reseta
        if self.dias_bloqueio_restantes > 0:
            self.bloqueado_no_dia = True                # este dia AINDA conta como bloqueado
            self.dias_bloqueio_restantes -= 1           # consome o cooldown
        else:
            self.bloqueado_no_dia = False
        # perdas_consecutivas NUNCA e resetado aqui
```

### 3.2 — `RiskAgent.decide()` (antes / depois)

Antes:
```python
if estado.perdas_consecutivas >= self.limite_perdas_consecutivas:
    return RiskDecision(aprovado=False, tamanho=0.0, motivo=(
        f"circuit breaker: {estado.perdas_consecutivas} perdas consecutivas "
        f">= limite ({self.limite_perdas_consecutivas}); bloqueado até o proximo dia"))
```

Depois:
```python
if estado.bloqueado_no_dia:
    return RiskDecision(aprovado=False, tamanho=0.0, motivo=(
        f"circuit breaker ativo: {estado.perdas_consecutivas} perdas consecutivas "
        f"(limite {self.limite_perdas_consecutivas}); bloqueado por cooldown de "
        f"{DIAS_COOLDOWN_CIRCUIT_BREAKER} dia ({estado.dias_bloqueio_restantes} "
        "dia(s) restante(s) de cooldown)"))
```

A checagem agora usa **apenas** `bloqueado_no_dia` (derivado do
cooldown) — nunca mais `perdas_consecutivas >= limite` diretamente. A
mensagem de motivo não promete mais "até o próximo dia" de forma vaga;
ela declara a duração real do cooldown e quantos dias restam.

### 3.3 — Pontos de chamada (`engine/backtest.py`, `engine/simulate.py`)

```python
# backtest.py — antes: estado_risco.novo_dia()
#              depois:
estado_risco.novo_dia(data_atual)
...
# antes: estado_risco.registrar_resultado(resultado_fracao_capital_total)
# depois:
estado_risco.registrar_resultado(resultado_fracao_capital_total, risk_agent.limite_perdas_consecutivas)
```

```python
# simulate.py — restauração do estado persistido ganhou os 2 campos novos,
# e as mesmas duas chamadas (novo_dia/registrar_resultado) foram ajustadas
# da mesma forma que no backtest.
estado_risco = EstadoRisco(
    perdas_consecutivas=estado_risco_dict.get("perdas_consecutivas", 0),
    perda_do_dia=estado_risco_dict.get("perda_do_dia", 0.0),
    bloqueado_no_dia=estado_risco_dict.get("bloqueado_no_dia", False),
    dias_bloqueio_restantes=estado_risco_dict.get("dias_bloqueio_restantes", 0),
    ultima_data_processada=estado_risco_dict.get("ultima_data_processada"),
)
...
estado_risco.novo_dia(data_atual_str)
...
estado_risco.registrar_resultado(resultado_capital / capital_inicial, risk_agent.limite_perdas_consecutivas)
```

### 3.4 — Resultado esperado, verificado passo a passo

Dia D (3ª perda consecutiva) → `registrar_resultado` dispara o cooldown
(`dias_bloqueio_restantes=1`, `bloqueado_no_dia=True`) — bloqueia o resto
de D. Dia D+1 → `novo_dia(D+1)`: como `dias_bloqueio_restantes>0` antes
do decremento, `bloqueado_no_dia=True` para D+1 também, e só depois disso
o cooldown decrementa para 0. Dia D+2 → `novo_dia(D+2)`:
`dias_bloqueio_restantes==0`, `bloqueado_no_dia=False` — desbloqueado.
Se a operação de D+2 perder (contador ainda ≥3), dispara outro cooldown
imediatamente (bloqueia D+3). Se vencer, `perdas_consecutivas` zera e não
há cooldown novo até uma nova sequência de 3 perdas do zero. Esse
comportamento exato está coberto pelos testes 1–5 abaixo.

---

## 4. Testes (`tests/test_risk_agent.py`, 8 testes, todos substituindo os 6 da Fase 1)

1. `test_1_tres_perdas_consecutivas_disparam_cooldown_no_dia_do_gatilho` —
   3 perdas seguidas disparam o cooldown e bloqueiam o resto do dia do
   gatilho.
2. `test_2_dia_seguinte_ao_gatilho_ainda_esta_bloqueado` — o dia seguinte
   (D+1) ainda está bloqueado (o cooldown de 1 dia "gasta" esse dia).
3. `test_3_dois_dias_depois_do_gatilho_volta_a_avaliar_normalmente` — D+2
   está desbloqueado e volta a aprovar normalmente.
4. `test_4_perda_pos_cooldown_com_contador_ainda_no_limite_dispara_novo_cooldown`
   — se a 1ª operação pós-cooldown perde (contador ainda ≥ limite), um
   NOVO cooldown de 1 dia é disparado imediatamente.
5. `test_5_vitoria_pos_cooldown_zera_contador_e_nao_dispara_cooldown_novo`
   — se a 1ª operação pós-cooldown vence, `perdas_consecutivas` zera e
   nenhum cooldown novo ocorre até uma nova sequência de 3 perdas do
   zero.
6. `test_6_novo_dia_chamado_duas_vezes_com_mesma_data_e_idempotente` —
   chamar `novo_dia()` duas vezes com a MESMA data não decrementa
   `dias_bloqueio_restantes` duas vezes nem muda o estado.
7. `test_7_perda_do_dia_sempre_reseta_a_cada_novo_dia_independente_do_cooldown`
   — `perda_do_dia` continua resetando todo dia, mesmo com o cooldown
   ainda em vigor.
8. `test_8_limite_de_perda_diaria_continua_funcionando_como_antes` — o
   limite de perda diária (3%) não foi afetado por esta mudança: veto só
   no dia, resolvido no próximo `novo_dia()`.

### Resultado (`pytest tests/ -v`, após limpar `__pycache__`/`.pytest_cache`)

```
tests/test_agents.py::test_market_agent_tendencia_alta_clara PASSED
tests/test_agents.py::test_market_agent_tendencia_baixa_clara PASSED
tests/test_agents.py::test_market_agent_vol_regime_alta_com_volatilidade_artificial PASSED
tests/test_agents.py::test_context_agent_cinco_leituras_favoraveis_risk_on PASSED
tests/test_agents.py::test_context_agent_leituras_mistas_registra_divergencia PASSED
tests/test_agents.py::test_committee_agent_nunca_aprova_quando_risco_veta PASSED
tests/test_agents.py::test_market_agent_erro_com_historico_insuficiente PASSED
tests/test_backtest.py::test_backtest_roda_sem_quebrar_e_gera_colunas_esperadas PASSED
tests/test_risk_agent.py::test_1_tres_perdas_consecutivas_disparam_cooldown_no_dia_do_gatilho PASSED
tests/test_risk_agent.py::test_2_dia_seguinte_ao_gatilho_ainda_esta_bloqueado PASSED
tests/test_risk_agent.py::test_3_dois_dias_depois_do_gatilho_volta_a_avaliar_normalmente PASSED
tests/test_risk_agent.py::test_4_perda_pos_cooldown_com_contador_ainda_no_limite_dispara_novo_cooldown PASSED
tests/test_risk_agent.py::test_5_vitoria_pos_cooldown_zera_contador_e_nao_dispara_cooldown_novo PASSED
tests/test_risk_agent.py::test_6_novo_dia_chamado_duas_vezes_com_mesma_data_e_idempotente PASSED
tests/test_risk_agent.py::test_7_perda_do_dia_sempre_reseta_a_cada_novo_dia_independente_do_cooldown PASSED
tests/test_risk_agent.py::test_8_limite_de_perda_diaria_continua_funcionando_como_antes PASSED

16 passed in 2.37s
```

Os 10 testes anteriores (7 de `test_agents.py` + 1 de `test_backtest.py`
+ os 2 que não mudaram de nome/comportamento) continuam passando. Os 6
testes da Fase 1 em `tests/test_risk_agent.py` foram **substituídos**
(não apenas complementados) porque validavam explicitamente o
comportamento "resetar `perdas_consecutivas` todo `novo_dia()`", que não
existe mais neste design.

---

## 5. Reexecução do backtest completo (pós-correção Fase 1b)

```
Decisoes avaliadas: 2156
Setups válidos detectados pelo WinAgent: 120
Trades executados: 120
Vetados: 0  (circuit_breaker: 0, perda_diaria: 0, confianca_baixa: 0)
```

### 5.1 — Achado importante: por que ainda são 0 vetos (não é um bug)

Diferente da Fase 1 (onde 0 vetos era consequência de um circuit breaker
**logicamente inerte** — o contador nunca sobrevivia a uma troca de dia),
nesta Fase 1b o circuit breaker **funciona corretamente e dispara
várias vezes** durante a rodada — confirmei isso instrumentando o
backtest e observando `perdas_consecutivas`/`dias_bloqueio_restantes`
mudarem exatamente como os testes unitários preveem, nas seguintes
sequências de perdas (3 ou mais consecutivas, medidas na ordem real dos
120 trades):

```
trade #9  (2018-08-03): perdas_consecutivas chega a 3 -> cooldown dispara. Próximo trade válido: 18 dias depois.
trade #10 (2018-08-21): chega a 4 -> cooldown dispara de novo. Próximo trade válido: 31 dias depois.
trade #11 (2018-09-21): chega a 5 -> cooldown dispara de novo. Próximo trade válido: 11 dias depois.
trade #39 (2021-02-22): chega a 3 -> cooldown dispara. Próximo trade válido: 4 dias depois.
trade #40 (2021-02-26): chega a 4 -> cooldown dispara de novo. Próximo trade válido: 46 dias depois.
trade #63 (2023-01-12): chega a 3 -> cooldown dispara. Próximo trade válido: 47 dias depois.
trade #92 (2024-12-18): chega a 3 -> cooldown dispara. Próximo trade válido: 43 dias depois.
trade #93 (2025-01-30): chega a 4 -> cooldown dispara de novo. Próximo trade válido: 15 dias depois.
```

Em **todos** esses 8 episódios, o cooldown de 1 dia já havia se esgotado
muito antes do próximo setup válido aparecer — o menor gap observado
(2021-02-22 → 02-26) é de 4 dias corridos, sempre maior que a duração do
cooldown (1 dia). Isso acontece porque o `novo_dia()` é chamado (e
decrementa o cooldown) em **todo dia corrido** do backtest — incluindo
os dias sem nenhum sinal válido do WIN — enquanto o setup de
breakout+volume dispara esparsamente (~13,3x/ano em média, confirmado
pela auditoria original). Ou seja: um cooldown medido em DIAS CORRIDOS
sempre expira antes do próximo trade-candidato aparecer, dado que os
sinais nunca ocorrem em dias corridos consecutivos neste dataset de 8,7
anos.

**Isto não é um bug de implementação** — os 8 testes unitários
comprovam que o cooldown funciona exatamente como especificado em
isolamento (bloqueia o dia do gatilho + o dia seguinte, libera no dia
depois, dispara de novo se necessário, idempotente por data). É uma
consequência estrutural de combinar "cooldown de exatamente 1 dia
corrido" (parâmetro que esta tarefa instruiu a não alterar) com "sinais
esparsos" (também fora do escopo desta correção) neste dataset
histórico específico. Diferente da V1 original (bloqueio permanente, bug
genuíno) e diferente da Fase 1 (contador inerte, bug de design), aqui o
circuit breaker é funcional e correto, mas sem efeito prático *nesta
amostra*, porque nenhuma janela real de 2 setups válidos consecutivos no
histórico é mais curta que o cooldown configurado.

**Isto não foi "corrigido" nem contornado unilateralmente** (ex: não
mudei a unidade do cooldown de "dias corridos" para "próxima avaliação
de sinal", nem aumentei a duração do cooldown) porque qualquer uma dessas
mudanças alteraria um parâmetro ou uma semântica que esta tarefa
explicitamente não autorizou a tocar ("cooldown é 1 dia, não mude esse
número"). Fica reportado para o Rodrigo decidir se isso é aceitável como
está (circuit breaker corretamente implementado e testado, mas sem efeito
neste dataset específico) ou se motiva uma nova decisão de design (fora
do escopo desta Fase 1b).

---

## 6. Métricas finais (idênticas à Fase 1, pois o conjunto de 120 trades executados é o mesmo — nenhum veto novo mudou quais trades ocorreram)

| Métrica | Valor |
|---|---|
| N trades | 120 |
| Win rate | 55,00% |
| Profit factor | 1,10 |
| Expectancy por trade | R$ 0,06 |
| Max drawdown | -0,19% |
| Maior sequência de perdas consecutivas | 5 |
| Sharpe (série diária completa, anualizado por sqrt(252)) | 0,089 |

Desempenho por regime: neutro (n=50, win rate 60,00%, PF 1,67), risk-off
(n=14, win rate 64,29%, PF 0,62), risk-on (n=56, win rate 48,21%, PF
1,13).

## 7. Monte Carlo (5.000 cenários, bootstrap sobre os 120 trades)

```
Retorno final acumulado -- p5: -0,41%  p50: +0,07%  p95: +0,54%
Drawdown máximo        -- p5: -0,54%  p50: -0,24%  p95: -0,10%
```

Mesma ressalva de sempre: reamostragem da mesma distribuição empírica de
120 pontos, não evidência de robustez contra cenários não vistos.

---

## 8. Comparação explícita: V1 original → Fase 1 → Fase 1b

| Métrica | V1 original (bug) | Fase 1 (reset diário) | Fase 1b (cooldown) |
|---|---|---|---|
| Comportamento do circuit breaker | bloqueio permanente após a 1ª sequência de 3 perdas | logicamente inerte (contador nunca sobrevive a 1 dia) | funcional e testado; dispara 8x na rodada histórica, mas sem efeito no conjunto final de trades deste dataset |
| N trades | 10 | 120 | 120 |
| Setups válidos vetados por circuit breaker | 110 de 120 | 0 de 120 | 0 de 120 (por razão estrutural distinta, ver seção 5.1) |
| Win rate | 50,0% | 55,0% | 55,0% |
| Profit factor | 1,82 | 1,10 | 1,10 |
| Expectancy por trade | R$ 0,31 | R$ 0,06 | R$ 0,06 |
| Max drawdown | -0,022% | -0,19% | -0,19% |
| Sharpe reportado | 4,03 (metodologia inflada ~14,7x) | 0,089 (metodologia correta) | 0,089 (metodologia correta, inalterada) |
| Período coberto pelos trades | 7 meses (2018-01 a 2018-08) | ~8,9 anos (2016-11 a 2026-11) | ~8,9 anos (2016-11 a 2026-11) |

As métricas de Fase 1b são numericamente idênticas às da Fase 1 porque o
conjunto de 120 trades executados não mudou (0 vetos em ambas, embora por
razões diferentes). A diferença real desta Fase 1b não está nos números —
está na correção do *mecanismo*: o circuit breaker agora é um design
coerente e testado (contador persistente + cooldown desacoplado), em vez
de um bug (V1) ou de uma regra inadvertidamente inerte (Fase 1).

---

## 9. Validação ponta-a-ponta

- `pytest tests/ -v` (após limpar `__pycache__`/`.pytest_cache`): **16
  passed**.
- `python -m engine.backtest`: roda sem erro, grava
  `data/processed/backtest_summary.json` (incluindo Monte Carlo).
- `streamlit run dashboard/app.py --server.headless true`: subiu, `curl`
  retornou **HTTP 200**, processo encerrado em seguida.
- `python -m engine.simulate` executado **2 vezes consecutivas**: sem
  erro em nenhuma das duas; `sim_state.json` ficou idêntico nas duas
  execuções (mesma data de referência em ambas as chamadas, sem posição
  aberta, sem duplicar nem quebrar estado) — inclui os 2 campos novos de
  `EstadoRisco` (`dias_bloqueio_restantes`, `ultima_data_processada`)
  persistidos corretamente.

---

## 10. Nota final sobre significância estatística — Fase 1b não é prova de rentabilidade

Com os 120 trades (idênticos à Fase 1, win rate 55,0%, PF 1,10, Sharpe
0,089):

- **Erro padrão do win rate** (binomial, n=120, p=0,55): IC 95% (Wilson)
  = **46,08% a 63,61%**. O intervalo ainda inclui 50% — não é possível
  rejeitar estatisticamente a hipótese de que a estratégia não tem edge
  de direção.
- **Sharpe por trade (não anualizado) = 0,0234.** Erro padrão (Lo, 2002,
  `SE ≈ sqrt((1+0,5·SR²)/n)`) = **0,0913**. IC 95% ≈ **-0,156 a +0,202** —
  inclui zero com folga. Não é possível distinguir esse Sharpe de um
  edge nulo com esta amostra.
- **O Monte Carlo (seção 7)**, mesmo com 120 trades, continua sendo
  reamostragem da MESMA amostra empírica — não testa a estratégia contra
  cenários de mercado não observados.
- **O circuit breaker corrigido não altera essa conclusão**: mesmo
  funcionando corretamente (seção 5), ele não vetou nenhum trade nesta
  amostra específica, então a fragilidade estatística documentada na
  auditoria original e na Fase 1 permanece integralmente válida aqui.

**Este resultado (120 trades, ~8,9 anos, circuit breaker corrigido e
testado) não deve ser interpretado como prova de rentabilidade da
estratégia.** É, no máximo, um ponto de partida de pesquisa mais
representativo do que a rodada original com bug (que cobria só 7 meses
de um único regime de 2018) — não uma validação.

---

## 11. Achado que exige decisão do Rodrigo (não resolvido unilateralmente)

Ver seção 5.1: o circuit breaker, agora corretamente implementado e
testado em isolamento, não produziu nenhum veto no backtest histórico
completo porque o cooldown de 1 dia corrido sempre expira antes do
próximo setup válido aparecer (gap mínimo real observado: 4 dias
corridos; sinais esparsos, ~13x/ano). Isso é consistente com a
especificação exata desta tarefa (cooldown de exatamente 1 dia, sem
relaxar parâmetros), mas significa que — *nesta versão do pipeline, com
este dataset* — o circuit breaker de perdas consecutivas continua sem
efeito prático sobre quais trades são executados, ainda que por um
motivo estrutural genuíno (e não por um bug) desta vez. Não alterei a
unidade do cooldown (dias corridos → próxima avaliação de sinal) nem sua
duração, pois isso estaria fora do escopo autorizado. Fica para o
Rodrigo decidir se isso é aceitável como está, documentado como
limitação conhecida, ou se motiva uma futura revisão de design (fora do
escopo desta Fase 1b).

## 12. Limitações que permanecem (fora do escopo desta Fase 1b)

Mesma lista da Fase 1 (seção 11 de `docs/correcao_fase1_2026-11-29.md`),
sem alteração: proxy `^BVSP`, granularidade diária, execução no mesmo
candle do sinal, calendário de feriados na interseção de datas, timezone
naive, RiskAgent binário (sem tamanho de posição graduado),
`ContextRead.detalhes` não exposto, holding não-determinístico em
`engine/simulate.py`, inconsistência capital corrente vs. capital inicial
no dimensionamento. Acrescenta-se apenas o item da seção 11 acima.
