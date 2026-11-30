"""
Position Manager: gerencia UMA posicao fictícia aberta ao longo de
multiplos dias, com 2 regras de saida (nesta ordem de prioridade por dia):

1. Stop por ATR(14): calculado uma UNICA vez, no momento da ENTRADA, sobre
   o historico do ativo disponivel ATE a barra de entrada (inclusive).
   Nivel de stop = preco_entrada -/+ (MULTIPLICADOR_ATR_STOP x ATR), na
   direcao contraria a operacao (compra: stop abaixo; venda: stop acima).
2. Saida por tempo maximo: se o stop nao disparar em MAX_BARRAS_HOLDING
   barras apos a entrada, sai no Close dessa ultima barra.

Fase 2 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 5,
"Fase 2"): substitui o holding fixo de 1 barra de `engine/backtest.py` e o
holding nao-deterministico de `engine/simulate.py`. Ao contrario das Fases
0+1 (refatoracao pura), ESTA fase muda resultado numerico de verdade --
holding deixa de ser sempre 1 barra.

## Decisoes de design (documentadas tambem em docs/fase2_position_manager_2026-11-29.md)

### ATR fixo na entrada, nao trailing
O ATR(14) e calculado UMA VEZ, no fechamento do dia de entrada, e o nivel
de stop resultante fica FIXO pelo resto da vida da posicao. Dois motivos:
(a) evita look-ahead -- um ATR recalculado dia a dia usaria barras futuras
em relacao ao momento em que o stop "deveria" ja estar definido para
proteger a posicao; (b) um trailing stop (nivel que se move a favor do
preco) e uma decisao de gerenciamento adicional, fora do escopo desta
fase -- aqui o objetivo e so resolver "holding fixo de 1 barra" e "holding
nao-deterministico", nao introduzir uma regra de trailing nova.

### Stop via High/Low (intrabar), nao via Close
Os dados disponiveis sao OHLC diario (nao ha intrabar real), mas High/Low
do dia sao informacao real sobre o range do pregao. Usar APENAS o Close
para decidir o stop ignoraria qualquer toque no nivel de stop que tenha
acontecido durante o dia e revertido antes do fechamento -- superestimaria
o resultado (deixaria "passar" dias que na pratica teriam acionado o stop
de uma corretora real, que executa intrabar). Por isso: compra, stop
dispara se Low do dia <= nivel_stop; venda, dispara se High do dia >=
nivel_stop. O preco de saida simulado e o PROPRIO nivel de stop (nao o
Close), simulando a execucao no nivel do stop (igual a uma ordem stop real
na B3 -- sem modelar slippage adicional de gap, que fica fora do escopo).

### Off-by-one da barra de entrada
A entrada acontece no FECHAMENTO do dia do sinal -- a esse ponto, o range
intrabar daquele mesmo dia (seu proprio High/Low) ja passou e nao pode
mais acionar um stop que so existe a partir do fechamento. Por isso, o
stop so pode disparar a PARTIR do dia SEGUINTE a entrada. `PosicaoAberta`
nasce com `barras_desde_entrada=0` (nenhuma barra avaliada ainda -- o dia
da entrada NAO e avaliado por `avaliar_saida`). O contrato desta API e que
o CHAMADOR nunca invoca `avaliar_saida` com a barra do proprio dia de
entrada -- a primeira chamada deve ser com a barra do dia seguinte, que
incrementa `barras_desde_entrada` para 1. `MAX_BARRAS_HOLDING=5` conta
esses dias SUBSEQUENTES a entrada (nao inclui o dia da entrada em si) --
ou seja, a posicao pode ficar aberta por ate 5 dias de pregao apos a
entrada antes de ser forcada a sair por tempo maximo.

### Prioridade entre as 2 regras
Se, na mesma barra, o stop dispara E `barras_desde_entrada` alcanca
`MAX_BARRAS_HOLDING`, o STOP tem prioridade (e avaliado primeiro) --
reflete a ordem real de uma corretora, que executaria o stop intrabar
antes de qualquer decisao de "fechar no fim do dia por tempo".
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

PERIODO_ATR = 14
MULTIPLICADOR_ATR_STOP = 2.0
MAX_BARRAS_HOLDING = 5


def _to_iso_date(data) -> str:
    """Normaliza uma data (pd.Timestamp, datetime.date/datetime ou string
    ISO) para 'AAAA-MM-DD'. Mesma ideia de `agents.risk_agent._chave_dia`,
    reimplementada aqui para manter `engine/position_manager.py`
    independente de `agents/` (nao importa nada de `agents/`)."""
    if isinstance(data, str):
        return data[:10]
    metodo_date = getattr(data, "date", None)
    if callable(metodo_date):
        try:
            return metodo_date().isoformat()
        except TypeError:
            pass
    metodo_isoformat = getattr(data, "isoformat", None)
    if callable(metodo_isoformat):
        return metodo_isoformat()[:10]
    return str(data)[:10]


def calcular_atr(df_historico: pd.DataFrame, periodo: int = PERIODO_ATR) -> float:
    """ATR (Average True Range) simples -- media movel SIMPLES (SMA) do
    True Range sobre `periodo` barras, nao a media suavizada de Wilder.

    True Range de cada barra: max(High-Low, |High - Close_anterior|,
    |Low - Close_anterior|). A primeira barra do `df_historico` nao tem
    Close_anterior -- seu TR fica apenas High-Low (convencao padrao da
    literatura), o que so afeta o resultado se essa barra cair dentro da
    janela das ultimas `periodo` barras (irrelevante quando ha mais
    historico disponivel do que `periodo`, que e sempre o caso real deste
    projeto: a entrada so acontece apos `JANELA_MINIMA_BARRAS=260` barras
    de aquecimento).

    Calculado sobre TODO o `df_historico` recebido, ate a ULTIMA barra
    (inclusive) -- quem decide onde o historico termina e o CHAMADOR (ex:
    `abrir_posicao`, que deve passar o historico ate o dia de entrada
    inclusive, nunca alem).

    Levanta ValueError se nao houver `periodo` barras disponiveis.
    """
    if len(df_historico) < periodo:
        raise ValueError(
            f"historico insuficiente para calcular ATR({periodo}): "
            f"{len(df_historico)} barra(s) disponivel(is), minimo {periodo}"
        )

    high = df_historico["High"]
    low = df_historico["Low"]
    close_anterior = df_historico["Close"].shift(1)

    true_range = pd.concat(
        [high - low, (high - close_anterior).abs(), (low - close_anterior).abs()],
        axis=1,
    ).max(axis=1)

    atr = true_range.rolling(periodo).mean()
    valor = atr.iloc[-1]
    if pd.isna(valor):
        raise ValueError(f"ATR({periodo}) resultou em NaN -- historico insuficiente ou com lacunas")
    return float(valor)


@dataclass
class PosicaoAberta:
    """Estado de UMA posicao fictícia aberta, gerenciada por este modulo.

    Serializavel 1:1 via `dataclasses.asdict`/`PosicaoAberta(**dict)` --
    usado por `engine/simulate.py` para persistir entre chamadas em
    `data/processed/sim_state.json`.
    """

    data_entrada: str  # ISO date (AAAA-MM-DD)
    preco_entrada: float
    direcao: int  # +1 compra, -1 venda
    nivel_stop: float
    barras_desde_entrada: int = 0  # dias de pregao decorridos APOS a entrada


def abrir_posicao(
    data_entrada,
    preco_entrada: float,
    direcao: int,
    df_atv_historico_ate_entrada: pd.DataFrame,
    periodo_atr: int = PERIODO_ATR,
    multiplicador_atr: float = MULTIPLICADOR_ATR_STOP,
) -> PosicaoAberta:
    """Abre uma posicao: calcula ATR(`periodo_atr`) sobre o historico
    recebido (deve ir ate a barra de ENTRADA, inclusive -- nunca alem,
    para nao introduzir look-ahead) e deriva o `nivel_stop` fixo.

    direcao: +1 para compra/long, -1 para venda/short.
    """
    if direcao not in (1, -1):
        raise ValueError(f"direcao deve ser +1 (compra) ou -1 (venda), recebido: {direcao!r}")

    atr = calcular_atr(df_atv_historico_ate_entrada, periodo=periodo_atr)
    distancia_stop = multiplicador_atr * atr
    nivel_stop = preco_entrada - distancia_stop if direcao == 1 else preco_entrada + distancia_stop

    return PosicaoAberta(
        data_entrada=_to_iso_date(data_entrada),
        preco_entrada=float(preco_entrada),
        direcao=direcao,
        nivel_stop=float(nivel_stop),
        barras_desde_entrada=0,
    )


def avaliar_saida(posicao: PosicaoAberta, barra_atual, max_barras_holding: int = MAX_BARRAS_HOLDING) -> dict | None:
    """Avalia UMA barra subsequente a entrada (NUNCA a barra do proprio dia
    de entrada -- ver docstring do modulo, secao "off-by-one") contra as 2
    regras de saida, nesta ordem de prioridade: stop, depois tempo maximo.

    `barra_atual`: qualquer mapeamento com chaves/labels "High", "Low",
    "Close" (dict ou `pd.Series` -- uma linha de DataFrame OHLC funciona
    diretamente).

    `max_barras_holding`: parametro adicionado para o Paper Trading
    Intraday (missao 2026-11-30) -- holding maximo em "barras" e um
    conceito que muda de significado com o timeframe (5 barras diarias
    = 5 dias; 5 barras de 5 minutos = 25 minutos). O default preserva
    EXATAMENTE o comportamento anterior (`MAX_BARRAS_HOLDING=5`, usado
    por `engine/backtest.py` e `engine/simulate.py`, modo diario) -- so
    quem passa um valor diferente (ex: o motor intraday) muda o holding.

    Efeito colateral: SEMPRE incrementa `posicao.barras_desde_entrada` em
    1 (mesmo quando a posicao fecha nesta chamada) -- representa "mais uma
    barra de pregao avaliada desde a entrada".

    Retorna `None` se a posicao continua aberta, ou
    `{"preco_saida": float, "motivo": "stop" | "tempo_maximo"}` se deve
    fechar nesta barra.
    """
    posicao.barras_desde_entrada += 1

    high = float(barra_atual["High"])
    low = float(barra_atual["Low"])
    close = float(barra_atual["Close"])

    if posicao.direcao == 1:
        stop_disparado = low <= posicao.nivel_stop
    else:
        stop_disparado = high >= posicao.nivel_stop

    if stop_disparado:
        return {"preco_saida": posicao.nivel_stop, "motivo": "stop"}

    if posicao.barras_desde_entrada >= max_barras_holding:
        return {"preco_saida": close, "motivo": "tempo_maximo"}

    return None
