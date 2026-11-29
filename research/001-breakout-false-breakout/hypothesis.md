# Linha de pesquisa 001 — Breakout / False Breakout (WIN, barras diarias)

## Pergunta de pesquisa

Quando o preco de fechamento rompe a maxima (ou minima) das ultimas N
barras diarias, esse rompimento tende a continuar na mesma direcao
("breakout confirmado") ou a reverter em pouco tempo ("false breakout")?
E se sim, quais variaveis simples (volume, regime de contexto global,
reteste) ajudam a separar um caso do outro?

Esta e uma hipotese de PONTO DE PARTIDA para a V1 do agente WIN, nao uma
conclusao de pesquisa definitiva. O objetivo da V1 e ter um pipeline
ponta-a-ponta funcionando (dado -> agentes -> decisao -> backtest -> Monte
Carlo -> simulacao) sobre um setup simples e objetivo, para depois iterar.

## Hipoteses

- **H1 (volume confirma continuacao):** rompimentos acompanhados de
  volume relativo alto (>= 1.2x a media de 20 dias) tendem a continuar na
  direcao do rompimento com mais frequencia do que rompimentos com volume
  normal/baixo.
- **H2 (regime de contexto importa):** o comportamento do rompimento varia
  por regime de contexto global (risk-on vs risk-off vs neutro) -- ex:
  rompimentos de alta no WIN tendem a performar melhor quando o contexto
  global tambem esta em risk-on (mercados globais em alta/vol controlada).
- **H3 (reteste rapido reduz confiabilidade):** um rompimento que nao sofre
  reteste do nivel rompido dentro de M barras subsequentes e mais
  confiavel (menos "falso") do que um rompimento que e rapidamente
  retestado.

## Variaveis

- `N` (lookback do rompimento): numero de barras diarias anteriores usadas
  para definir a maxima/minima de referencia. Padrao nesta V1: 20.
  Parametrizavel em `agents/win_agent.py` (`WinAgent(n_lookback=...)`).
- Filtro de volume: multiplicador sobre a media movel de volume de 20
  dias. Padrao nesta V1: 1.2x (`FILTRO_VOLUME_MULTIPLICADOR` em
  `agents/win_agent.py`).
- `M` (janela de reteste): nao implementado na logica de sinal da V1 (fica
  como variavel de pesquisa futura para H3 -- hoje so e usada como
  hipotese documentada, nao como filtro ativo no codigo).
- Regime de contexto: `ContextRead.risk_appetite` produzido pelo agente de
  Contexto (`agents/context_agent.py`), usado em `engine/metrics.py` para
  quebrar o desempenho dos trades por regime (`desempenho_por_regime`).

## Criterio objetivo usado no codigo

**Breakout detectado** (`agents/win_agent.py::WinAgent._detecta_breakout`):
close do dia atual > maxima das `N` barras anteriores (breakout de alta)
ou close do dia atual < minima das `N` barras anteriores (breakout de
baixa).

**Breakout confirmado** (passa a gerar `WinSignal` com setup != "nenhum"):
breakout detectado E volume do dia atual >= `FILTRO_VOLUME_MULTIPLICADOR`
x media movel de 20 dias de volume.

**Sem confirmacao de volume**: tratado como "nenhum" setup nesta V1 (nao
gera sinal fraco, nao gera sinal com confianca reduzida por volume -- a
reducao de confianca nesta V1 so existe para divergencia de contexto, nao
para ausencia de volume). Esta e uma simplificacao deliberada: o objetivo
e manter o criterio de "confirmado vs falso" binario e facil de auditar
nos logs de decisao do Comite.

"False breakout" nao e rotulado explicitamente como um estado separado no
codigo da V1 -- ele aparece implicitamente no backtest como trades com
`resultado_capital` negativo apos um breakout_alta/breakout_baixa
confirmado por volume. Separar "false breakout" como classificacao
explicita (ex: via H3/reteste) e trabalho de pesquisa futuro, fora do
escopo desta V1.

## Limitacoes conhecidas desta linha de pesquisa

- Granularidade diaria (nao intraday) -- ver `docs/research_log.md`.
- WIN operado nesta V1 e o proxy ^BVSP, nao o contrato futuro real -- ver
  aviso em `agents/win_agent.py` e `engine/data_loader.py`.
- Saida do trade fixada em 1 barra de holding (sem stop/alvo dinamico).
- Nao ha ainda classificacao explicita de "false breakout" via reteste
  (H3) -- apenas via resultado financeiro do trade.
