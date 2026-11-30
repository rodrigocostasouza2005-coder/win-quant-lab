# Fase 7 — Autonomia operacional (escopo parcial: lógica, sem ativação no SO)

Data: 2026-11-29
Base: `docs/roadmap_autonomia_2026-11-29.md` (seção 5, "Fase 7").

**Ajuste de escopo, declarado antes de qualquer código**: a Fase 7
inclui "scheduler, execução contínua, workers, filas de pesquisa,
persistência, recuperação de falha, retry controlado, logs,
monitoramento, alertas, controle de custo de LLM, limites de
processamento, kill switch, health check...". Esta entrega cobre a
**lógica** (retry, log estruturado, kill switch, health check) como
código Python testável. **Não registra nenhuma tarefa agendada no
sistema operacional** (Windows Task Scheduler) — isso faria o modo
sombra começar a rodar sozinho, repetidamente, na máquina do Rodrigo,
sem supervisão. Isso é uma mudança de natureza diferente de qualquer
decisão técnica reversível já tomada neste projeto (criar um processo
que roda indefinidamente, consumindo rede/CPU, mesmo que só em modo
simulação) — fica para o Rodrigo decidir e ativar explicitamente (seção
4 abaixo tem o passo a passo).

---

## 1. Por que isto é seguro de construir (e ativar, quando o Rodrigo quiser) mesmo sem nenhuma estratégia em PAPER_TRADING

`engine/simulate.py::run_simulate()` é modo sombra **puro**: zero
dinheiro real, zero conexão a corretora/MT5, zero ordem. Rodar isso
continuamente não depende de nenhuma estratégia ter sido promovida pela
Fase 3/5 — shadow mode é, por definição, a etapa de **observação antes**
da promoção, não depois. O breakout (VALIDATION) pode ser observado em
modo sombra continuamente sem nenhum risco adicional (nem fictício) —
isso é inclusive o que a metodologia do projeto já previa desde antes da
Fase 7 (ver [[project_win_quant_lab]], "Fases adicionadas à metodologia
por causa do multiagente": shadow mode antes de paper trading).

---

## 2. O que foi construído

- `engine/scheduler.py`:
  - `rodar_ciclo()` — executa `run_simulate()` com até 3 tentativas
    (configurável), espera entre tentativas, nunca levanta exceção (um
    scheduler externo que chame isto em loop não quebra por 1 falha).
  - Kill switch: `ativar_kill_switch()`/`desativar_kill_switch()`/
    `esta_kill_switch_ativo()` — arquivo-flag simples
    (`data/processed/kill_switch.flag`), sem dependência externa. Se
    ativo, `rodar_ciclo()` **pula** o ciclo sem nunca chamar
    `run_simulate` (testado explicitamente — `funcao_simulate` nunca é
    invocada).
  - Log estruturado: `data/processed/scheduler_log.jsonl` (1 linha JSON
    por tentativa/ciclo — `success`/`retry`/`error`/`skipped_kill_switch`,
    com timestamp UTC).
  - `health_check()` — resume as últimas 50 entradas do log por status +
    se o kill switch está ativo agora.
- `tests/test_scheduler.py` — 8 testes (kill switch liga/desliga, ciclo
  pulado quando ativo, sucesso de primeira, retry até sucesso, esgota
  tentativas sem levantar exceção, log em ordem, health check, garantia
  de que falha nunca propaga). Todos usam `funcao_simulate` injetada —
  **nenhum teste chama rede/yfinance de verdade**.
- `.gitignore` — `data/processed/*.jsonl` e `*.flag` adicionados (estado
  operacional regenerável, mesmo tratamento de `sim_state.json`/
  `backtest_summary.json`).

99 testes passam no total (91 anteriores + 8 novos). Nenhum outro
arquivo tocado.

---

## 3. O que este scheduler NÃO faz (limitações explícitas)

- **Não está registrado em nenhum agendador do sistema operacional** —
  hoje, chamar `rodar_ciclo()` continua exigindo alguém (ou algo) invocar
  o processo Python. "Execução contínua" de verdade exige a ativação da
  seção 4.
- **Sem controle de custo de LLM** — não é necessário hoje porque
  nenhum agente deste projeto chama LLM (todos são regras Python
  determinísticas, confirmado na auditoria da Fase 0+1) — mas o item
  está citado no roadmap para quando o Strategy Research Agent
  (`agents/research_agent.py`) evoluir para usar LLM de fato (ainda não
  usa).
- **Sem fila de pesquisa nem worker separado** — `rodar_ciclo()` só
  cobre o modo sombra (`run_simulate`), não uma fila de experimentos do
  Strategy Research Agent rodando em paralelo.
- **`health_check()` não mede "uptime" de um processo de longa duração
  real** — só resume o log existente; não há processo supervisor hoje
  que o `health_check` possa consultar sobre si mesmo.
- **Nenhum alerta é enviado a lugar nenhum** — o log é passivo (arquivo
  local); não há e-mail/Slack/notificação quando um ciclo falha
  repetidamente. Extensão natural futura, não construída aqui.

---

## 4. Como ativar execução contínua de verdade (decisão do Rodrigo)

Isto **não foi feito** nesta entrega. Quando o Rodrigo quiser ativar:

**Opção simples (Windows Task Scheduler, recomendada para 1 máquina)**:
criar uma Tarefa Agendada que roda 1x por dia de pregão (ex: 18h,
depois do fechamho do mercado) o comando:
```
python -m engine.scheduler
```
(seria necessário adicionar um bloco `if __name__ == "__main__":
print(rodar_ciclo())` a `engine/scheduler.py` — 2 linhas, não incluídas
nesta entrega para não sugerir que a tarefa já está pronta para
agendar sem revisão).

**Para desativar em qualquer momento** (sem precisar remover a tarefa
agendada): `python -c "from engine.scheduler import ativar_kill_switch;
ativar_kill_switch('motivo')"` — o próximo ciclo agendado vai pular
automaticamente, de forma auditável (o arquivo + o log mostram quando e
por quê).

---

## 5. Resumo

Lógica de execução contínua para o modo sombra implementada e testada
(`engine/scheduler.py`, 8 testes, 99 no total do projeto): retry
controlado (até 3 tentativas, nunca propaga exceção), log estruturado
em JSONL, kill switch por arquivo-flag (testado para nunca executar o
ciclo quando ativo), health check que resume o histórico recente.
Deliberadamente **não ativado no sistema operacional** — isso
transformaria um módulo de código em um processo real rodando sozinho
na máquina do Rodrigo, uma decisão de natureza diferente das decisões
técnicas reversíveis cobertas pela autonomia desta sessão. Passo a passo
de ativação documentado na seção 4, para quando o Rodrigo decidir.
