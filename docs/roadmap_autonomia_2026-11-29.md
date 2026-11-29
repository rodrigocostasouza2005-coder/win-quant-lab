# Roadmap técnico — de laboratório de backtest a equipe quantitativa autônoma (simulada)

Data: 2026-11-29
Método: leitura completa do código-fonte atual (`agents/*.py`, `engine/*.py`, `dashboard/app.py`, `tests/*.py`, `research/001-breakout-false-breakout/hypothesis.md`, `docs/research_log.md`, `README.md`, `requirements.txt`) e dos 3 relatórios de auditoria/correção já aprovados (`docs/auditoria_v1_2026-11-29.md`, `docs/correcao_fase1_2026-11-29.md`, `docs/correcao_fase1b_circuitbreaker_2026-11-29.md`), comparados contra a visão-alvo descrita pelo Rodrigo.

**Esta é uma tarefa de análise e planejamento.** Nenhum arquivo de código foi alterado, nenhum parâmetro de estratégia foi tocado, nenhum commit foi feito. A única escrita realizada é este arquivo.

---

## 1. Arquitetura atual (o que o código faz de fato, não o que a docstring promete)

### 1.1 Os 9 agentes da V1

| Agente | Arquivo | O que realmente faz | O que NÃO faz |
|---|---|---|---|
| 5× Market Agent (sp500, nasdaq, bitcoin, ouro, petroleo) | `agents/market_agent.py:113-150` | Classe `MarketAgent` genérica, instanciada 5x com ticker/nome diferentes (`engine/backtest.py:78`, `engine/simulate.py:57`). `.read(df)` calcula, sobre barras diárias: tendência (SMA20 vs SMA50 com banda morta, `market_agent.py:31-43`), momentum (ROC 10d categorizado, `:46-61`), regime de vol (percentil de vol realizada de 20d vs. janela histórica de 504d, em tercis, `:64-85`), anomalia (z-score do retorno do dia, limiar \|z\|>2, `:88-95`), força relativa (retorno 20d vs. média histórica própria, `:98-110`). Cada instância é sem estado compartilhado — confirmado pela auditoria (seção 1.5-1.6). | Não lê nenhum evento macro, não lê notícia, não tem "contexto macro quando pertinente" (item 3.A da visão) — é puramente técnico/estatístico sobre OHLCV. Não quantifica correlação cruzada entre os 5 mercados (isso é todo do `ContextAgent`). Não detecta "mudança de regime" como estado persistente — cada leitura é um snapshot do dia, sem memória do regime anterior. |
| Context Agent | `agents/context_agent.py:32-73` | Recebe as 5 `MarketRead` e calcula um score +1/-1/0 por mercado (`_pontua_mercado`, `:22-29`: alta+vol baixa/normal=+1, baixa+vol alta=-1), agrega em `risk_appetite` (risk-on/off/neutro) por maioria simples, `confidence` = proporção da maioria, detecta divergência SÓ para o par sp500×nasdaq (`PARES_CORRELACIONADOS`, `:17-19`), e monta `detalhes` (um resumo textual por mercado). | Não calcula nenhuma correlação estatística real (ex: rolling correlation, beta) — a "divergência" é só comparação categórica de `trend` para 1 par fixo. Não determina direção do WIN (correto, conforme a regra de ouro). `detalhes` é computado mas nunca consumido (auditoria 2.5) — existe, mas é morto para fins de justificativa do Comitê. |
| WIN Agent | `agents/win_agent.py:38-121` | Detecta 1 único setup: rompimento de máxima/mínima das últimas N=20 barras (`_detecta_breakout`, `:45-77`) confirmado por volume ≥1.2x média de 20d. Usa o `ContextRead` como filtro de confiança (nunca bloqueio) — alinhado sobe confiança, divergente reduz (`:94-107`), exatamente como documentado. Também expõe `leitura_mercado()` reusando `MarketAgent` para o próprio WIN aparecer no dashboard. | Só tem 1 setup. Não tem VWAP, não detecta reversão, não detecta liquidez/horário (item 3.C da visão lista tudo isso) — nada disso existe no código, apesar do README mencionar "estrutura própria" de forma genérica. Não tem lógica de "falso rompimento" explícita (H3 do hypothesis.md está documentada mas não implementada como filtro, `hypothesis.md:39-41`). |
| Risk Agent | `agents/risk_agent.py:52-180` | Após a correção Fase 1b: `EstadoRisco` com contador de perdas consecutivas persistente entre dias + cooldown de 1 dia desacoplado (`:52-128`). `RiskAgent.decide()` (`:142-179`) é estritamente binário: aprova com `tamanho=RISCO_POR_OPERACAO` fixo (1%) ou veta com `tamanho=0.0`. Único ponto de veto no pipeline, nunca contornado (confirmado por teste e por 2.156 decisões reais, auditoria seção 1.3). | Não ajusta tamanho por confiança/volatilidade (auditoria 2.3 — a docstring já promete isso, o código não entrega). Não tem exposição agregada (só existe 1 posição possível por vez, nunca múltiplos bots/estratégias). Não tem noção de "capital em risco por estratégia correlacionada" — conceito inexistente no código atual. |
| Committee Agent | `agents/committee_agent.py:17-71` | Consolida `ContextRead + WinSignal + RiskDecision` em uma única `CommitteeDecision` com `justificativa: list[str]` construída linha a linha a partir de dados reais (não texto fixo — auditoria seção 1.7). Regra de veto absoluto (`:51`). Confiança final pondera confiança do sinal pela confiança do contexto. | Sempre produz exatamente 1 decisão (comprar/vender/nenhuma) para 1 único instrumento (WIN) — não existe "reduzir/aumentar posição" nem "alterar gerenciamento" (item 3.F da visão lista essas opções; só 3 das ~7 ações-alvo existem). Não preserva divergência entre agentes como objeto de primeira classe — hoje a única "divergência" registrada é a do Context Agent (par sp500×nasdaq); não há registro de quando WIN diverge do Risk, por exemplo (porque o Risk nunca "discorda", só veta). |

### 1.2 Motor de backtest/simulação

- `engine/backtest.py:62-183` (`run_backtest`): itera dia a dia sobre a **interseção de datas dos 6 ativos** (`_alinhar_datas`, `:54-59` — faz interseção pura, perde ~3,9% dos dias de pregão do WIN por diferença de calendário de feriados, conforme auditoria seção 4.1). Para cada dia: roda os 9 agentes, produz 1 `CommitteeDecision`, e **se e só se** a ação for comprar/vender, abre 1 trade fictício que **sempre** sai na barra seguinte (`datas_comuns[i + 1]`, `:123`) — holding fixo de exatamente 1 barra, sem stop, sem alvo, sem gestão de posição ao longo do tempo. Não há conceito de posição que sobrevive além dessa 1 barra, nem de múltiplas posições simultâneas (o próprio motor garante isso por construção — nunca duas entradas sobrepostas, auditoria seção 1.10). Entrada e saída usam o preço de fechamento do mesmo candle que gera o sinal (decisão de design documentada, `backtest.py:17-20`, não um bug — mas é uma simplificação que não sobrevive a dados intraday/execução real).
- `engine/simulate.py:53-148` (`run_simulate`, "modo sombra"): reaplica o pipeline sobre o dado mais recente, persiste em `data/processed/sim_state.json`. Só suporta **1 posição por vez, 1 instrumento (WIN), 1 estratégia (breakout)**. O holding aqui **não é determinístico** — fecha a posição aberta anterior usando "o fechamento mais recente disponível quando a função for chamada de novo" (auditoria seção 6.5) — ou seja, se o script roda 1x/dia o holding é ~1 dia, mas se roda a cada 2 dias o holding efetivo muda silenciosamente, sem validação.
- `engine/metrics.py`: win rate, profit factor, expectancy, max drawdown, Sharpe (corrigido na Fase 1 para usar série diária completa de equity, `metrics.py:48-86`), distribuição de ganhos/perdas, maior sequência de perdas, desempenho por regime (quebra os trades por `contexto_risk_appetite` registrado no momento do trade, `:119-133`).
- `engine/montecarlo.py:52-80`: bootstrap com reposição sobre os retornos reais por trade (não série sintética) — mede sensibilidade à ordem dos trades observados, não gera informação nova sobre cenários não vistos (ressalva já documentada e reconfirmada em todos os 3 relatórios de auditoria).

### 1.3 Dashboard

`dashboard/app.py:1-148`: Streamlit single-page, sem autenticação, sem multi-tab real. Mostra, lendo apenas 2 arquivos JSON estáticos (`sim_state.json`, `backtest_summary.json`) — **nunca chama os agentes/engine diretamente**, é um leitor puro de snapshot:
1. Leitura dos 6 agentes de mercado (cards por mercado).
2. Cenário do Context Agent.
3. Última decisão do Comitê com justificativa.
4. Posição fictícia + capital (1 posição possível).
5. Métricas de backtest + equity curve + Monte Carlo.

Não existe nenhuma das 6 áreas-alvo da visão (Overview, Live Simulation multi-bot, Portfolio, Research Lab, Agents com histórico de decisões/divergências, Research History) — o dashboard atual é, na prática, só uma fração do que seria "Overview" + "Live Simulation" de 1 único bot, mais a aba de backtest.

### 1.4 Dados

`engine/data_loader.py:31-92`: fonte única é `yfinance`, 6 tickers fixos, granularidade `interval="1d"` (`:69`), cache em parquet por nome, sem abstração de "fonte de dados" — `load_ticker`/`load_all` chamam `yf.download` diretamente dentro da função, sem interface/protocolo que outra fonte (ex: MT5) pudesse implementar. O WIN é o proxy `^BVSP` (documentado em 5+ lugares, auditoria seção 1.2) — sem rolagem de contrato, sem ajuste diário B3, valor por ponto incompatível com o contrato real (auditoria seção 5.1).

### 1.5 O que está estruturalmente ausente hoje (base para a seção 3)

- **Nenhum scheduler nem processo de longa duração.** Todo o pipeline (`data_loader`, `backtest`, `montecarlo`, `simulate`, `dashboard`) é invocado manualmente via `python -m engine.X` ou `streamlit run`. Não há cron, worker, fila, nem supervisor de processo. `engine/simulate.py` até é projetado para ser "chamado repetidamente" (`:10-14`), mas quem decide quando chamar é um humano — não existe nenhum agendador dentro do repositório.
- **Nenhuma memória estruturada e consultável de pesquisa.** `docs/research_log.md` é markdown solto, escrito manualmente por mim/você em cada sessão — não é parseável por um agente, não tem schema, não é possível "consultar antes de nova pesquisa" programaticamente. `research/001-breakout-false-breakout/hypothesis.md` é o único artefato de hipótese, também markdown solto, sem versionamento de parâmetros testados nem registro estruturado de resultado.
- **Nenhuma camada de "famílias de estratégia".** Existe exatamente 1 setup implementado (breakout/false breakout) acoplado dentro de `WinAgent`. Não há abstração de "Strategy" (classe/interface comum que uma família de hipóteses implementaria) nem registro de quais famílias já foram tentadas.
- **Nenhum Portfolio Manager nem múltiplos bots.** O motor processa exatamente 1 instrumento (WIN) com exatamente 1 estratégia e no máximo 1 posição aberta por vez — não existe o conceito de "bot" como entidade com capital próprio, nem de portfólio agregando vários bots.
- **Nenhuma abstração de execução/MT5 Adapter.** `data_loader.py` chama `yfinance` diretamente; `backtest.py`/`simulate.py` calculam P&L inline usando os mesmos preços de `yfinance` — não há `MarketDataInterface`, `OrderExecutionInterface`, `SimulationAdapter` ou qualquer ponto de troca de fonte sem tocar na lógica dos agentes/engine.

---

## 2. Arquitetura-alvo (resumo estruturado, sem perder responsabilidades)

**A-E. Agentes de análise** — Market Agents (5) → Context Agent → WIN Agent → Risk Agent (autoridade independente de veto: risco/operação, nº contratos, exposição total, perda diária, drawdown, perdas consecutivas, circuit breaker, stops, risco agregado entre estratégias correlacionadas, limites de capital, condições anormais de execução) → Trading Committee/Decision Agent (decide comprar/vender/não operar/manter/reduzir/aumentar/encerrar/alterar gerenciamento, com justificativa+confiança+estratégia responsável, preservando discordâncias) → Portfolio Manager (distribui capital entre bots, evita concentração, identifica correlação entre estratégias, controla exposição agregada, decide caixa vs. operar, avalia contribuição por bot, aposenta/coloca em quarentena).

**D (expandido). Strategy Research Agents** — pesquisam famílias de hipóteses (trend following, momentum, breakout, ORB, mean reversion, VWAP reversion, volatility expansion/contraction, horário, regime, multi-fator) e **sugerem hipóteses novas** com base em evidência anterior — não só testam uma lista fixa.

**5. Autonomia de trading simulado** — bots com carteira própria (capital, posições, ordens, regras de gerenciamento), cada um avaliando mercado continuamente, pedindo autorização ao Risk Engine, abrindo/gerenciando/encerrando posição ao longo do tempo (não 1 barra fixa), registrando P&L/exposição/motivo, avaliando o próprio desempenho. Múltiplos bots simultâneos. Caixa é decisão válida.

**6. Evolução de estratégias** — sistema de estados RESEARCH → BACKTEST → VALIDATION → PAPER TRADING → APPROVED/REJECTED/QUARANTINED com critérios auditáveis (nº de operações, expectancy, profit factor, drawdown, Sharpe correto, custos reais, robustez/estabilidade de parâmetro, out-of-sample, múltiplos regimes, Monte Carlo quando apropriado, ausência de look-ahead, comparação com benchmark). Suspensão autônoma de estratégia deteriorada.

**7. Memória persistente** — hipóteses, estratégias, experimentos, parâmetros, versões de código, dados/períodos usados, resultados, decisões, rejeitadas+motivo, aprovadas+histórico, mudanças de regime, aprendizados, pesquisas futuras. Consultada ANTES de nova pesquisa.

**8. Camadas preparatórias para MT5 (sem implementar agora)** — Market Data Interface, Strategy Engine, Decision Engine, Portfolio Engine, Risk Engine, Order Execution Interface, Position Manager, Simulation Adapter, MT5 Adapter, todas separadas de forma que trocar simulação→MT5 não exija reconstruir agentes/engine/Risk/Portfolio. Proteções futuras: ordens duplicadas, divergência de posição, perda de conexão, execução parcial, falha de comunicação, estado desconhecido.

**9. Autonomia operacional** — scheduler, execução contínua, workers, filas de pesquisa, persistência, recuperação de falha, retry controlado, logs, monitoramento, alertas, controle de custo de LLM, limites de processamento, kill switch, health check, prevenção de loop improdutivo/pesquisa redundante, retomada após reinício, gestão de processo travado, relatórios periódicos, notificação só em evento relevante.

**10. Dashboard-alvo** — Overview, Live Simulation (multi-bot), Portfolio, Research Lab, Agents (estado/decisões/divergências/contribuição), Research History.

---

## 3. Diferenças identificadas

### 3a. Já existe e pode ser reaproveitado DIRETAMENTE

- **Os 5 Market Agents (item 3.A)**: responsabilidade e independência já corretas (`agents/market_agent.py`). Reusáveis como estão para alimentar qualquer evolução futura — só precisam ganhar mais dimensões de leitura com o tempo (não é bloqueador).
- **Context Agent (item 3.B)**: já cumpre exatamente o papel de "consolidar sem determinar a direção do WIN sozinho" (`agents/context_agent.py`). A regra de ouro ("informação externa é filtro, nunca gatilho cego") já está codificada e testada.
- **WIN Agent (item 3.C, parcial)**: a estrutura de "recebe contexto como filtro, nunca bloqueio" está correta e é a base certa para adicionar novos setups/dimensões (VWAP, reversão, liquidez, horário) por cima.
- **Risk Agent como autoridade de veto absoluto (item 3.E, núcleo)**: a regra "ninguém contorna o veto do Risco" já é código real, testada (`test_committee_agent_nunca_aprova_quando_risco_veta`) e validada empiricamente sobre 2.156 decisões reais. Esse núcleo de autoridade é exatamente o padrão que o Risk Engine-alvo precisa preservar ao crescer.
- **Committee/Decision Agent (item 3.F, núcleo)**: justificativa estruturada e rastreável (não caixa-preta) já existe e é genuína (dados reais interpolados, não texto fixo) — é a base certa para expandir o vocabulário de ações.
- **Separação de responsabilidades entre as 5 classes de agente**: já corresponde ao fluxo A→B→C→E→F da visão-alvo; não precisa ser redesenhada, só estendida.
- **Dataclasses de contrato (`agents/base.py`)**: o padrão "contrato explícito entre agentes, sem framework externo" é compatível com crescer para múltiplos bots/estratégias sem reescrita — só precisa de novos campos/contratos (ex: `bot_id`, `estrategia_id`), não de nova arquitetura.
- **`engine/metrics.py`/`engine/montecarlo.py`**: a lógica de cálculo (com as ressalvas estatísticas já documentadas) é reaproveitável para qualquer novo backtest multi-estratégia — não é específica do setup de breakout.

### 3b. Existe mas precisa evoluir significativamente

- **Risk Agent → Risk Engine com exposição agregada**: hoje é binário, 1 instrumento, 1 posição, tamanho fixo (auditoria 2.3). Precisa ganhar: tamanho graduado por confiança/volatilidade, exposição agregada entre múltiplos bots/estratégias, detecção de correlação entre estratégias, limite de capital por bot e global. A mecânica de cooldown/circuit breaker já corrigida (Fase 1b) é a peça certa para generalizar, mas hoje só opera sobre 1 fluxo de decisão — precisa ser repensada para múltiplas fontes de sinal simultâneas.
- **Committee/Decision Agent → vocabulário de decisão mais rico**: hoje só produz comprar/vender/nenhuma para 1 instrumento. Precisa de reduzir/aumentar/encerrar/alterar gerenciamento, e de preservar divergência entre agentes como dado estruturado (hoje só existe a divergência categórica sp500×nasdaq do Context Agent — não há registro de "o WIN divergiu do Risco" ou equivalente, porque o Risco só veta, nunca "discorda" de forma registrada).
- **Backtest/simulate (single-bot, single-estratégia, holding fixo de 1 barra) → motor multi-bot/multi-estratégia com Position Manager real**: `engine/backtest.py` e `engine/simulate.py` precisam deixar de assumir "1 trade por vez, sempre 1 barra de holding, sempre o mesmo instrumento". Isso é pré-requisito direto da seção 5 da visão (gestão de posição real: atualizar stop, parciais, encerrar quando a lógica — não o calendário — decidir).
- **Dashboard → 6 áreas-alvo**: hoje cobre fragmentos de "Overview" e "Live Simulation" para 1 único bot. Precisa crescer para Portfolio, Research Lab, Agents (histórico/divergências/contribuição) e Research History — não é um redesenho visual, é a adição de fontes de dados estruturadas (que hoje não existem) por trás de cada aba nova.
- **`research/001-breakout-false-breakout/hypothesis.md` + `docs/research_log.md` → memória persistente estruturada**: o conteúdo intelectual (pergunta, hipóteses H1/H2/H3, critério objetivo) é reaproveitável como o PRIMEIRO registro dentro de uma futura base de memória — mas o formato (markdown solto) precisa se tornar dado estruturado e consultável antes de qualquer Strategy Research Agent autônomo poder usá-lo.
- **`engine/data_loader.py` → Market Data Interface**: a ideia de "cache local + carregamento por nome" é reaproveitável, mas o acoplamento direto a `yfinance` dentro da função precisa virar uma interface/protocolo (ex: `DataSource.load(nome, periodo) -> DataFrame`) com `YFinanceSource` como uma implementação entre outras possíveis (futura `MT5Source`).

### 3c. Não existe e precisa ser criado do zero

- **Strategy Research Agents que GERAM hipóteses** (item 3.D/4 da visão) — hoje a única "pesquisa" é manual, feita em conversa entre Rodrigo e o agente de código; não há nenhum componente de software que proponha uma nova hipótese a partir de evidência anterior.
- **Portfolio Manager** (item 3.G) — não existe nenhuma noção de múltiplos bots nem de capital distribuído entre estratégias.
- **Position Manager real** (base da seção 5) — gestão de posição ao longo de múltiplos dias com stop/alvo dinâmico, parciais, atualização de stop — hoje a saída é sempre "a barra seguinte", determinística no backtest e não-determinística (dependente de quando o script roda) no `simulate.py`.
- **Memória persistente estruturada e consultável** (item 7) — nenhum banco de dados, nenhum schema, nenhuma API de consulta; hoje é só os 2 arquivos markdown citados.
- **Scheduler/execução contínua/workers/filas de pesquisa** (item 9) — não existe processo de longa duração nenhum no repositório; tudo é `python -m engine.X` manual.
- **MT5 Adapter e as interfaces separadas da seção 8** — `Market Data Interface`, `Order Execution Interface`, `Simulation Adapter` como abstrações explícitas não existem; o acoplamento a `yfinance` é direto.
- **Sistema de estados RESEARCH→BACKTEST→VALIDATION→PAPER TRADING→APPROVED/REJECTED/QUARANTINED** (item 6) — não existe nenhum conceito de "estado de uma estratégia"; o único setup implementado nunca passou por nenhum desses estados de forma explícita (ele simplesmente "é" o código de produção hoje, sem ter sido formalmente "aprovado" por critério algum).
- **Mecanismos de autonomia operacional** (item 9) — kill switch, health check, retry controlado, controle de custo de LLM, prevenção de pesquisa redundante, relatórios periódicos, notificação por evento: nenhum existe.
- **Dashboard: Portfolio, Research Lab, Agents (histórico/divergência/contribuição), Research History** (item 10) — 4 das 6 áreas-alvo não têm nem dado nem UI hoje.

---

## 4. O que bloqueia cada coisa, explicitamente

### 4.1 Impedem autonomia real hoje
- **Ausência total de scheduler/processo de longa duração**: tudo depende de alguém (humano ou agente de código em sessão interativa) invocar `python -m engine.simulate` ou `python -m engine.backtest`. Não há nada no repositório que "continue rodando" sem esse gatilho manual.
- **Ausência de memória persistente estruturada**: sem ela, um futuro Strategy Research Agent não tem como saber "o que já foi tentado" — o único registro (`docs/research_log.md`) não é consultável por software, só por leitura humana/LLM de markdown solto.
- **Ausência de qualquer mecanismo de decisão autônoma de pesquisa**: não há lógica de "qual problema pesquisar a seguir" — hoje essa escolha é 100% humana, feita fora do repositório.

### 4.2 Impedem simulação de posições/gerenciamento de operações
- **Holding fixo de 1 barra em `engine/backtest.py:123`**: a saída do trade é sempre "a data seguinte na interseção de datas", não uma decisão de gerenciamento (stop/alvo/trailing). Isso precisa ser resolvido ANTES de qualquer Position Manager real poder existir — não é possível "gerenciar uma posição ao longo do tempo" num motor que a fecha deterministicamente 1 barra depois, sempre.
- **Holding não-determinístico em `engine/simulate.py:92-115`**: pior ainda para produção contínua — o tempo de holding depende de quando a função é chamada, não de uma regra de saída. Qualquer scheduler que rode `simulate` em intervalo irregular (ex: falha e recupera depois) já corrompe silenciosamente o "tempo de holding" pretendido.
- **1 posição por vez, 1 instrumento**: o modelo de dados de `sim_state.json` (`posicao_aberta` como um único dict opcional, não uma lista/coleção) torna estruturalmente impossível ter múltiplas posições simultâneas sem reescrever o formato de estado.

### 4.3 Dependências para integração futura com MT5
- **`engine/data_loader.py` fortemente acoplado a `yfinance`**: `yf.download()` é chamado diretamente dentro de `load_ticker()` (`:69`) — não há abstração de "fonte de dados" (`DataSource`/`MarketDataInterface`) que uma fonte MT5 pudesse implementar sem tocar nos agentes/engine/backtest.
- **P&L calculado inline em pontos de índice, não em valor financeiro por contrato**: `engine/backtest.py:131` (`delta_pontos_liquido / preco_entrada`) assume que o retorno é uma fração percentual do preço — o contrato WIN real tem valor fixo por ponto (R$0,20/ponto) independente do nível de preço. Essa suposição está espalhada por `backtest.py` e `simulate.py`, não isolada em uma camada de "cálculo de P&L" substituível.
- **Nenhuma `Order Execution Interface`/`Simulation Adapter` separada**: a lógica de "simular uma execução" está misturada com a lógica de decisão dentro do próprio loop do backtest (`backtest.py:120-151`) e do simulate (`simulate.py:93-124`) — não há um ponto único de troca entre "executar em simulação" e "executar via MT5" sem reescrever o motor.
- **Nenhum `Position Manager` separado do motor de backtest**: a posição é um efeito colateral do loop principal, não um objeto gerenciado por um componente dedicado — dificulta reusar a mesma lógica de gerenciamento de posição tanto em simulação quanto (no futuro) com MT5 real.

### 4.4 Gargalos para execução contínua
- **Tudo depende de invocação manual via CLI**: não há daemon, cron, worker, ou qualquer mecanismo de "rodar sozinho".
- **Persistência de estado simplificada**: `sim_state.json` guarda só o estado do único bot/estratégia atual — não há schema que suporte múltiplos bots rodando em paralelo, nem histórico de execuções (cada chamada sobrescreve o arquivo inteiro, `simulate.py:47-50`).
- **Nenhuma recuperação de falha**: se `run_simulate()` lançar uma exceção no meio (ex: yfinance fora do ar), não há retry, não há log estruturado do erro, não há alerta — simplesmente o script termina com traceback e o estado anterior fica "parado no tempo" sem que ninguém seja avisado.
- **Nenhum controle de custo/limite de processamento**: não há nenhum LLM custando dinheiro envolvido hoje (os agentes são 100% regras Python determinísticas, sem chamada a modelo) — mas a visão-alvo (Strategy Research Agents autônomos, críticas de hipótese, etc.) provavelmente vai envolver LLM, e não existe hoje nenhum mecanismo de limite/kill switch para controlar esse custo quando ele aparecer.

### 4.5 O que precisa melhorar antes de iniciar paper trading autônomo
1. Resolver holding fixo de 1 barra / holding não-determinístico (4.2) — sem isso não há "gerenciar posição", só "abrir e fechar no próximo tick disponível".
2. Ter pelo menos uma segunda estratégia/família de hipótese rodando ao lado da V1 (precondição lógica para testar Portfolio Manager e Risk Engine agregado antes de confiar neles em paper trading).
3. Ter execução contínua confiável (scheduler + retry + log) rodando por um período de observação antes de qualquer decisão autônoma real ser tomada sem supervisão.
4. Ter memória persistente estruturada funcionando, para que decisões de paper trading sejam auditáveis programaticamente (não só via leitura humana de JSON/markdown).
5. Resolver as limitações estatísticas já identificadas nas 3 rodadas de auditoria (amostra pequena, IC95 do win rate incluindo 50%, Sharpe baixo) — paper trading autônomo sobre uma estratégia sem edge estatisticamente distinguível de zero não accrescenta sinal, só risco operacional (ainda que simulado).

---

## 5. Roadmap técnico em fases (por dependência real, não ordem arbitrária)

O raciocínio de dependência, explicitado:

- **Memória persistente estruturada deve vir ANTES dos Strategy Research Agents autônomos** — eles precisam consultá-la para não repetir pesquisa já feita; construí-la depois dos agentes autônomos forçaria retrabalho (os agentes já teriam "decidido" sem contexto).
- **Position Manager real (gestão de posição multi-dia) deve vir ANTES de qualquer scheduler de execução contínua "levar a sério" o paper trading** — não faz sentido automatizar a execução de um motor cujo modelo de posição ainda é "1 barra fixa" ou "depende de quando o script roda". Automatizar isso primeiro só automatizaria o bug de holding não-determinístico.
- **Precisa existir mais de 1 estratégia/bot ANTES do Portfolio Manager** — Portfolio Manager administra alocação ENTRE estratégias; com 1 única estratégia (a atual), não há o que alocar/comparar/colocar em quarentena relativo a outra. Construí-lo antes seria código sem caso de uso real para validar.
- **Risk Engine agregado (multi-bot) depende de existir múltiplos bots** — mesma lógica: não é possível testar "exposição agregada entre estratégias correlacionadas" com 1 única estratégia.
- **Interfaces/abstrações (Market Data Interface, Order Execution Interface, Simulation Adapter) devem ser introduzidas ANTES de multiplicar bots/estratégias**, porque cada novo bot escrito direto contra `yfinance`/cálculo inline de P&L aumenta o custo de retrofit depois — introduzir a abstração quando só existe 1 estratégia é mais barato que fazê-lo depois de já existirem N.
- **Dashboard (áreas novas) depende dos dados que cada fase anterior produz** — não há como construir a aba "Research Lab" sem a memória estruturada (Fase 1), nem "Portfolio" sem múltiplos bots (Fase 4), nem "Agents" com histórico de divergência sem o Decision Agent expandido (Fase 3).
- **Autonomia operacional (scheduler, kill switch, etc.) deve ser a ÚLTIMA peça antes de "funcionar sem acompanhamento"** — automatizar a execução de um sistema ainda incompleto (sem Position Manager real, sem múltiplos bots validados) só automatizaria decisões ruins com mais frequência. Autonomia operacional é o selo final sobre um sistema já funcionalmente correto, não um atalho para chegar lá.

### Fase 0 — Fundação de abstrações (pré-requisito de baixo risco, alto valor de desacoplamento)
Introduzir `MarketDataInterface` (contrato sobre `engine/data_loader.py`, com `YFinanceSource` como única implementação hoje) e isolar o cálculo de P&L/execução simulada em um `SimulationAdapter` separado do loop de decisão. Não muda nenhum resultado numérico — é refatoração estrutural pura. Desbloqueia: todo o resto, porque cada fase seguinte (múltiplas estratégias, MT5 futuro) fica mais barata se não precisar retrofitar o acoplamento a `yfinance` depois.

### Fase 1 — Memória persistente estruturada de pesquisa
Criar um armazenamento estruturado (schema mínimo: hipótese, parâmetros, dataset/período usado, versão de código, resultado numérico, decisão — aprovado/rejeitado/arquivado — e motivo) que substitua/complemente `docs/research_log.md` e `research/*/hypothesis.md` de forma consultável por software. Migrar o conteúdo já existente (breakout/false breakout, H1/H2/H3) como o primeiro registro real dessa base. Desbloqueia: qualquer Strategy Research Agent futuro, porque sem isso ele não tem como evitar repetir pesquisa.

### Fase 2 — Position Manager real (gestão de posição multi-dia)
Substituir o holding fixo de 1 barra (`backtest.py:123`) e o holding não-determinístico (`simulate.py:92-115`) por um componente dedicado que gerencia uma posição aberta ao longo de múltiplos dias: regra de stop, regra de saída por tempo máximo (como fallback explícito, não acidental), e abertura para parciais no futuro. Precisa rodar tanto no backtest histórico (reprocessável) quanto no modo sombra. Desbloqueia: paper trading autônomo de verdade (sem isso, "paper trading" é só "backtest rodado 1 dia por vez", que é o que `simulate.py` já faz hoje, de forma frágil).

### Fase 3 — Sistema de estados de estratégia + critérios de promoção
Implementar o ciclo RESEARCH→BACKTEST→VALIDATION→PAPER TRADING→APPROVED/REJECTED/QUARANTINED como estado explícito e versionado por estratégia, com os critérios objetivos já conhecidos pela auditoria (nº de operações, IC do win rate, profit factor, Sharpe com metodologia correta, robustez de parâmetro, out-of-sample, ausência de look-ahead, comparação com benchmark). Aplicar retroativamente à estratégia de breakout atual — hoje ela "é" produção sem nunca ter passado formalmente por esses estados; isso corrige essa lacuna e serve de piloto do próprio sistema de estados. Desbloqueia: decisão objetiva (não subjetiva) de quando uma segunda estratégia está pronta para operar ao lado da primeira.

### Fase 4 — Segunda família de estratégia + Strategy Research Agent (geração de hipótese, ainda supervisionada)
Só agora introduzir a primeira família de hipótese nova (ex: trend following ou mean reversion, conforme preferência do Rodrigo) usando a Fase 1 (memória) para registrar o processo e a Fase 3 (estados) para classificá-la. Construir uma primeira versão do Strategy Research Agent que consulta a memória e sugere a próxima hipótese a testar — ainda com aprovação humana no loop, não autônomo de ponta a ponta. Desbloqueia: ter o "mais de 1 bot" necessário para a Fase 5.

### Fase 5 — Portfolio Manager + Risk Engine agregado multi-bot
Com 2+ estratégias em estados diferentes (uma possivelmente em PAPER TRADING, outra em VALIDATION), construir o Portfolio Manager (alocação de capital, detecção de correlação entre estratégias, decisão de caixa agregada) e expandir o Risk Agent para Risk Engine com exposição agregada entre bots. Essa é a primeira fase em que "múltiplos bots simultâneos" (item 5 da visão) passa a ser real, não hipotético.

### Fase 6 — Dashboard-alvo (6 áreas)
Construir Research Lab e Research History (dados já existem desde a Fase 1), Portfolio (dados desde a Fase 5), Agents com histórico/divergência/contribuição (requer expandir o Committee/Decision Agent para registrar divergência de forma estruturada, não só a atual divergência categórica do Context Agent). Pode ser paralelizada com a Fase 5 nas partes cujo dado já existe (Research Lab/History).

### Fase 7 — Autonomia operacional (scheduler, execução contínua, kill switch, health check, LLM cost control)
Só depois do sistema já ser funcionalmente completo (Position Manager real, múltiplas estratégias, Portfolio Manager, memória estruturada): introduzir o processo de longa duração, scheduler, retry, logs, alertas, kill switch, health check, controle de custo de LLM (relevante a partir do momento em que o Strategy Research Agent passar a usar LLM de fato, o que pode já ter começado na Fase 4). Esta é a fase que transforma "sistema correto operado manualmente" em "sistema correto operado sozinho".

### Fase 8 — Camada de preparação MT5 (ainda sem conectar)
Formalizar as interfaces da seção 8 da visão (`Order Execution Interface`, `Position Manager` já construído na Fase 2 fica reusável aqui, `MT5 Adapter` como stub/esqueleto sem implementação real de rede) — só esqueleto e contrato, sem habilitar execução real. Deliberadamente a última fase porque depende de todas as camadas anteriores já estarem corretamente separadas (Fase 0 começou esse trabalho; aqui ele se completa).

---

## 6. Primeira fase de implementação recomendada

**Fase 0 + Fase 1 combinadas** (escopo único, deliberadamente pequeno):

1. **Introduzir `MarketDataInterface`** — um protocolo/classe-base simples em `engine/data_loader.py` (ou novo módulo `engine/data_source.py`) com um método `load(nome, periodo) -> DataFrame`, e fazer `YFinanceSource` implementá-lo mantendo exatamente o comportamento atual (mesmo cache parquet, mesmos tickers). Nenhum agente muda. Nenhum número de backtest muda.
2. **Isolar o cálculo de P&L/execução simulada** de dentro de `engine/backtest.py`/`engine/simulate.py` para um módulo dedicado (ex: `engine/execution.py`), com uma função pura `simular_fechamento(preco_entrada, preco_saida, direcao, custo, slippage, tamanho) -> resultado` reusada por ambos os chamadores. De novo: sem mudar nenhum número, só reorganizar.
3. **Criar o esquema mínimo de memória de pesquisa** — pode começar simples (ex: 1 arquivo JSON ou SQLite local em `data/processed/research_memory.json`/`.db`, não precisa de infraestrutura externa) com os campos: `id`, `hipotese`, `familia`, `parametros`, `dataset_periodo`, `versao_codigo`, `resultado_resumo`, `estado` (ainda sem o ciclo completo da Fase 3 — só um campo livre por ora), `motivo_decisao`, `data_registro`. Migrar o conteúdo de `research/001-breakout-false-breakout/hypothesis.md` + o resultado final já auditado (120 trades, Fase 1b) como o primeiro registro real.
4. **Um script/módulo de consulta** (`engine/research_memory.py`) com funções `registrar_experimento(...)` e `consultar_experimentos(familia=None, estado=None)` — interface mínima que qualquer Strategy Research Agent futuro vai chamar.

**Por que esta é a primeira fase**: é a única combinação de passos que (a) não toca em nenhuma lógica de trading/risco existente (baixo risco, fácil de revisar), (b) desbloqueia TODAS as fases seguintes sem exigir decisão de design ainda não tomada (ex: não precisa decidir ainda como será o Position Manager, só precisa que o P&L já esteja isolado o suficiente para o Position Manager poder chamá-lo depois), e (c) resolve a dependência mais citada na seção 5: Strategy Research Agents autônomos (fase mais "visionária" do pedido do Rodrigo) são estruturalmente impossíveis sem memória consultável — e essa memória é mais barata de construir agora, com 1 única estratégia para migrar, do que depois, com N estratégias não registradas de forma estruturada.

---

## 7. Critério objetivo de "autonomia suficiente para funcionar sem acompanhamento cotidiano"

Proposta de critério verificável (não vago), a ser avaliado só depois que as Fases 0-7 acima estiverem implementadas — este critério é o "teste de aceite" final, não algo a buscar hoje:

1. **Disponibilidade**: o processo de execução contínua (scheduler) roda **30 dias corridos consecutivos** sem nenhuma exceção não tratada que exija intervenção manual para o sistema voltar a funcionar (falhas tratadas com retry/log/alerta não contam como quebra, desde que o sistema se recupere sozinho).
2. **Produção de pesquisa**: o sistema registra, na memória estruturada (Fase 1), **pelo menos 1 experimento novo por semana** (hipótese testada, resultado e decisão RESEARCH/BACKTEST/VALIDATION/REJECTED/ARQUIVADO) sem que um humano tenha disparado manualmente esse experimento específico.
3. **Decisão de caixa vs. operar sem input humano**: em **100% das avaliações diárias** de cada bot ativo, a decisão de operar ou ficar em caixa é tomada e registrada pelo próprio pipeline (Risk Engine + Committee/Decision Agent), nunca exigindo um humano "liberar" a operação do dia.
4. **Nenhum trade (simulado) executado sem passar pelo Risk Engine**: auditável 100% das vezes — toda entrada registrada na memória/estado tem uma `RiskDecision` associada que a aprovou, sem exceção (continuação direta da garantia já validada hoje para o Risk Agent original).
5. **Kill switch funcional e testado**: existe um mecanismo documentado e testado que, acionado manualmente ou por condição automática (ex: drawdown agregado acima de limite X), interrompe TODOS os bots simultaneamente em menos de 1 ciclo de avaliação, e o sistema confirma (via log/alerta) que parou.
6. **Sem pesquisa redundante**: ao longo dos 30 dias do teste, **zero experimentos** registrados na memória repetem exatamente a mesma hipótese+parâmetros+dataset já testados antes (verificável consultando a própria memória).
7. **Notificação seletiva**: o volume de notificações ao Rodrigo ao longo dos 30 dias é compatível com "eventos relevantes" (ex: nova estratégia promovida/rejeitada, kill switch acionado, falha não recuperada) — não uma notificação por avaliação diária de rotina. Critério numérico sugerido: menos de 1 notificação por dia em operação normal.
8. **Custo de LLM sob controle**: se Strategy Research Agents já estiverem usando LLM nessa fase, o custo diário/semanal fica dentro de um limite configurado e documentado, com o próprio sistema se autolimitando (não gastando além do limite) sem intervenção manual.

Somente quando os 8 critérios acima forem verificados simultaneamente (não isoladamente) é que o sistema pode ser considerado "suficientemente autônomo para funcionar sem acompanhamento cotidiano" — e mesmo assim, isso se refere exclusivamente à operação em **simulação**; nenhum dos critérios acima implica ou recomenda habilitar trading real.
