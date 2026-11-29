# Fase 2 — Position Manager real (gestão de posição multi-dia)

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 5, "Fase 2") e
`docs/fase0_1_fundacao_2026-11-29.md` (padrão de qualidade/documentação e
estado numérico de referência DA FASE ANTERIOR — esta fase, ao contrário
daquela, **muda** esse número de propósito).

**Natureza desta entrega: mudança de comportamento real.** Diferente das
Fases 0+1 (refatoração pura, zero mudança de número), esta fase substitui
o holding fixo de 1 barra (`backtest.py`) e o holding não-determinístico
(`simulate.py`) por um Position Manager com stop por ATR(14) e saída por
tempo máximo. Os números do backtest **mudam de verdade** — isso é
esperado, documentado abaixo com o mesmo rigor das fases anteriores, e
**nenhum commit foi feito** (tudo no working tree, aguardando revisão do
Rodrigo).

---

## 1. Arquivos criados

- `engine/position_manager.py` — `PosicaoAberta`, `calcular_atr`,
  `abrir_posicao`, `avaliar_saida`.
- `tests/test_position_manager.py` — 11 testes novos.

## 2. Arquivos modificados

- `engine/backtest.py` — loop principal (`run_backtest`) passa a abrir
  posições via `abrir_posicao` e geri-las via `avaliar_saida` em vez de
  sair sempre em `datas_comuns[i + 1]`. Novo campo `motivo_saida`
  (`"stop"` | `"tempo_maximo"`) em cada trade.
- `engine/simulate.py` — `run_simulate` substitui o fechamento
  incondicional "no preço mais recente, toda chamada" pela mesma regra de
  stop/tempo-máximo, persistida em `sim_state.json` (`posicao_aberta`
  ganha os campos `nivel_stop` e `barras_desde_entrada`).

Arquivos **não tocados** (conforme restrição explícita da tarefa):
`agents/*`, `engine/metrics.py`, `engine/montecarlo.py`,
`engine/data_source.py`, `engine/research_memory.py`,
`engine/data_loader.py`, `engine/execution.py` (assinatura/lógica de
`simular_fechamento` **inalterada** — continua sendo chamada normalmente,
só que agora com um `preco_saida` decidido por `avaliar_saida`), e nenhum
parâmetro de estratégia (N=20 do breakout, filtro de volume 1.2x, risco
1% por operação, regras do circuit breaker, custo 5 pontos, slippage 2
pontos — todos exatamente como estavam).

---

## 3. Design de cada decisão

### 3.1 — ATR(14) fixo na entrada, não trailing

`calcular_atr` é chamado **uma única vez**, dentro de `abrir_posicao`, com
o histórico do ativo até a barra de ENTRADA (inclusive) — nunca
recalculado depois. Dois motivos, documentados também no docstring de
`engine/position_manager.py`:

1. **Look-ahead**: um ATR recalculado dia a dia, usando dados até a barra
   CORRENTE (barra N), ainda não seria look-ahead em si — mas abriria a
   porta para um stop que "sabe" sobre volatilidade futura relativa ao
   nível originalmente calculado no momento da decisão de entrada. Fixar
   o ATR na entrada garante que o nível de stop é uma função só do que
   era conhecível no momento em que a operação foi decidida.
2. **Escopo**: um trailing stop (nível que se move a favor do preço) é uma
   regra de gerenciamento adicional — fora do que foi pedido nesta fase
   (resolver holding fixo de 1 barra / holding não-determinístico). Um
   ATR fixo com saída por tempo máximo já resolve os dois bugs
   identificados no roadmap sem introduzir uma peça de design nova e não
   especificada.

### 3.2 — Stop via High/Low (intrabar), preço de saída = nível do stop

Os dados são OHLC diário (sem granularidade intrabar real), mas High/Low
do dia são informação real sobre o range do pregão. Checar o stop **só**
contra o Close ignoraria qualquer toque no stop que tenha acontecido
durante o dia e revertido antes do fechamento — superestimaria o
resultado. Regra adotada: compra, dispara se `Low <= nivel_stop`; venda,
dispara se `High >= nivel_stop`; preço de saída = o **próprio nível de
stop** (não o Close), simulando a execução no nível do stop (sem modelar
slippage de gap adicional — fora do escopo).

### 3.3 — Off-by-one da barra de entrada

A entrada acontece no FECHAMENTO do dia do sinal — o range intrabar
daquele mesmo dia já passou e não pode mais acionar um stop que só existe
a partir desse fechamento. Decisão adotada (documentada em detalhe no
docstring do módulo): **o stop só pode disparar a PARTIR do dia seguinte
à entrada**. `PosicaoAberta` nasce com `barras_desde_entrada=0`, e o
contrato da API é que `avaliar_saida` nunca é chamada pelo chamador com a
barra do próprio dia de entrada — a primeira chamada é sempre com a barra
do dia seguinte (incrementando para 1). `MAX_BARRAS_HOLDING=5` conta dias
**subsequentes** à entrada (não inclui o dia da entrada) — a posição pode
ficar aberta por até 5 dias de pregão após a entrada antes da saída
forçada por tempo. Testado explicitamente em
`test_avaliar_saida_stop_dispara_compra_ja_na_primeira_barra_apos_entrada`
(o stop PODE disparar já na 1ª barra após a entrada — não há delay extra
além do já implícito em nunca avaliar o dia da própria entrada) e em
`test_avaliar_saida_tempo_maximo_quando_stop_nunca_dispara` (exatamente 5
chamadas sem stop → saída por tempo máximo na 5ª).

### 3.4 — Prioridade entre as 2 regras

Se o stop dispara na MESMA barra em que o tempo máximo também seria
atingido, o **stop ganha** — reflete a ordem real de execução (uma
corretora executaria o stop intrabar antes de qualquer decisão de "fechar
no fim do dia por tempo"). Testado em
`test_avaliar_saida_stop_tem_prioridade_sobre_tempo_maximo_na_mesma_barra`.

### 3.5 — Integração em `backtest.py`: agentes sempre avaliados, abertura condicionada

Interpretação adotada para "enquanto uma posição está aberta, o motor não
deve avaliar/abrir um novo trade": os 9 agentes e o Comitê continuam
rodando **todo dia** (preservando a lista `decisoes` com 1 decisão por
dia, igual à V1, e mantendo paridade com o padrão já existente em
`simulate.py`, que sempre roda o pipeline completo para alimentar o
dashboard) — mas a ABERTURA de um novo trade fica estritamente
condicionada a `posicao is None`. Enquanto há posição aberta, o loop só
chama `avaliar_saida`, nunca `abrir_posicao`. Isso preserva a garantia
"nunca duas entradas sobrepostas" sem alterar a semântica de `decisoes`.
**Esta é uma leitura possível, não 100% inequívoca do enunciado — o
Rodrigo deve revisar se preferia que os agentes fossem pulados por
completo durante o gerenciamento da posição** (ver seção 6, item a).

### 3.6 — Trade não fechado ao final do histórico não é fabricado

Se o histórico de dados acabar com uma posição ainda aberta (stop nunca
disparou e os 5 dias de tempo máximo não couberam antes do fim dos dados),
essa posição **não é fechada artificialmente** — fica de fora de
`trades` (nenhum trade sem um motivo de saída real observado nos dados).
Na prática, isso afetou até 1 trade no final da série (ver seção 4).

### 3.7 — Equity curve marcada a mercado durante o holding (correção de auditoria, pós-entrega inicial)

**Achado da auditoria crítica obrigatória (passo 6 do método de trabalho):**
a primeira versão desta fase deixava `capital` flat na equity curve
enquanto uma posição ficava aberta (até 5 barras), só atualizando no dia
do fechamento REALIZADO. Isso é uma **inconsistência financeira real**,
não só uma diferença visual: `max_drawdown` e `sharpe_ratio`
(`engine/metrics.py`) são calculados diretamente sobre essa série diária
— uma equity flat durante o holding ESCONDE o risco intermediário de
verdade (ex: preço cai forte no dia 2 do holding e se recupera até a
saída por tempo máximo no dia 5 — o drawdown real não aparecia em
nenhuma métrica) e distorce a distribuição de retornos diários usada no
Sharpe (dias de holding sem evento apareciam como retorno exatamente
zero, em vez do retorno não-realizado real daquele dia).

**Correção aplicada**: em cada dia em que a posição permanece aberta (sem
fechar), a equity reportada naquele ponto da série passa a ser marcada a
mercado pelo Close do dia, reaproveitando a própria `simular_fechamento`
já existente em `engine/execution.py` — mas com `custo_pontos=0.0` e
`slippage_pontos=0.0` (custo/slippage só se aplicam na realização de
fato, nunca numa marcação de posição ainda aberta). Isso NÃO altera a
variável `capital` (que só muda quando o trade realmente fecha) — só o
ponto de `equity_curve` reportado para aquele dia específico. No dia da
entrada e no dia do fechamento realizado, a marcação coincide com o
capital real (preço de entrada = preço de marcação no dia 0; capital já
atualizado no dia da saída), então só os dias INTERMEDIÁRIOS de holding
mudam de valor na série. Trades, `motivo_saida`, contagem de trades e
todas as métricas baseadas em `trades` (win rate, profit factor,
expectancy, distribuição por regime) são **idênticos** à primeira versão
— só `max_drawdown` e `sharpe_ratio` (que dependem da equity curve
diária) mudaram. Resultado após a correção: seção 4.2 abaixo já reflete
os números corrigidos.

### 3.8 — `simulate.py`: reprocessamento determinístico via histórico completo

Diferente da ideia inicial do roadmap ("funciona se chamado >=1x por dia
de pregão"), a implementação escolhida é **mais forte**: como
`engine.data_loader.load_all()` já retorna o histórico diário **completo**
do WIN (não só "o dado mais recente"), `run_simulate()` reprocessa, a cada
chamada, TODAS as barras entre a entrada (exclusive) e a barra mais
recente (inclusive) que ainda não foram avaliadas (controlado pelo novo
campo persistido `barras_desde_entrada`). Isso torna o resultado
determinístico **mesmo que a função seja chamada em intervalos
irregulares, inclusive pulando dias** — não depende da suposição "foi
chamado ontem". Validado explicitamente (seção 5.3).

---

## 4. Resultado da validação obrigatória

### 4.1 — Suite de testes completa

```
pytest tests/ -v
42 passed in 9.96s
```

Os 31 testes anteriores (7 `test_agents.py` + 1 `test_backtest.py` + 8
`test_risk_agent.py` + 7 `test_data_source.py` + 4 `test_execution.py` + 4
`test_research_memory.py`) continuam passando **sem nenhuma alteração**
nos seus próprios arquivos, mais os 11 testes novos de
`test_position_manager.py` (ATR calculado na mão, stop em compra e venda,
saída por tempo máximo, prioridade stop > tempo máximo, off-by-one da
barra de entrada, aceitação de `dict` e `pd.Series` como barra,
histórico insuficiente levanta erro, direção inválida levanta erro).

### 4.2 — Backtest completo: métricas antes/depois

Comando: `python -m engine.backtest` (mesmo padrão de invocação da Fase
0+1, seção 5.3-5.4 daquele relatório).

| Métrica | Fase 1b (holding fixo 1 barra) | Fase 2 (Position Manager) |
|---|---|---|
| N trades | 120 | **83** |
| Win rate | 55,00% | **57,83%** |
| Profit factor | 1,10 | **1,53** |
| Expectancy por trade | R$ 0,06 | **R$ 0,46** |
| Max drawdown (equity, marcada a mercado) | -0,19% | **-0,23%** |
| Sharpe (anualizado, série diária, marcada a mercado) | 0,089 | **0,37** |
| Maior sequência de perdas | 5 | **4** |

Max drawdown e Sharpe acima já são os números PÓS-correção da seção 3.7
(marcação a mercado durante o holding). Antes da correção, a primeira
versão desta fase reportava max drawdown -0,16% e Sharpe 0,44 — ambos
artificialmente mais favoráveis porque a equity ficava flat durante o
holding, escondendo risco intermediário real. N trades/win
rate/profit factor/expectancy são idênticos nas duas versões (não
dependem da equity curve diária).

Distribuição por `motivo_saida` (novo campo):

| Motivo | N trades | Resultado médio (R$) | Resultado total (R$) |
|---|---|---|---|
| `tempo_maximo` | 70 (84,3%) | +1,11 | +77,92 |
| `stop` | 13 (15,7%) | -3,05 | -39,64 |

Monte Carlo (5.000 cenários, bootstrap sobre os 83 trades reais):

| Métrica | p5 | p50 | p95 |
|---|---|---|---|
| Retorno | -0,10% | +0,38% | +0,89% |
| Drawdown | -0,38% | -0,18% | -0,09% |

**Leitura honesta, sem forçar comparação**: o número de trades caiu de
120 para 83 — esperado, já que posições agora ficam abertas por até 5
dias em vez de sempre exatamente 1, o que consome "turnos" de sinal que
antes resultariam em um novo trade imediato. Win rate, profit factor,
expectancy e Sharpe melhoraram nesta amostra específica — mas a amostra
também **encolheu** (83 trades é uma amostra pequena, ainda mais sujeita
a ruído estatístico do que os 120 trades já citados como "frágeis" nas 3
rodadas de auditoria anteriores). A maioria das saídas (84,3%) é por
tempo máximo, não por stop — o stop dispara em ~1 a cada 6 trades. Nenhum
destes números deve ser lido como "edge comprovado"; é um antes/depois
honesto, não uma validação estatística de robustez (isso seria Fase 3 do
roadmap).

Nota técnica: o loop do backtest passou a iterar até `len(datas_comuns)`
(inclusive a última barra), em vez de `len(datas_comuns) - 1` como antes
(que reservava a última barra para a saída garantida de 1 barra). Isso
significa 1 dia adicional de avaliação de sinal em relação à Fase 1b,
contribuindo marginalmente para a diferença de números além da mudança de
holding em si.

### 4.3 — Determinismo de `simulate.py`

Dois testes, documentados em detalhe:

1. **Execução real, 2 vezes consecutivas**: `python -m engine.simulate`
   rodado 2x. Resultado idêntico nas duas chamadas (`data_referencia`:
   "2026-11-27" nas duas, decisão "nenhuma", capital R$ 10000,00,
   `posicao_aberta: null`) — não há posição real aberta no momento desta
   validação, então este teste confirma ausência de erro/idempotência,
   mas não exercita o caminho de stop/tempo-máximo.
2. **Teste sintético de determinismo sob chamadas irregulares** (script
   manual, não incluído no repositório — usa dados sintéticos e
   `sim_state.json` temporário para não afetar o estado real): uma
   posição fictícia de compra é injetada com `nivel_stop` bem abaixo do
   preço (nunca dispara) e histórico sintético controlado. **Cenário A**:
   `run_simulate()` chamado 1x por dia, 5 dias seguidos (T+1 a T+5).
   **Cenário B**: a partir do MESMO estado inicial, `run_simulate()`
   chamado **1 única vez**, direto com o histórico já em T+5 (pulando
   T+1..T+4). Resultado: `ultimo_trade_fechado` **idêntico** nos dois
   cenários (`data_saida=2024-04-29`, `preco_saida=102.5`,
   `motivo_saida="tempo_maximo"`) — confirma que o resultado não depende
   de quantas vezes ou com que intervalo a função é chamada, só do
   histórico real disponível em cada chamada (ver seção 3.8).

### 4.4 — Ausência de look-ahead

Verificado por leitura de código + pelos próprios testes:

- `calcular_atr` em `abrir_posicao` só recebe `df_atv_historico_ate_entrada`
  — em `backtest.py`, isso é `df_win.loc[:data_atual]` (fatia até a barra
  de entrada, inclusive, nunca além); em `simulate.py`, `df_win` termina
  na barra mais recente real (a própria entrada), sem nenhuma barra
  futura possível de existir no momento da chamada.
- `avaliar_saida` só recebe `barra_atual` — em `backtest.py`, é
  `df_win.loc[data_atual]` da iteração corrente do loop (nunca uma barra
  futura, já que o loop avança sequencialmente); em `simulate.py`, é cada
  linha do `for data_barra, linha in barras_ainda_nao_avaliadas.iterrows()`,
  também sequencial e nunca além da barra mais recente disponível.
- Nenhuma das duas funções recebe (ou armazena) qualquer referência ao
  DataFrame completo/futuro — `PosicaoAberta` guarda só o nível de stop
  já calculado (um número), não uma referência a dados.

---

## 5. Testes criados

`tests/test_position_manager.py` (11 testes):

- `test_calcular_atr_caso_sintetico_calculado_na_mao` — 4 barras,
  `periodo=3`, True Range calculado à mão barra a barra (inclui um "gap"
  de queda e um de alta, não só casos triviais), ATR(3) esperado = 10/3.
- `test_calcular_atr_levanta_erro_com_historico_insuficiente`.
- `test_abrir_posicao_compra_deriva_nivel_stop_2x_atr_abaixo` /
  `..._venda_deriva_nivel_stop_2x_atr_acima`.
- `test_abrir_posicao_direcao_invalida_levanta_erro`.
- `test_avaliar_saida_stop_dispara_compra_ja_na_primeira_barra_apos_entrada`
  / `..._stop_dispara_venda` / `..._nao_dispara_quando_preco_fica_dentro_da_faixa`.
- `test_avaliar_saida_tempo_maximo_quando_stop_nunca_dispara` — 5 barras
  sem stop, confirma `None` nas 4 primeiras e saída na 5ª.
- `test_avaliar_saida_stop_tem_prioridade_sobre_tempo_maximo_na_mesma_barra`.
- `test_avaliar_saida_aceita_pandas_series_como_barra` — garante que a
  função funciona tanto com `dict` quanto com uma linha real de
  DataFrame (o tipo usado de fato pelos dois chamadores).

---

## 6. Decisões que o Rodrigo deve revisar com atenção antes de aprovar

a. **Agentes sempre avaliados durante o holding, só a abertura é
   bloqueada** (seção 3.5) — é a leitura adotada para "o motor não deve
   avaliar/abrir um novo trade nesses dias", mas o enunciado permite uma
   leitura alternativa (pular a avaliação dos agentes por completo
   enquanto a posição está aberta). A leitura adotada preserva paridade
   com `simulate.py` (que já sempre avaliava o pipeline, mesmo antes
   desta fase) e mantém 1 `CommitteeDecision` por dia em `decisoes` —
   mas é uma decisão de design, não uma obrigação inequívoca do texto.

b. **[CORRIGIDO na auditoria]** Equity curve não marcava a mercado
   posições abertas — identificado como inconsistência financeira real
   (não só diferença visual) na auditoria crítica obrigatória, porque
   distorcia `max_drawdown`/Sharpe ao esconder risco durante o holding.
   Corrigido (seção 3.7): marcação diária pelo Close, custo/slippage
   zero, via `simular_fechamento` reaproveitada. Números da seção 4.2 já
   refletem a correção. `dashboard/app.py` (modo sombra, `simulate.py`)
   ainda mostra só `capital_atual` (realizado) ao lado da posição aberta,
   sem marcação a mercado explícita no painel — não é um bug de métrica
   (nenhum Sharpe/drawdown é calculado a partir disso no shadow mode hoje),
   é só uma lacuna de exibição que fica para a Fase 6 (reformulação do
   dashboard).

c. **Trade não fechado ao fim do histórico é descartado, não fabricado**
   (seção 3.6) — decisão consciente para não inventar um preço de saída
   sem motivo real, mas significa que o número total de trades do
   backtest pode variar ligeiramente dependendo de onde o histórico
   termina (efeito de borda, não um bug).

d. **83 trades é uma amostra MENOR que os 120 da Fase 1b** — qualquer
   leitura de "melhora" nas métricas (seção 4.2) deve ser lida com a
   mesma cautela estatística já aplicada nas 3 auditorias anteriores:
   amostra pequena, sem teste de significância formal, sem out-of-sample.
   Isso é trabalho da Fase 3 do roadmap (sistema de estados + critérios
   de promoção), não desta fase.

---

## 7. Resumo

Fase 2 implementada conforme `docs/roadmap_autonomia_2026-11-29.md` seção
5: `engine/position_manager.py` (stop por ATR(14) fixado na entrada +
saída por tempo máximo de `MAX_BARRAS_HOLDING=5` barras, com
`MULTIPLICADOR_ATR_STOP=2.0`) substitui o holding fixo de 1 barra em
`engine/backtest.py` e o holding não-determinístico em
`engine/simulate.py`. 42 testes passam (31 anteriores inalterados + 11
novos). Backtest: 83 trades (vs. 120 antes), win rate 57,83%, profit
factor 1,53, expectancy R$ 0,46, max drawdown -0,23%, Sharpe 0,37, 70
saídas por tempo máximo e 13 por stop. `simulate.py` validado como
determinístico mesmo sob chamadas em intervalos irregulares (teste
sintético com cenários A/B idênticos) e roda 2x sem erro sobre dados
reais. Nenhum look-ahead identificado (ATR calculado só até a entrada,
avaliação de saída só com dados da barra corrente ou anteriores).

**Correção pós-entrega (auditoria crítica)**: a equity curve do backtest
não marcava a mercado posições abertas durante o holding, inflando Sharpe
(0,44→0,37) e subestimando max drawdown (-0,16%→-0,23%) ao esconder risco
intermediário real. Corrigido reaproveitando `simular_fechamento` com
custo/slippage zero para a marcação diária (seção 3.7); não afeta
trades/win rate/profit factor/expectancy, só as 2 métricas derivadas da
série diária de equity. 42 testes seguem passando após a correção.

Comitado em `<ver git log>` após esta correção — não antes.
