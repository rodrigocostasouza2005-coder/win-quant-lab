# Auditoria técnica e quantitativa — win-quant-lab V1

Data da auditoria: 2026-11-29
Método: leitura do código-fonte linha a linha, comparação com o plano aprovado (`memoized-petting-pie.md`), execução **read-only** do pipeline (sem alterar nenhum arquivo do projeto, sem mudar parâmetros) para reproduzir e validar numericamente as métricas publicadas em `data/processed/backtest_summary.json` e `docs/research_log.md`.

Todos os números abaixo foram recalculados de forma independente a partir do código real (`engine/backtest.py`, `engine/metrics.py`, `engine/montecarlo.py`) rodando sobre o cache real em `data/raw/*.parquet`. Nenhum parâmetro de estratégia foi alterado.

---

## 1. O que está correto (com evidência)

1. **Os 6 tickers batem exatamente com o plano.** `engine/data_loader.py:31-38`:
   ```python
   TICKERS = {
       "sp500": "^GSPC", "nasdaq": "^IXIC", "bitcoin": "BTC-USD",
       "ouro": "GC=F", "petroleo": "CL=F", "win": "^BVSP",
   }
   ```
   Fonte é `yfinance`, barra diária (`interval="1d"`, `data_loader.py:69`), cache em parquet por ticker. Confirmado via leitura direta dos 6 arquivos `data/raw/*.parquet`.

2. **O proxy `^BVSP` para o WIN está documentado de forma explícita e repetida** — não é um detalhe escondido. Avisos idênticos aparecem em `engine/data_loader.py:12-17`, `agents/win_agent.py:5-12`, `README.md:46-52`, `dashboard/app.py:5-7,31-34` e `engine/simulate.py:6-8,127-130`. O usuário final (dashboard) é avisado em destaque (`st.warning`).

3. **O veto do RiskAgent é absoluto — não existe caminho de código que o contorne.** `agents/committee_agent.py:51`:
   ```python
   if not risco.aprovado or sinal.direcao == "nenhuma":
       acao = "nenhuma"
   ```
   Não há `elif`/override. Testado em `tests/test_agents.py::test_committee_agent_nunca_aprova_quando_risco_veta`, que passa. Confirmei também em produção real do backtest: nas 2.156 decisões avaliadas, **toda vez que o Risco vetou, a ação final foi "nenhuma"** sem exceção (zero trades fora dos 10 aprovados).

4. **O WinAgent de fato lê e usa o `ContextRead` recebido** (não é um parâmetro morto). `agents/win_agent.py:90-107`: a direção do sinal é comparada com `contexto.risk_appetite`; se confirma, a confiança sobe (`min(0.6 + 0.25*contexto.confidence, 0.95)`); se diverge, a confiança cai (`max(0.6-0.25, 0.2)`) — mas o sinal nunca é bloqueado por isso, exatamente como a "regra de ouro" documentada no README prevê. Validado numericamente: nos 10 trades reais, `confianca_comite` varia (0.28, 0.32, 0.35, 0.60, 0.72) de acordo com `contexto_risk_appetite` registrado.

5. **O `ContextAgent` é de fato independente — consolida as 5 leituras sem nenhum acoplamento oculto.** `agents/context_agent.py:32-73`: `consolidate()` só recebe o dicionário de 5 `MarketRead` e não importa/instancia nenhum outro agente. Não há estado compartilhado entre instâncias de `MarketAgent` (cada uma só recebe `df` em `read()`).

6. **Todos os 9 "agentes" são de fato instanciados e usados no fluxo real**, não apenas escritos e esquecidos. `grep` de `MarketAgent(`, `ContextAgent(`, `WinAgent(`, `RiskAgent(`, `CommitteeAgent(` confirma uso em `engine/backtest.py:78-84` E `engine/simulate.py:57-61` (além dos testes). Nenhuma classe de agente está orfã.

7. **A `justificativa` da `CommitteeDecision` é genuinamente dirigida por dados**, não um texto fixo. `agents/committee_agent.py:27-63` constrói cada linha interpolando valores reais (`contexto.risk_appetite`, `contexto.confidence`, `sinal.setup`, `sinal.motivo`, `risco.motivo`, etc.). Reproduzi isso rodando o backtest e inspecionando as 10 decisões que geraram trade: cada uma tem justificativa distinta e coerente com os números do trade correspondente.

8. **As métricas em `metrics.py` batem exatamente com reprodução manual.** Recalculei win rate, profit factor, expectancy, max drawdown e Sharpe a partir do DataFrame de trades gerado pela própria `run_backtest()` (sem gravar nada em disco) e os valores coincidem byte a byte com `data/processed/backtest_summary.json`:
   - `win_rate` código = manual = `0.5`
   - `profit_factor` código = manual = `1.8203548596295316`
   - `expectancy` código = manual = `0.3063596984132118`
   - `max_drawdown` código = manual = `-0.00022113689361138533`
   - `sharpe_ratio` código = manual = `4.027959536900455`

9. **P&L de trade individual reproduzido manualmente e confere.** Trade 0 (`2018-01-04` → `2018-01-05`, compra, `preco_entrada=78647.0`, `preco_saida=79071.0`):
   `delta_pontos = (79071-78647)*1 = 424`; `delta_pontos_liquido = 424 - 5 - 2 = 417` (bate com `delta_pontos_liquido=417.0` no CSV); `resultado_capital = 10000 * 0.01 * (417/78647) = 0.530217...` — bate exatamente com `resultado_capital=0.5302173000877337`.

10. **Trades em ordem cronológica estrita e sem sobreposição.** Verificado programaticamente: `data_entrada` é monotonicamente crescente, e não há nenhum caso em que `data_saida` de um trade seja posterior à `data_entrada` do trade seguinte — ou seja, o motor nunca abre duas posições simultâneas, o que é coerente com o RiskAgent (tamanho fixo por operação, sem gestão de portfólio multi-posição).

11. **Monte Carlo usa de fato bootstrap com reposição sobre os 10 resultados reais**, não séries sintéticas nem parâmetros teóricos. `engine/montecarlo.py:70`: `rng.choice(retornos_capital, size=n_trades, replace=True)`, onde `retornos_capital = trades["resultado_capital"].to_numpy()` (os 10 números reais). Reproduzi a simulação (seed=42, 5.000 cenários) e os percentis batem com `docs/research_log.md`: retorno p5/p50/p95 = -0.03%/+0.03%/+0.09%; drawdown p5/p50/p95 = -0.05%/-0.02%/-0.01%.

12. **Não há look-ahead óbvio nas janelas de indicadores.** Todas as janelas (`rolling`, `pct_change`, percentil histórico) em `agents/market_agent.py` usam `iloc[-1]` como ponto final — sempre passado+presente, nunca dado futuro. O warmup de 260 barras (`JANELA_MINIMA_BARRAS`, `backtest.py:43`) garante que `SMA50`/`ROC10` nunca operem sobre `NaN` nos dados reais (confirmado: nenhum NaN nas colunas OHLCV brutas).

13. **Dados brutos (parquet) sem NaN, sem duplicatas de índice, timezone-naive e consistentes.** Verificado para os 6 arquivos: 0 valores nulos em Open/High/Low/Close/Volume, 0 índices duplicados, `tz=None` em todos. Bitcoin de fato tem barra em todos os 7 dias da semana (confirmando operação 24/7); os demais mercados têm gaps apenas em fins de semana/feriados (maior gap ≤ 5 dias corridos).

---

## 2. Erros encontrados (com arquivo:linha)

### 2.1 — Circuit breaker do RiskAgent nunca é revertido (bug grave, ver seção 3 para impacto quantificado)

`agents/risk_agent.py:44-46`:
```python
def novo_dia(self) -> None:
    self.perda_do_dia = 0.0
    self.bloqueado_no_dia = False
```
`novo_dia()` reseta `perda_do_dia` e `bloqueado_no_dia`, mas **nunca reseta `perdas_consecutivas`**. A única forma de zerar `perdas_consecutivas` é um trade GANHADOR passar por `registrar_resultado()` (`agents/risk_agent.py:35-42`). Mas um trade só é executado se o RiskAgent aprovar (`risk_agent.py:64-72`), e o RiskAgent nunca aprova enquanto `perdas_consecutivas >= 3`. Resultado: uma vez que ocorrem 3 perdas seguidas, **o circuit breaker trava para sempre** — não existe nenhum caminho de código que o destrave, apesar do texto do próprio motivo dizer "bloqueado até o próximo dia" (`risk_agent.py:70`) e do docstring do módulo afirmar o mesmo (`risk_agent.py:11-12`). Essa é uma divergença real entre o comportamento pretendido/documentado e o comportamento implementado.

### 2.2 — Campo `bloqueado_no_dia` é morto (nunca é escrito como `True`)

`grep` de `bloqueado_no_dia` no projeto mostra apenas: declaração (`risk_agent.py:33`), reset para `False` em `novo_dia()` (`risk_agent.py:46`), e leitura/gravação em `simulate.py:74` (persistência). **Nenhum lugar do código o define como `True`**, e `RiskAgent.decide()` nunca o lê. É um campo de estado morto — existe na dataclass e é serializado em `sim_state.json`, mas não tem efeito algum na lógica.

### 2.3 — `RiskAgent` nunca "ajusta" o tamanho da posição, apesar do que a documentação sugere

O plano (`memoized-petting-pie.md:73`) e o docstring de `risk_agent.py:1-13` descrevem o RiskAgent como podendo "aprovar, vetar ou ajustar o tamanho". Na implementação real (`risk_agent.py:60-95`), só existem dois resultados possíveis: `tamanho=0.0` (veto) ou `tamanho=RISCO_POR_OPERACAO` (fixo, 1%). Não há nenhuma lógica de tamanho variável/graduado. Isso não é incorreto em si (é uma simplificação válida de V1), mas o texto descritivo do módulo está mais ambicioso do que o código.

### 2.4 — Inconsistência entre base de cálculo do risco diário e do dimensionamento da posição

`engine/backtest.py:131-133`:
```python
resultado_capital = capital * risco.tamanho * (delta_pontos_liquido / preco_entrada)
capital += resultado_capital
resultado_fracao_capital_total = resultado_capital / capital_inicial
```
O dimensionamento da posição (`risco.tamanho`) é aplicado sobre o **capital corrente** (`capital`, que varia a cada trade), mas o resultado usado para alimentar o estado de risco (`perda_do_dia`, `perdas_consecutivas`) é normalizado pelo **capital inicial fixo** (`capital_inicial`). Com apenas 10 trades e capital quase constante (R$10.000 → R$10.003) a diferença é desprezível neste backtest específico, mas é uma inconsistência conceitual: o limite de "perda diária de 3%" deveria, em tese, ser 3% do capital corrente, não do capital inicial histórico.

### 2.5 — `ContextRead.detalhes` é computado e nunca usado

`agents/context_agent.py:66,72`: `detalhes = [leitura.resumo() for leitura in leituras.values()]` é incluído no `ContextRead`, mas `agents/committee_agent.py:27-63` (que monta a `justificativa`) nunca lê `contexto.detalhes`, e `dashboard/app.py` também não o exibe. É campo morto para fins de rastreabilidade — a justificativa do comitê não inclui o raciocínio linha-a-linha de cada um dos 5 mercados globais, só o resumo agregado (`risk_appetite`/`confidence`/`divergences`).

### 2.6 — Holding de "1 barra" às vezes é, na prática, mais de 1 dia de pregão real do WIN

O trade #2 do backtest (`data_entrada=2018-01-24`, `data_saida=2018-01-26`) pula `2018-01-25`. Confirmei que **todos os outros 5 mercados têm pregão em 2018-01-25**, mas o `^BVSP` não (feriado municipal de São Paulo — Aniversário da cidade —, que a B3 observa mas os índices americanos/globais não). Como `_alinhar_datas()` (`engine/backtest.py:54-59`) faz interseção pura de datas, a "próxima barra" (`datas_comuns[i+1]`, linha 123) nem sempre é o próximo dia de pregão real do WIN — pode saltar feriados locais do WIN que não afetam os outros 5 mercados. Isso não é "look-ahead", mas é uma quebra silenciosa da regra "saída = 1 barra depois": para esse trade específico, a posição ficou aberta por 2 dias de pregão da B3, não 1.

---

## 3. Problemas críticos

### 3.1 — O circuit breaker quebrado (2.1) é a causa real da amostra de 10 trades, não "raridade do sinal" como o projeto documenta

Reconstruí, a partir de `resultado.decisoes` (todas as 2.156 decisões avaliadas), quantas vezes o `WinAgent` de fato detectou um setup de breakout com volume confirmado, independente de o Risco aprovar ou não:

```
Decisões com WIN detectando ALGUM setup: 120 (ao longo de ~8,7 anos)
Por ano: 2018:15 2019:9 2020:12 2021:15 2022:12 2023:17 2024:13 2025:11 2026:16
```
Ou seja, o setup de breakout **não é raro** — ele dispara ~13,3 vezes/ano em média, de forma razoavelmente estável ano a ano. Dos 120 sinais válidos, apenas 10 se tornaram trade. Categorizei o motivo do veto nos outros 110:

```
circuit_breaker: 110
perda_diaria: 0
confianca_baixa: 0
```

**Os 110 sinais rejeitados foram TODOS vetados pelo circuit breaker — e o primeiro veto ocorre em `2018-08-21`, imediatamente após a 10ª operação (uma perda, fechando a 3ª perda consecutiva em `2018-08-03/08-06`), e o veto se repete ininterruptamente até o fim dos dados em 2026.** Isso confirma empiricamente o bug 2.1: uma vez acionado, o circuit breaker nunca mais liberou uma entrada em **8 anos** de histórico restante.

A frase em `docs/research_log.md:77-79` — *"Trades executados: 10 (sinal raro — breakout de 20 dias + volume 1.2x + não vetado pelo Risco é um filtro bastante restritivo, como esperado)"* — está **factualmente incorreta** como explicação. O filtro de sinal (breakout+volume) não é o fator restritivo; o fator restritivo é um bug de estado que nunca foi identificado pelo autor original do código. Isso também significa que a leitura "desempenho por regime: risk-on superou neutro" (`research_log.md:83-86`) é construída inteiramente sobre os mesmos 10 trades de um único episódio de 7 meses em 2018 — não há nenhuma informação nova nela além da que já está no agregado de 10 trades.

### 3.2 — Toda a amostra de 10 trades está concentrada num único período de 7 meses, de um único ano, dentro de 10 anos de histórico

```
Primeira entrada: 2018-01-04   Última saída: 2018-08-06
```
Nenhum trade ocorreu em 2016, 2017, 2019, 2020 (inclui o crash de Covid), 2021, 2022 (ano de forte alta de juros/queda de ações), 2023, 2024, 2025 ou 2026. O backtest de "10 anos" na prática só testou a estratégia contra **um regime de mercado específico de 2018** — não há nenhuma evidência no resultado atual sobre como a estratégia se comportaria em qualquer outro regime (crise, alta, lateralização) do período de 10 anos nominalmente coberto. Isso é consequência direta do bug 3.1, não uma limitação do setup em si.

### 3.3 — O Sharpe "4,03" é inflado por anualização incorreta (documentada como simplificação, mas que distorce ordem de grandeza)

`engine/metrics.py:48-60`:
```python
def sharpe_ratio(trades, capital_inicial):
    ...
    return float((media / desvio) * np.sqrt(DIAS_UTEIS_ANO))  # DIAS_UTEIS_ANO = 252
```
O código multiplica o Sharpe por trade (`média/desvio` dos retornos por trade) por `sqrt(252)`, como se cada trade fosse equivalente a 1 dia de pregão. Mas a frequência real de trades é de **10 trades em ~2.156 dias avaliados ≈ 1,17 trades/ano** (muito longe de "1 trade/dia"). A anualização correta (por taxa de trades/ano, não por dias/ano) dá:

```
Sharpe não-anualizado (por trade): 0.2537
Sharpe anualizado por sqrt(252) [como o código faz]: 4.03
Sharpe anualizado por sqrt(trades/ano=1,169) [anualização correta]: 0.27
Fator de inflação: 14,68x
```
O próprio código já documenta essa simplificação (`metrics.py:49-52`: *"Simplificacao documentada: nao modela o espacamento real entre trades"*) — não é um erro escondido — mas o efeito prático é que o "4,03" reportado no dashboard e no `research_log.md` está superestimado por um fator de ~14,7x em relação a uma anualização que respeite a frequência real de operações.

---

## 4. Problemas que distorcem os resultados

1. **Interseção de datas descarta ~97 dias de pregão da B3 por ano-calendário médio** devido a diferenças de calendário de feriados entre B3, NYSE/Nasdaq e mercados de commodities. Medido: `sp500` tem 2.514 barras no período; a interseção dos 6 ativos (`_alinhar_datas`, usada pelo backtest) tem 2.417 — uma perda de 97 dias (~3,9% do período), a maioria feriados nacionais/municipais brasileiros (Carnaval, Tiradentes, Corpus Christi, Independência, etc. — confirmado por inspeção das datas) que não existem no calendário americano. Isso reduz artificialmente o número de oportunidades de sinal no WIN, embora o impacto prático seja pequeno comparado ao bug 3.1.

2. **Execução no mesmo candle que gera o sinal.** `engine/backtest.py:102,112,115,122`: a leitura de todos os indicadores (inclusive o rompimento de máxima/mínima do próprio dia) usa `dados[nome].loc[:data_atual]` — incluindo o fechamento do próprio dia — e a entrada do trade também é `df_win["Close"].loc[data_atual]`, o mesmo preço de fechamento que gerou o sinal. Isso está documentado explicitamente como decisão de projeto (`backtest.py:17-20`: "entra no fechamento do dia do sinal"), então não é um bug escondido, mas é uma simplificação que assume execução instantânea exatamente no preço que confirmou o próprio sinal — algo não replicável em operação real (no mundo real, o breakout só é confirmado depois do fechamento, e a ordem só pode ser executada depois disso, no mínimo na abertura do pregão seguinte). O slippage de 2 pontos (`SLIPPAGE_PONTOS`) tenta compensar isso parcialmente, mas não resolve a diferença estrutural entre "sinal e preço de entrada vêm do mesmo candle".

3. **Sharpe calculado sobre 10 observações, sem ajuste de autocorrelação/periodicidade real** (ver seção 3.3 e 5).

4. **`desempenho_por_regime` (`metrics.py:93-107`) quebra 10 trades em grupos de 5 e 5** (risk-on vs. neutro) — cada subgrupo tem n=5, tornando qualquer "profit factor por regime" ainda mais instável estatisticamente que o agregado de 10.

5. **Monte Carlo sobre n=10 não cria informação nova** (detalhado na seção 5) — os percentis p5/p50/p95 publicados dão uma falsa aparência de "distribuição de risco calculada", quando na realidade é apenas a reordenação da mesma amostra de 10 números.

---

## 5. Limitações da base de dados

1. **`^BVSP` como proxy do WIN é estruturalmente inadequado para um contrato futuro** (`engine/data_loader.py:12-17`, `agents/win_agent.py:5-12`): o Ibovespa à vista não tem rolagem de contrato, não tem ajuste diário B3, não tem a "pontacarência"/custo de carregamento embutido no preço futuro, não reflete o spread entre vencimentos, e seu valor por ponto não corresponde ao valor por ponto do WIN (R$0,20/ponto, fixo, independente do nível de preço — enquanto o modelo de P&L do código trata o retorno como uma fração percentual do preço, `backtest.py:131`: `delta_pontos_liquido / preco_entrada`). Isso é adequado apenas como placeholder para validar o pipeline, exatamente como o próprio código assume — mas qualquer número de P&L/Sharpe/drawdown reportado aqui **não tem relação quantitativa confiável com o que aconteceria operando o contrato WIN real**.

2. **Período de dados efetivamente coberto**: `sp500`/`nasdaq` de 2016-11-28 a 2026-11-27 (2.514 barras); `bitcoin` de 2016-11-29 a 2026-11-29 (3.653 barras, todos os 7 dias da semana); `ouro`/`petroleo` de 2016-11-29 a 2026-11-27 (2.515 barras); `win` (`^BVSP`) de 2016-11-28 a 2026-11-27 (2.484 barras). Sem NaN, sem duplicatas, sem gaps > 5 dias corridos em nenhum dos 6 ativos.

3. **Volume do `^BVSP` via yfinance tem ~1,2% de barras com volume zero** (30/2.484) — tratado de forma conservadora pelo código (`win_agent.py:70-76`: se `media_volume` for 0/ausente, `volume_confirma=False`), o que é correto e seguro, mas reduz ligeiramente a amostra de sinais válidos de forma não quantificada no research_log.

4. **Timezone: todos os índices são naive (`tz=None`)**, sem conversão explícita. Isso significa que "a mesma data-string" em 6 mercados não corresponde ao mesmo instante real: o fechamento do pregão da B3 (Brasília, UTC-3) é usado no mesmo "dia" que o fechamento de NY (UTC-5) e que a barra diária de Bitcoin (convenção UTC, mercado 24/7). Para barras diárias isso é uma simplificação comum e aceitável em pesquisa cross-asset, mas é uma limitação real: o "contexto global do dia D" usado para filtrar o sinal do WIN no dia D na prática mistura informação de fechamentos que não ocorreram exatamente no mesmo instante.

5. **Survivorship bias: não se aplica materialmente aqui**, e por boa razão — os 6 tickers são índices/futuros/criptomoeda contínuos (não uma cesta de ações individuais que entra/sai de um universo), então não há "sobrevivência de componentes" a corrigir dentro do próprio código. A única ressalva é que o Ibovespa em si tem reconstituição trimestral de carteira na vida real, mas isso já está embutido no preço histórico do índice que o yfinance entrega — não é algo que o pipeline precisaria corrigir.

---

## 6. Problemas na arquitetura multiagente

1. **O bug do circuit breaker (seção 2.1/3.1) é, na prática, o problema mais sério de toda a arquitetura** — ele neutraliza silenciosamente o RiskAgent/CommitteeAgent por anos seguidos sem nenhum log de alerta distinto de um veto "normal" (a mensagem de motivo é idêntica todo dia: "circuit breaker: 3 perdas consecutivas >= limite (3); bloqueado até o proximo dia", mesmo estando bloqueado há 8 anos). Isso também afeta `engine/simulate.py` (mesma classe `EstadoRisco`, mesmo `novo_dia()`): em modo "sombra" (paper trading contínuo), bastariam 3 perdas fictícias seguidas para a simulação parar de operar permanentemente, sem nenhum sinal visível no dashboard além da justificativa repetida.

2. **Fora esse bug, a separação de responsabilidades está correta e corresponde ao plano**: `MarketAgent` é puramente leitura de 1 mercado (sem estado, sem acoplamento); `ContextAgent` consolida sem enviesar o WIN; `WinAgent` usa o contexto como filtro de confiança (nunca bloqueio); `RiskAgent` é a única autoridade de veto; `CommitteeAgent` nunca contorna o veto. Essa cadeia foi validada tanto por leitura de código quanto por teste automatizado (`test_committee_agent_nunca_aprova_quando_risco_veta`) quanto por inspeção das 2.156 decisões reais.

3. **A trilha de justificativa é rastreável e factual** (ponto já citado na seção 1), mas incompleta: não inclui o detalhe por-mercado dos 5 agentes globais (`ContextRead.detalhes`, seção 2.5), só o resumo consolidado. Para auditoria fina de uma decisão específica seria necessário re-executar os `MarketAgent`s, não basta ler a `justificativa` gravada.

4. **`RiskAgent` tem menos sofisticação do que a documentação descreve** (seção 2.3): é binário (aprova com tamanho fixo, ou veta), não há gestão de tamanho graduada por confiança/volatilidade.

5. **`simulate.py` não garante holding de exatamente 1 barra** — ao contrário do backtest, que impõe `datas_comuns[i+1]` de forma determinística, `simulate.py:92-113` fecha a posição aberta anterior usando "o fechamento mais recente disponível quando a função for chamada de novo" — se o script for chamado a cada 2 dias em vez de todo dia, o holding efetivo do trade fictício muda silenciosamente, sem nenhuma validação ou aviso.

---

## 7. O que precisa ser corrigido obrigatoriamente

(Apenas diagnóstico — nenhuma correção foi implementada, conforme solicitado.)

1. **Corrigir o reset do circuit breaker** (`agents/risk_agent.py:44-46` / `EstadoRisco.novo_dia()`): decidir e implementar explicitamente a regra real pretendida — resetar `perdas_consecutivas` a cada novo dia (coerente com o texto "bloqueado até o próximo dia"), ou documentar e implementar deliberadamente um critério diferente (ex: decair após N dias, ou exigir um trade vencedor). Hoje o comportamento implementado (bloqueio permanente) não corresponde a nenhuma dessas opções documentadas — é um acidente de estado, não uma escolha de design.
2. **Re-rodar o backtest depois da correção acima e reavaliar TODAS as métricas publicadas** (`backtest_summary.json`, `research_log.md`) — os números atuais (10 trades, Sharpe 4,03, PF 1,82) refletem majoritariamente o bug, não a estratégia.
3. **Corrigir a anualização do Sharpe** (`engine/metrics.py:48-60`) para usar a frequência real de trades/ano (ou reportar o Sharpe não-anualizado por trade com uma nota clara), evitando o fator de inflação de ~14,7x identificado.
4. **Remover ou implementar de fato o campo `bloqueado_no_dia`** (`risk_agent.py:33,46`) — hoje é estado morto que pode confundir quem lê `sim_state.json` esperando que ele tenha efeito.
5. **Corrigir a mensagem de motivo do circuit breaker** para não dizer "bloqueado até o próximo dia" se esse não for de fato o comportamento (seção 2.1) — hoje a mensagem induz o operador (Rodrigo, lendo o dashboard) a pensar que é temporário.

---

## 8. O que pode ficar para depois

1. Anualização do Sharpe por trade vs. por dia é uma simplificação já documentada no código (`metrics.py:49-52`) — corrigir é desejável, mas não bloqueia o uso do pipeline como laboratório, desde que o número "4,03" nunca seja comunicado como se fosse confiável (ver seção 5 da auditoria sobre significância estatística).
2. Inconsistência entre capital corrente (dimensionamento) e capital inicial (limite de perda diária) (seção 2.4) — irrelevante enquanto o capital variar pouco, mas deve ser revisitada antes de qualquer uso com capital que se mova significativamente.
3. `ContextRead.detalhes` não utilizado na justificativa do comitê (seção 2.5) — melhoria de rastreabilidade, não correção de bug.
4. Holding não-determinístico em `simulate.py` (seção 6.5) — relevante só quando o modo sombra for de fato operado em produção contínua.
5. Ajuste de calendário de feriados na interseção de datas (seção 4.1) — ganho marginal, não resolve a causa raiz da amostra pequena (que é o bug do circuit breaker).
6. Execução no mesmo candle do sinal (seção 4.2) — decisão de design já documentada como simplificação de V1; só precisa virar prioridade quando o pipeline migrar para dados intraday/MT5 real.
7. Qualquer coisa envolvendo granularidade intraday, conexão MT5, ou proxy do WIN pelo contrato real — já estão fora de escopo da V1 por decisão prévia do Rodrigo, confirmada no plano.

---

## 9. Plano de correção priorizado (diagnóstico apenas — nada implementado)

1. **[Crítico] Corrigir o reset do circuit breaker em `EstadoRisco`** (`agents/risk_agent.py`) e decidir explicitamente a regra de "até quando" o bloqueio vale.
2. **[Crítico] Re-rodar o backtest completo (10 anos, 6 ativos, mesmos parâmetros) após a correção do item 1** e gerar um novo `backtest_summary.json` — só então qualquer leitura de win rate/PF/Sharpe/drawdown passa a refletir a estratégia, e não o bug.
3. **[Alto] Corrigir a anualização do Sharpe em `engine/metrics.py`** para refletir a frequência real de trades/ano (ou deixar explicitamente não-anualizado).
4. **[Alto] Reescrever a mensagem de motivo do circuit breaker** para não afirmar uma garantia ("até o próximo dia") que o código não cumpre, até o item 1 ser corrigido.
5. **[Médio] Após o item 2, reavaliar se a amostra de trades real (provavelmente maior que 10) já é suficiente para alguma leitura estatística** — com o bug corrigido, o número de trades ao longo de ~8,7 anos deve subir substancialmente (há 120 sinais válidos detectados pelo WIN no período, dos quais uma fração bem maior que 10 deveria passar pelo risco uma vez o circuit breaker funcionando corretamente).
6. **[Médio] Remover o campo morto `bloqueado_no_dia`** ou implementar seu uso real.
7. **[Baixo] Resolver a inconsistência capital corrente vs. capital inicial** no dimensionamento/limite diário (`engine/backtest.py:131-133`).
8. **[Baixo] Expor `ContextRead.detalhes` na justificativa do comitê** para rastreabilidade por-mercado.
9. **[Baixo] Alinhar o holding de `simulate.py` ao padrão determinístico de 1 barra do backtest**, ou documentar explicitamente por que diverge.
10. **[Baixo/futuro] Avaliar calendário de feriados na interseção de datas** (`_alinhar_datas`) para reduzir a perda de ~3,9% dos dias de pregão do WIN causada por feriados de outros mercados.

---

### Nota final sobre significância estatística (seção 5 do pedido original, consolidada aqui)

Com os 10 trades reais (win rate 50%, PF 1,82, Sharpe anualizado reportado 4,03):

- **Erro padrão do win rate** (binomial, n=10, p=0,5): `SE = sqrt(0,5*0,5/10) = 0,158`. Intervalo de confiança de 95% (Wilson, mais adequado a n pequeno): **23,7% a 76,3%**. Ou seja, os dados são estatisticamente compatíveis com qualquer win rate entre ~1/4 e ~3/4 — "50%" não permite rejeitar nem uma estratégia ruim nem confirmar uma boa.
- **Sharpe por trade (não anualizado) = 0,254.** Erro padrão aproximado (Lo, 2002, `SE ≈ sqrt((1+0,5·SR²)/n)`) = **0,321**. Intervalo de ~95% = **-0,38 a +0,88** — inclui zero e inclui valores negativos. Não é possível, com n=10, distinguir estatisticamente esse Sharpe de zero (edge nulo) ou mesmo de negativo.
- **O "Sharpe anualizado 4,03" divulgado é ~14,7x maior que o Sharpe obtido anualizando pela frequência real de trades (1,17/ano), que resultaria em ~0,27** — valor consistente com "sem edge detectável dado o tamanho da amostra".
- **Reamostrar 10 números 5.000 vezes não gera 5.000 observações independentes de novas condições de mercado.** É a mesma distribuição empírica de 10 pontos sendo reordenada e repetida (cada cenário de bootstrap ainda é uma sequência de 10 sorteios *dos mesmos 10 valores*, com reposição). Isso mede exclusivamente a sensibilidade do resultado à ordem em que os 10 trades ocorreram — não testa a estratégia contra nenhum cenário de mercado que não estivesse já nos 10 trades originais. Com erro padrão da média populacional de uma amostra de n=10 sendo proporcional a `1/sqrt(10) ≈ 0,316` do desvio-padrão da amostra, qualquer "distribuição" de 5.000 cenários bootstrap vai parecer mais "suave"/"robusta" visualmente do que realmente é — é um artefato de reamostragem, não evidência de robustez do edge.
- **Causa raiz, reforçando a seção 3:** essa fragilidade estatística não é só "amostra pequena por natureza do setup" — é amplificada pelo bug do circuit breaker (seção 2.1/3.1), que impediu que 110 sinais adicionais, estatisticamente relevantes para ampliar n, fossem convertidos em trades reais ao longo de 8 anos de dados já disponíveis.
