"""
Motor de backtesting INTRADAY (5 minutos) -- missao 2026-12-03,
"CONSTRUIR O MOTOR DE BACKTESTING INTRADAY (5 MINUTOS)".

## Por que isto existe (achado confirmado na missao anterior)

`engine/backtest.py::run_backtest` NUNCA usa dado intraday -- e
hard-coded a `load_all()` (sempre diario, `interval="1d"`). Toda a
evidencia formal (`VALIDATION`) de `breakout_false_breakout` foi gerada
em barras DIARIAS, nunca nas barras de 5min que o Paper Trading
intraday real usa. Este modulo fecha esse gap.

## Reuso deliberado (nao reimplementacao) -- mesma logica de negocio do
Paper Trading e do backtest diario

- `agents.market_agent.MarketAgent.read` / `agents.context_agent.ContextAgent.consolidate`:
  contexto macro (sp500/nasdaq/bitcoin/ouro/petroleo) -- SEMPRE DIARIO
  (os proprios mercados de contexto nao tem granularidade intraday
  neste projeto, igual ao motor live: `engine/paper_trading_engine.py`
  tambem le contexto diario via `load_all()`). Calculado 1x por DIA
  calendario presente na serie intraday, nunca recalculado por barra de
  5min -- o contexto macro genuinamente so muda 1x/dia, recalcular por
  barra seria trabalho redundante, nao mais correto.
- `agents.win_agent.WinAgent.read` + `agents.strategy.*` (EstrategiaSinal):
  deteccao de sinal -- MESMA classe, MESMOS parametros, usada pelo motor
  live (`engine/paper_trading_engine.py`) e pelo backtest diario
  (`engine/backtest.py`). Nao existe uma 2a implementacao de estrategia
  aqui.
- `agents.risk_agent.RiskAgent.decide` / `agents.committee_agent.CommitteeAgent.decide`:
  identicos aos outros 2 motores.
- `engine.position_manager.abrir_posicao` / `avaliar_saida`: calculo de
  stop (ATR fixo na entrada) e holding maximo -- identico. Ver secao
  "Divergencia deliberada" abaixo para a UNICA correcao adicionada por
  cima deste reuso.
- `engine.execution.simular_fechamento`: P&L/custos -- identico, mesma
  funcao pura usada pelos outros 2 motores.

## Divergencia deliberada e documentada: gap-aware stop fill

`engine.position_manager.avaliar_saida` SEMPRE retorna o preco TEORICO
do stop quando ele dispara (`posicao.nivel_stop`), mesmo que a barra
tenha ABERTO (gap) alem desse nivel -- isso e uma simplificacao
PRE-EXISTENTE, compartilhada pelo motor live e pelo backtest diario, e
NAO foi alterada aqui (alterar `position_manager.py` mudaria o
comportamento do motor live em producao, fora do escopo desta missao:
"nao reescreva modulos que ja funcionam").

Este modulo adiciona uma camada de correcao SOMENTE PARA O BACKTEST: se
`avaliar_saida` disparou "stop" E o `Open` da mesma barra JA estava
alem do nivel de stop (gap contra a posicao, antes mesmo da barra
comecar), o preco de saida reportado AQUI e o `Open` da barra (pior que
o stop teorico, convencao conservadora), nao o nivel teorico. O trade
fica marcado com `gap_no_stop=True` para transparencia. **Isto e uma
divergencia CONHECIDA entre este backtest e o Paper Trading live** --
documentada explicitamente aqui e reportada na funcao de comparacao
(`comparar_com_paper_trading`, Fase 5).

## Fechamento de pregao (end-of-day flatten)

O motor live fecha qualquer posicao aberta no primeiro tick DEPOIS do
fechamento do pregao (`engine/paper_trading_engine.py`, motivo
`"fechamento_pregao"`, preco = Close da ultima barra do dia). Este
motor replica a MESMA regra: ao final do processamento de cada dia de
pregao, se a posicao ainda estiver aberta, ela e fechada no Close da
ultima barra daquele dia, mesmo motivo. Isto evita *overnight carry* e
evita que a janela de lookback de uma nova entrada no dia seguinte
"veja" uma posicao que deveria ter sido gerida dentro do dia anterior.

## Ambiguidade stop+alvo na mesma barra

As 2 estrategias prioritarias desta missao (breakout, momentum) **nao
tem alvo de lucro formal** (so stop + tempo maximo de holding -- ver
`engine/position_manager.py`) -- confirmado, nao e lacuna deste modulo.
Ainda assim, este motor aceita um `preco_alvo` opcional por posicao
(parametro `usar_alvo`, default `None` = desligado, para generalidade
futura). Se um alvo estiver configurado e tanto o alvo quanto o stop
forem atingiveis dentro da MESMA barra (High/Low cruzam ambos os
niveis), a convencao adotada e CONSERVADORA: assume-se que o STOP foi
tocado primeiro (peior cenario para o trader) -- o trade fica marcado
com `ambiguo_mesma_barra=True`. Os dados de candle (OHLC agregado) nao
permitem determinar a ordem real dentro da barra; nenhuma sequencia de
precos e inventada.

## Dados PROXY nunca validam o WIN -- regra inegociavel

`ResultadoBacktestIntraday.provenancia` SEMPRE carrega o
`QuoteProvenance` real da fonte usada (via
`engine.data_provenance.classificar_fonte_win_atual()`, injetavel para
teste). `engine.readiness.py` (Fase 7) usa este campo para NUNCA
classificar uma familia como `VALIDADA_EM_SIMULACAO` quando a
proveniencia for `PROXY` -- ver esse modulo para a logica completa.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from agents.base import MarketRead
from agents.committee_agent import CommitteeAgent
from agents.context_agent import ContextAgent
from agents.market_agent import MarketAgent
from agents.risk_agent import RiskAgent, EstadoRisco
from agents.strategy import EstrategiaSinal
from agents.win_agent import WinAgent
from engine.data_loader import TICKERS, load_all
from engine.data_provenance import DataStatus, QuoteProvenance, classificar_fonte_win_atual
from engine.execution import simular_fechamento
from engine.position_manager import PosicaoAberta, abrir_posicao, avaliar_saida

MERCADOS_GLOBAIS = ["sp500", "nasdaq", "bitcoin", "ouro", "petroleo"]
WIN_NOME = "win"

CUSTO_FIXO_PONTOS_PADRAO = 5.0
SLIPPAGE_PONTOS_PADRAO = 2.0
CAPITAL_INICIAL_PADRAO = 10_000.0
JANELA_MINIMA_MACRO_DIAS = 260
"""Aquecimento MINIMO da serie MACRO diaria (sp500/nasdaq/etc) antes de
qualquer leitura de contexto ser considerada confiavel -- MESMO valor
de `engine.backtest.JANELA_MINIMA_BARRAS`, porque a necessidade (SMA50/
vol historica dos mercados de contexto) e a MESMA, independente do
timeframe do WIN (o contexto macro e sempre diario, ver docstring do
modulo)."""

PERIODO_ATR_PADRAO = 14
MULTIPLICADOR_ATR_STOP_PADRAO = 2.0
MAX_BARRAS_HOLDING_PADRAO = 12
RISCO_POR_OPERACAO_PADRAO = 0.01


@dataclass
class ResultadoBacktestIntraday:
    trades: pd.DataFrame
    equity_curve: pd.Series
    capital_inicial: float
    capital_final: float
    provenancia: QuoteProvenance
    parametros: dict
    avisos: list[str] = field(default_factory=list)
    """Achados que nao bloqueiam o backtest mas precisam ser lidos antes
    de confiar no resultado -- ex: lookback de uma estrategia maior do
    que o historico disponivel permite testar com qualidade."""


def _calcular_contexto_por_dia(
    dados_macro: dict[str, pd.DataFrame], dias: list,
) -> dict:
    """Pre-computa 1 `ContextRead` por dia calendario presente em
    `dias`, usando SO dado macro disponivel ATE aquele dia (inclusive) --
    nunca o futuro. Retorna `dict[data -> ContextRead | None]` (`None`
    quando algum mercado nao tem aquecimento suficiente ainda nesse
    dia -- backtest pula esses dias, nao inventa contexto).

    `dias` normalmente vem de um indice INTRADAY tz-aware (ex:
    America/Sao_Paulo, via yfinance intraday), mas o dado macro DIARIO
    real (`engine.data_loader.load_all`) e tz-NAIVE (confirmado
    empiricamente) -- comparar os 2 diretamente levanta
    `TypeError: Cannot compare tz-naive and tz-aware`. Por isso a chave
    de busca e sempre normalizada para tz-naive aqui, ANTES de indexar
    `dados_macro` -- nao muda o DIA calendario (so remove o fuso), e
    aplicado identicamente a toda a janela, nunca so a parte dela
    (nenhum vies introduzido)."""
    agentes = {nome: MarketAgent(TICKERS[nome], nome) for nome in MERCADOS_GLOBAIS}
    context_agent = ContextAgent()
    resultado: dict = {}

    for dia in dias:
        dia_busca = dia.tz_localize(None) if dia.tzinfo is not None else dia
        leituras: dict[str, MarketRead] = {}
        for nome, agente in agentes.items():
            janela = dados_macro[nome].loc[:dia_busca]
            if len(janela) < JANELA_MINIMA_MACRO_DIAS:
                continue
            leituras[nome] = agente.read(janela)
        if len(leituras) < len(MERCADOS_GLOBAIS):
            resultado[dia] = None
            continue
        resultado[dia] = context_agent.consolidate(leituras)

    return resultado


def run_backtest_intraday(
    df_win: pd.DataFrame,
    estrategia_win: EstrategiaSinal,
    *,
    dados_macro: dict[str, pd.DataFrame] | None = None,
    capital_inicial: float = CAPITAL_INICIAL_PADRAO,
    n_lookback_win: int = 20,
    periodo_atr: int = PERIODO_ATR_PADRAO,
    multiplicador_atr: float = MULTIPLICADOR_ATR_STOP_PADRAO,
    max_barras_holding: int = MAX_BARRAS_HOLDING_PADRAO,
    custo_pontos: float = CUSTO_FIXO_PONTOS_PADRAO,
    slippage_pontos: float = SLIPPAGE_PONTOS_PADRAO,
    risco_por_operacao: float = RISCO_POR_OPERACAO_PADRAO,
    razao_risco_retorno: float | None = None,
    provenancia: QuoteProvenance | None = None,
) -> ResultadoBacktestIntraday:
    """Roda `estrategia_win` sobre `df_win` (OHLCV intraday, 5min,
    DatetimeIndex ordenado e sem duplicata -- responsabilidade do
    chamador validar via `engine.price_sanity`/`engine.intraday_data_source`
    antes de chamar esta funcao, mesma convencao de `engine.backtest.run_backtest`
    que tambem nao re-valida `dados` recebido).

    Processa bar-a-bar, cronologicamente, SEM NENHUM acesso a informacao
    futura: o sinal de uma barra usa so `df_win.loc[:timestamp]` (ate
    aquela barra, inclusive), e o contexto macro do dia usa so dado
    macro ate aquele dia (inclusive) -- ver `_calcular_contexto_por_dia`.

    `dados_macro`: injetavel para teste (serie sintetica curta); default
    `None` carrega via `engine.data_loader.load_all()` (daily real, com
    cache).

    `provenancia`: injetavel para teste; default `None` usa
    `engine.data_provenance.classificar_fonte_win_atual()` (hoje sempre
    PROXY).

    `razao_risco_retorno`: OPCIONAL (default `None` = sem alvo, igual as
    2 estrategias prioritarias desta missao, que nao tem alvo formal --
    ver docstring do modulo). Quando fornecido (ex: `2.0`), define um
    alvo de lucro a N× a distancia do stop (R-multiple classico) --
    `preco_alvo = preco_entrada + direcao * razao_risco_retorno * |preco_entrada - nivel_stop|`.
    Se o alvo E o stop forem atingiveis na MESMA barra, a convencao
    conservadora (stop vence) se aplica -- ver docstring do modulo."""
    if dados_macro is None:
        dados_macro = {nome: df for nome, df in load_all().items() if nome in MERCADOS_GLOBAIS}
    if provenancia is None:
        provenancia = classificar_fonte_win_atual(timeframe="5m")

    avisos: list[str] = []

    if df_win.empty:
        raise ValueError("df_win vazio -- nao ha barra para processar")

    minimo_necessario_win = max(n_lookback_win, periodo_atr) + 2
    if len(df_win) <= minimo_necessario_win:
        raise ValueError(
            f"historico intraday insuficiente: {len(df_win)} barras, minimo {minimo_necessario_win} "
            f"(max(n_lookback_win={n_lookback_win}, periodo_atr={periodo_atr}) + 2)."
        )

    dias_presentes = sorted({ts.normalize() for ts in df_win.index})
    contexto_por_dia = _calcular_contexto_por_dia(dados_macro, dias_presentes)

    win_agent = WinAgent(TICKERS[WIN_NOME], WIN_NOME, n_lookback=n_lookback_win, estrategia=estrategia_win)
    risk_agent = RiskAgent(risco_por_operacao=risco_por_operacao)
    committee_agent = CommitteeAgent()
    estado_risco = EstadoRisco()

    capital = capital_inicial
    equity_pontos: list[tuple] = []
    trades: list[dict] = []

    posicao: PosicaoAberta | None = None
    trade_em_andamento: dict | None = None
    preco_alvo_atual: float | None = None

    for i in range(minimo_necessario_win, len(df_win)):
        timestamp_atual = df_win.index[i]
        dia_atual = timestamp_atual.normalize()
        barra_atual = df_win.iloc[i]

        ultima_barra_do_dia = (i == len(df_win) - 1) or (df_win.index[i + 1].normalize() != dia_atual)

        # --- gestao de posicao aberta (SEMPRE antes de considerar novo sinal) ---
        if posicao is not None:
            # avaliar_saida() e SEMPRE chamada exatamente 1x por barra
            # avaliada (mesmo quando ha alvo configurado) -- ela
            # incrementa `posicao.barras_desde_entrada` como efeito
            # colateral; chama-la condicionalmente ou mais de 1x por
            # barra corromperia essa contagem.
            resultado_saida = avaliar_saida(posicao, barra_atual, max_barras_holding=max_barras_holding)

            ambiguo_mesma_barra = False
            if preco_alvo_atual is not None:
                if posicao.direcao == 1:
                    alvo_atingido = float(barra_atual["High"]) >= preco_alvo_atual
                else:
                    alvo_atingido = float(barra_atual["Low"]) <= preco_alvo_atual
                stop_atingido_mesma_barra = resultado_saida is not None and resultado_saida["motivo"] == "stop"
                if alvo_atingido and stop_atingido_mesma_barra:
                    # stop E alvo atingiveis na MESMA barra -- OHLC
                    # agregado nao revela a ordem real; convencao
                    # conservadora: assume-se o STOP primeiro (pior
                    # cenario), nunca inventada uma sequencia de precos.
                    # `resultado_saida` fica como estava (motivo="stop"),
                    # so marca a ambiguidade para transparencia.
                    ambiguo_mesma_barra = True
                elif alvo_atingido and resultado_saida is None:
                    # alvo atingido e nem stop nem tempo_maximo dispararam
                    # nesta barra -- unico caso sem ambiguidade real.
                    resultado_saida = {"preco_saida": preco_alvo_atual, "motivo": "alvo"}
                elif alvo_atingido and resultado_saida is not None and resultado_saida["motivo"] == "tempo_maximo":
                    # coincidencia alvo + tempo_maximo (NAO e a ambiguidade
                    # estrategica pedida pela missao, que e so stop-vs-alvo) --
                    # o alvo e um gatilho mais especifico que o fallback
                    # generico de tempo maximo, entao prevalece. Documentado,
                    # nao e uma sequencia de precos inventada (so uma
                    # prioridade entre 2 motivos de saida validos).
                    resultado_saida = {"preco_saida": preco_alvo_atual, "motivo": "alvo"}

            fechar_por_pregao = resultado_saida is None and ultima_barra_do_dia
            if fechar_por_pregao:
                resultado_saida = {"preco_saida": float(barra_atual["Close"]), "motivo": "fechamento_pregao"}

            if resultado_saida is not None:
                preco_saida = resultado_saida["preco_saida"]
                gap_no_stop = False
                if resultado_saida["motivo"] == "stop":
                    abertura = float(barra_atual["Open"])
                    gap_contra_compra = posicao.direcao == 1 and abertura < posicao.nivel_stop
                    gap_contra_venda = posicao.direcao == -1 and abertura > posicao.nivel_stop
                    if gap_contra_compra or gap_contra_venda:
                        preco_saida = abertura
                        gap_no_stop = True

                fechamento = simular_fechamento(
                    preco_entrada=posicao.preco_entrada,
                    preco_saida=preco_saida,
                    direcao=posicao.direcao,
                    custo_pontos=custo_pontos,
                    slippage_pontos=slippage_pontos,
                    capital=capital,
                    tamanho_fracao=trade_em_andamento["tamanho_fracao_capital"],
                )
                resultado_capital = fechamento["resultado_capital"]
                capital = fechamento["capital_apos"]
                estado_risco.registrar_resultado(resultado_capital / capital_inicial, risk_agent.limite_perdas_consecutivas)

                trades.append(
                    {
                        **trade_em_andamento,
                        "data_saida": timestamp_atual.isoformat(),
                        "preco_saida": float(preco_saida),
                        "delta_pontos_liquido": float(fechamento["delta_pontos_liquido"]),
                        "resultado_capital": float(resultado_capital),
                        "capital_apos": float(capital),
                        "motivo_saida": resultado_saida["motivo"],
                        "gap_no_stop": gap_no_stop,
                        "ambiguo_mesma_barra": ambiguo_mesma_barra,
                    }
                )
                posicao = None
                trade_em_andamento = None
                preco_alvo_atual = None
                equity_pontos.append((timestamp_atual, capital))
                continue
            else:
                preco_atual = float(barra_atual["Close"])
                marcacao = simular_fechamento(
                    preco_entrada=posicao.preco_entrada,
                    preco_saida=preco_atual,
                    direcao=posicao.direcao,
                    custo_pontos=0.0,
                    slippage_pontos=0.0,
                    capital=capital,
                    tamanho_fracao=trade_em_andamento["tamanho_fracao_capital"],
                )
                equity_pontos.append((timestamp_atual, marcacao["capital_apos"]))
                continue

        # --- sem posicao aberta: avalia novo sinal (nunca 2 entradas sobrepostas) ---
        contexto = contexto_por_dia.get(dia_atual)
        if contexto is None:
            equity_pontos.append((timestamp_atual, capital))
            continue

        janela_win = df_win.iloc[: i + 1]
        sinal = win_agent.read(janela_win, contexto)
        risco = risk_agent.decide(sinal, estado_risco)
        decisao = committee_agent.decide(timestamp_atual.date(), contexto, sinal, risco)

        if decisao.acao in ("comprar", "vender"):
            preco_entrada = float(barra_atual["Close"])
            sinal_direcao = 1 if decisao.acao == "comprar" else -1
            posicao = abrir_posicao(
                data_entrada=timestamp_atual,
                preco_entrada=preco_entrada,
                direcao=sinal_direcao,
                df_atv_historico_ate_entrada=janela_win,
                periodo_atr=periodo_atr,
                multiplicador_atr=multiplicador_atr,
            )
            if razao_risco_retorno is not None:
                distancia_stop = abs(preco_entrada - posicao.nivel_stop)
                preco_alvo_atual = preco_entrada + sinal_direcao * razao_risco_retorno * distancia_stop
            else:
                preco_alvo_atual = None

            trade_em_andamento = {
                "data_entrada": timestamp_atual.isoformat(),
                "direcao": decisao.direcao,
                "preco_entrada": preco_entrada,
                "nivel_stop": posicao.nivel_stop,
                "preco_alvo": preco_alvo_atual,
                "tamanho_fracao_capital": float(risco.tamanho),
                "contexto_risk_appetite": contexto.risk_appetite,
                "confianca_comite": decisao.confianca,
            }

        equity_pontos.append((timestamp_atual, capital))

    # posicao ainda aberta ao final de TODO o periodo de dados (nao so
    # fim de 1 dia) -- registrada como trade incompleto, NUNCA fechada
    # artificialmente (nao inventa preco de saida para dado que nao existe).
    if posicao is not None:
        avisos.append(
            f"Posicao aberta em {trade_em_andamento['data_entrada']} permanece ABERTA ao final do "
            "periodo de dados disponivel -- nao incluida em `trades` (sem saida real para reportar), "
            "nao contabilizada como ganho/perda."
        )

    if len(dias_presentes) < 3:
        avisos.append(f"Apenas {len(dias_presentes)} dia(s) de pregao no periodo -- amostra extremamente curta.")

    df_trades = pd.DataFrame(trades)
    equity_curve = pd.Series(
        [c for _, c in equity_pontos], index=[t for t, _ in equity_pontos], name="equity"
    )

    return ResultadoBacktestIntraday(
        trades=df_trades,
        equity_curve=equity_curve,
        capital_inicial=capital_inicial,
        capital_final=capital,
        provenancia=provenancia,
        parametros={
            "n_lookback_win": n_lookback_win,
            "periodo_atr": periodo_atr,
            "multiplicador_atr": multiplicador_atr,
            "max_barras_holding": max_barras_holding,
            "custo_pontos": custo_pontos,
            "slippage_pontos": slippage_pontos,
            "risco_por_operacao": risco_por_operacao,
            "razao_risco_retorno": razao_risco_retorno,
        },
        avisos=avisos,
    )
