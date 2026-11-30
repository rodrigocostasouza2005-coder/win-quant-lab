# Auditoria — Paper Trading Intraday Contínuo

Data: 2026-11-30
Contexto: mudança explícita de prioridade pedida pelo Rodrigo — sair de
"backtest + modo sombra 1x/dia" para "simulação intraday contínua
durante o pregão, com Streamlit mostrando o laboratório trabalhando".

**Método**: leitura de código real (`engine/*`, `agents/*`,
`dashboard/app.py`) + teste empírico real contra `yfinance` (não
suposição) antes de qualquer decisão de arquitetura.

---

## 1. O que já existe e é 100% reaproveitável

- `engine/position_manager.py` (`abrir_posicao`/`avaliar_saida`) — a
  lógica de stop ATR + holding máximo é **agnóstica à duração da
  barra**: ela só conta "barras" e usa High/Low/Close — funciona
  identicamente sobre candles de 5 minutos. `MAX_BARRAS_HOLDING` é hoje
  uma constante de módulo fixa (5) — vou adicionar um parâmetro
  opcional em `avaliar_saida` pra poder usar um holding diferente em
  intraday sem duplicar a função.
- `engine/execution.py::simular_fechamento` — função pura, já reusada
  para marcação a mercado (Fase 2) — reaproveitável sem mudança.
- `agents/risk_agent.py::EstadoRisco` — já é baseado em "chave de dia"
  (`_chave_dia`), funciona igual com barras intraday (circuit
  breaker/perda diária continuam por dia de calendário, não por barra).
- `agents/committee_agent.py`, `agents/context_agent.py` — sem mudança.
- `engine/data_source.py::MarketDataInterface` (Protocol) — o contrato
  já existe; só falta uma 2ª implementação para granularidade intraday
  (o `YFinanceSource` atual está hardcoded em `interval="1d"`).
- `engine/scheduler.py` — o padrão (retry/log/kill switch) é
  reaproveitável para um scheduler de frequência mais alta, só muda a
  função injetada e o agendamento externo (Task Scheduler a cada N
  minutos em vez de 1x/dia).

## 2. Achados críticos (testados empiricamente, não assumidos)

### 2.1 — yfinance TEM dado intraday real para `^BVSP`

Testado agora (`yf.download("^BVSP", interval="1m"/"5m"/"15m", ...)`):

| Interval | Período disponível | N barras |
|---|---|---|
| `1m` | ~7 dias | ~2930 |
| `5m` | ~60 dias | ~5023 |
| `15m` | ~60 dias | ~1675 |

OHLC real e coerente (não placeholder). **Decisão**: usar `5m` como
padrão — 60 dias de histórico dá aquecimento suficiente para
ATR(14)/SMA(50) em escala intraday, e granularidade razoável para não
gerar ruído excessivo. `1m` fica disponível como opção, documentada,
mas não é o padrão (menos histórico, mais ruído, maior volume de
ciclos).

### 2.2 — Volume intraday é SEMPRE ZERO (achado crítico, não amenizado)

```
yf.download("^BVSP", period="5d", interval="1m")["Volume"].describe()
-> mean=0, std=0, max=0 (2091 de 2091 barras)
```

Isso **não é falha de amostra** — `^BVSP` é um índice, yfinance não
agrega volume de índice intraday. **Consequência direta**: o filtro de
volume de `agents/strategy.py::EstrategiaBreakoutFalseBreakout`
(`volume_atual >= multiplicador x media_volume`) nunca confirma com
volume=0 — a estratégia de breakout, usada como está, ficaria
**permanentemente inativa** em modo intraday (todo sinal cairia em
"sem confirmação de volume").

**Decisão**: adicionar um parâmetro `exigir_volume: bool = True` em
`EstrategiaBreakoutFalseBreakout` (default preserva 100% o
comportamento atual/diário — regressão provada por teste). Em modo
intraday, instanciar com `exigir_volume=False`, e documentar essa
ausência de confirmação de volume explicitamente em cada sinal gerado
(campo `motivo`) e na interface — nunca escondida como se o filtro
estivesse ativo.

### 2.3 — WIN como proxy `^BVSP` fica MAIS problemático intraday, não menos

Diariamente, o spread entre o índice à vista e o contrato futuro WIN
tende a convergir no fechamento. Intraday, o contrato futuro
(WIN) e o índice à vista (`^BVSP`) podem divergir por: custo de
carregamento/funding, antecipação de dividendos, e principalmente
**diferença de horário de negociação** (o WIN futuro negocia em
pré/pós-mercado que o índice à vista não cobre). Isso significa que um
sinal intraday no proxy pode não corresponder ao que aconteceria no
contrato real no mesmo instante — risco já citado no roadmap para o
caso diário, mas **amplificado** em granularidade intraday. Decisão:
manter o aviso de proxy, mas tornar **mais visível e persistente** na
interface (não só 1 aviso no topo, mas repetido em cada seção
relevante do novo modo Paper Trading).

### 2.4 — Latência/confiabilidade em tempo real NÃO pôde ser testada agora

O teste empírico (seção 2.1) foi feito num **domingo, mercado fechado**
— os dados retornados são do último pregão (sexta, 2026-11-27, até
~16:59). **Não há como confirmar hoje** se, durante o pregão real, o
yfinance entrega dados com delay de segundos, minutos, ou se trava.
Isso é uma incerteza real, não resolvida por este trabalho — só poderá
ser validada quando o motor rodar de fato durante um pregão (ver seção
"O que ainda falta validar" no documento de entrega).

### 2.5 — `MarketAgent` (genérico, usado por sp500/nasdaq/etc. e pelo WIN) é agnóstico de timeframe, mas isso MUDA o significado

`agents/market_agent.py` usa constantes fixas em **número de barras**
(SMA20/SMA50, ROC10, vol_janela=20/504) — rodar com barras de 5 minutos
em vez de barras diárias funciona sem erro, mas o significado muda:
"SMA50" em 5m é ~4,2 horas, não 50 dias. Isso é uma **recalibração
intencional e documentada** para o contexto intraday (o agente WIN
intraday lê tendência/vol de CURTÍSSIMO prazo), não um bug — mas os
**5 agentes de mercados globais continuam rodando em dados DIÁRIOS**
(sp500/nasdaq/bitcoin/ouro/petróleo não têm necessidade nem benefício
de granularidade intraday para o papel que exercem — contexto
macro/cross-market de prazo mais longo). Só o agente WIN passa a operar
sobre candles intraday.

## 3. O que NÃO existe e precisa ser construído

- **Fonte de dado intraday formal** (`IntradayDataSource`) — hoje só
  existe `interval="1d"` hardcoded.
- **Calendário de pregão** — nenhuma verificação de "mercado está
  aberto agora" existe no projeto. Vou implementar um calendário
  simples (seg-sex, 10h-17h horário de Brasília) **sem feriados da
  B3** (limitação documentada — vai reportar "mercado aberto" em
  feriados, até alguém adicionar um calendário de feriados real).
- **Estado de sessão contínua** — `sim_state.json` (modo sombra diário)
  é um único estado global, sobrescrito a cada chamada, sem conceito de
  "sessão de paper trading", sem controle start/pause/stop, sem lock de
  concorrência. Vou criar um arquivo de estado **separado**
  (`paper_trading_state.json`) — o modo sombra diário continua
  funcionando exatamente como está, sem nenhuma mudança.
- **Motor de tick intraday** — nada no projeto hoje decide "chegou uma
  barra nova, vale a pena rodar o pipeline" nem gerencia frequência
  diferenciada por grupo de agente.
- **Terminal de Paper Trading no Streamlit** — o dashboard atual só
  mostra o estado do modo sombra diário + backtest histórico.
