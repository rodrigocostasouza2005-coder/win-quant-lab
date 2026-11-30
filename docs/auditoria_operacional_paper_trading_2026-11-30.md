# Auditoria operacional + fortalecimento do Paper Trading Engine

Data: 2026-11-30 (sessão de evolução autônoma, pós-ativação real)

**Método**: leitura direta do código (`engine/paper_trading_engine.py`),
não confiando nos relatórios anteriores desta mesma sessão — conferido
contra o checklist operacional explícito do Rodrigo (coleta de
candles, timestamps, candle duplicado/atrasado, falhas de conexão,
persistência, recuperação após crash, prevenção de duplicação,
sincronização scheduler↔engine, abertura/encerramento de pregão, kill
switch, logs, health check).

---

## 1. Gaps reais encontrados (confirmados por leitura de código, não suposição)

| Item do checklist | Estado antes | Achado |
|---|---|---|
| Kill switch | **Ausente** | `engine/scheduler.py` (modo sombra diário) tem kill switch — `engine/paper_trading_engine.py` não tinha nenhum. Gap real, não cosmético: sem isso, não havia forma de interromper o motor intraday sem editar código/desregistrar a tarefa do Windows. |
| Health check | **Ausente** | Mesma lacuna — sem visibilidade de "está atrasado?", "o kill switch está ativo?", sem reler manualmente o JSONL de eventos. |
| Observabilidade de gap de candle | **Silenciosa** | A gestão de posição já tratava corretamente múltiplos candles acumulados entre ticks (ex: agendador atrasou), mas nada registrava esse gap — um atraso real do agendador passaria despercebido no feed de eventos. |

Os demais itens do checklist (persistência, recuperação após
reinício, lock de concorrência, candle duplicado, fechamento de
pregão, falha de fonte de dados) **já estavam implementados e
testados** na entrega anterior (25 testes) — confirmado relendo o
código, não reaproveitando a afirmação do relatório anterior sem
checar.

---

## 2. O que foi corrigido

### 2.1 — Kill switch (`KILL_SWITCH_PATH`, dedicado, separado do modo sombra)

Arquivo-flag próprio (`data/processed/paper_trading_kill_switch.flag`)
— deliberadamente **não** compartilhado com o kill switch do modo
sombra diário (`engine.scheduler.KILL_SWITCH_PATH`), porque são 2
sistemas independentes; acionar um não deve afetar o outro
silenciosamente.

**Semântica escolhida (diferente do modo sombra)**: no modo sombra,
kill switch = *pular o ciclo* (nada a gerenciar, é só observação). No
paper trading, uma posição fictícia pode estar aberta — "pular o
ciclo" deixaria essa posição **sem gestão nenhuma** enquanto o kill
switch estivesse ativo, o que é o oposto de uma parada de emergência
seguro. Por isso, aqui o kill switch **fecha qualquer posição aberta
imediatamente** (motivo `"kill_switch_acionado"`, nunca abandonada em
silêncio) e só depois para a sessão. Se a busca de preço fresco falhar
no momento do acionamento, usa o último preço conhecido (última
marcação a mercado) em vez de bloquear o encerramento — testado
explicitamente.

### 2.2 — `health_check()`

Resume: status de exibição, `sessao_id`, kill switch ativo,
último erro, se há posição aberta, nº de trades na sessão, timestamp
do último candle processado, e um **cálculo de atraso** (minutos desde
o último candle processado, só quando sessão ativa e mercado aberto) —
um atraso muito maior que `STALENESS_ALERTA_MINUTOS` (20min, ~4
ticks perdidos) sinaliza que a tarefa agendada pode ter parado de
rodar, sem exigir que alguém abra o Agendador de Tarefas do Windows
para descobrir isso.

### 2.3 — Log de gap de candles

Quando mais de 1 candle novo aparece entre 2 ticks (ex: agendador
atrasou, máquina hibernou), um evento `"gap_de_candles_detectado"` é
registrado explicitamente no feed — não muda nenhuma lógica (a gestão
de posição já reprocessava corretamente barra a barra), só torna o
atraso **auditável** em vez de silencioso.

---

## 3. Testes (10 novos, 169 no total do projeto)

Kill switch: liga/desliga, aciona sem posição (só para sessão), aciona
com posição aberta (fecha e nunca abandona), aciona com falha de busca
de preço (usa o último preço conhecido). Health check: sem sessão
ativa, detecta atraso real, sem atraso logo após um tick, reflete kill
switch ativo. Gap de candle: detectado quando há salto de candles,
ausente quando são sequenciais.

Um bug de **construção de teste** (não do código) foi encontrado e
corrigido no processo: o teste de atraso usava o parâmetro `agora` do
tick (que só controla o status do mercado) como se fosse o timestamp
do candle de dado (que é independente, vem da fixture sintética) —
corrigido lendo o timestamp real persistido em vez de assumir.

---

## 4. Achado crítico pós-ativação: atraso ESTRUTURAL de ~20 minutos no yfinance (medido, não suposto)

O próprio `health_check()` recém-criado, rodado contra a sessão real já
em operação, acusou `atraso_alerta=True` — investigação (não assumida
como falha do agendador) revelou a causa real: medindo os 6 primeiros
ticks reais (`engine.scheduler`/Task Scheduler, 10h05–10h30 B3), o
candle mais recente que o yfinance entrega para `^BVSP` intraday fica
**consistentemente ~20,1 minutos atrás** do horário real do tick
(desvio menor que 3 minutos entre as 6 medições — não é instabilidade
pontual de rede, é uma característica estrutural da fonte gratuita).

| Tick (hora real) | Candle mais recente disponível | Atraso |
|---|---|---|
| 10h22 | 10h05 | 17,5 min |
| 10h30 | 10h10 | 20,1 min |
| 10h35 | 10h15 | 20,1 min |
| 10h40 | 10h20 | 20,1 min |
| 10h45 | 10h25 | 20,1 min |
| 10h50 | 10h30 | 20,1 min |

**Consequência prática**: `STALENESS_ALERTA_MINUTOS` original (20min)
dispararia alerta falso **sempre**, mesmo com o agendador funcionando
perfeitamente — porque 20min é, na prática, o próprio atraso normal da
fonte, não um sinal de problema. Recalibrado para **35 minutos**
(margem de ~3 ticks acima do atraso estrutural conhecido antes de
alertar).

**Isto também muda como o sistema deve ser descrito**: não é
"tempo real" no sentido estrito — é simulação reagindo a dado com
~20 minutos de atraso estrutural. Atualizado no aviso do Streamlit e
no docstring do módulo, para nunca dar a impressão de operação ao vivo
instantânea quando na prática há esse atraso medido.

---

## 5. Resumo

Fortalecimento operacional do Paper Trading Engine: kill switch
dedicado (com semântica de fechamento seguro de posição, diferente do
modo sombra), health check (incluindo detecção de atraso do
agendador), e log de gap de candles. 10 testes novos, 169 no total,
zero regressão. Nenhuma mudança na lógica de decisão/sinal/risco —
tudo aditivo, em cima do motor já validado ao vivo nesta mesma sessão.
