"""
Analytics do Paper Trading Intraday -- quebra de resultado por
estrategia, agente, horario e direcao (Fase 3 da missao autonoma
2026-11-30: "Resultado por estrategia. Resultado por agente. Resultado
por horario. Resultado de LONG versus SHORT.").

Reaproveita `engine/metrics.py` (win_rate/profit_factor/expectancy) --
MESMAS funcoes usadas no backtest diario, nao uma reimplementacao.

## Por que NAO ha Sharpe por subgrupo (decisao deliberada)

`engine.metrics.sharpe_ratio` exige uma SERIE DIARIA de equity, nao uma
amostra de trades (foi exatamente o bug corrigido na Fase 1b --
anualizar por numero de trades, tratando cada trade como 1 dia, inflou
o Sharpe em ~14,7x). Um subgrupo (ex: so trades LONG, ou so as 10h) nao
tem uma serie diaria de equity propria -- so uma lista de resultados de
trade. Calcular "Sharpe" sobre isso reintroduziria o MESMO erro ja
corrigido. Por isso, os resumos por grupo aqui expoem so win_rate,
profit_factor, expectancy e n_trades -- nunca Sharpe. Sharpe de verdade
(serie diaria completa) so faz sentido para a sessao agregada, e so
quando houver dados suficientes (ver `resumo_sessao`).

## Honestidade sobre amostra pequena (nao inventa metrica)

Qualquer grupo com `n_trades < N_MINIMO_GRUPO_CONFIAVEL` tem suas
metricas calculadas (nao omitidas), mas marcadas com
`amostra_insuficiente=True` -- quem consome isto (dashboard, relatorio)
deve exibir essa marcacao, nao esconder o numero pequeno por tras de
uma metrica aparentemente normal.
"""

from __future__ import annotations

import pandas as pd

from engine.metrics import expectancy, profit_factor, win_rate

N_MINIMO_GRUPO_CONFIAVEL = 10
"""Abaixo disso, win_rate/profit_factor/expectancy de um subgrupo sao
ruido com alta probabilidade -- nao e o mesmo limiar de
N_MINIMO_BACKTEST (30, `engine.strategy_state`) porque aqui e uma
QUEBRA de uma amostra ja pequena (trades de paper trading ao vivo), nao
o backtest completo -- mas a logica (amostra pequena = nao confiavel)
e a mesma, so o numero e proporcional ao contexto."""


def _trades_para_dataframe(trades: list[dict]) -> pd.DataFrame:
    if not trades:
        return pd.DataFrame(columns=["resultado_capital", "estrategia", "agente_origem", "direcao", "data_entrada"])
    return pd.DataFrame(trades)


def _metricas_do_grupo(grupo: pd.DataFrame) -> dict:
    n = len(grupo)
    return {
        "n_trades": n,
        "win_rate": win_rate(grupo),
        "profit_factor": profit_factor(grupo),
        "expectancy": expectancy(grupo),
        "resultado_total": float(grupo["resultado_capital"].sum()) if n else 0.0,
        "amostra_insuficiente": n < N_MINIMO_GRUPO_CONFIAVEL,
    }


def resumo_por_campo(trades: list[dict], campo: str) -> dict[str, dict]:
    """Quebra de resultado por um campo categorico do trade (ex:
    "estrategia", "agente_origem", "direcao"). Retorna {} se nao houver
    trades ou o campo nao existir em nenhum registro."""
    df = _trades_para_dataframe(trades)
    if df.empty or campo not in df.columns:
        return {}
    resultado: dict[str, dict] = {}
    for valor, grupo in df.groupby(campo):
        resultado[str(valor)] = _metricas_do_grupo(grupo)
    return resultado


def _hora_do_candle(data_entrada: str) -> str:
    """Extrai a hora (ex: "10h") do timestamp ISO de entrada -- usa o
    timestamp COMO GRAVADO (ja em horario de Brasilia, ver
    `engine.position_manager._to_iso_date`/`paper_trading_engine`), sem
    reconverter timezone."""
    try:
        parte_hora = data_entrada.split("T")[1][:2]
        return f"{parte_hora}h"
    except (IndexError, AttributeError):
        return "desconhecida"


def resumo_por_horario(trades: list[dict]) -> dict[str, dict]:
    """Quebra de resultado por hora de ENTRADA (bucket de 1h, ex: "10h",
    "11h") -- usa `data_entrada`, nao `data_saida` (a hora que importa
    para "este horario tende a ter setup melhor?" e quando o sinal foi
    detectado, nao quando a posicao foi encerrada)."""
    df = _trades_para_dataframe(trades)
    if df.empty or "data_entrada" not in df.columns:
        return {}
    df = df.copy()
    df["_hora"] = df["data_entrada"].apply(_hora_do_candle)
    resultado: dict[str, dict] = {}
    for hora, grupo in df.groupby("_hora"):
        resultado[hora] = _metricas_do_grupo(grupo)
    return resultado


def resumo_completo(trades: list[dict] | None = None) -> dict:
    """Agrega todas as quebras. `trades=None` le
    `engine.paper_trading_engine.ler_trades()` (import tardio -- evita
    dependencia de rede so para importar este modulo de analytics)."""
    if trades is None:
        from engine.paper_trading_engine import ler_trades  # noqa: PLC0415

        trades = ler_trades()

    if not trades:
        return {
            "n_trades_total": 0,
            "mensagem": "Nenhum trade registrado ainda -- sem dados para quebrar por categoria.",
        }

    df = _trades_para_dataframe(trades)
    return {
        "n_trades_total": len(df),
        "geral": _metricas_do_grupo(df),
        "por_estrategia": resumo_por_campo(trades, "estrategia"),
        "por_agente": resumo_por_campo(trades, "agente_origem"),
        "por_direcao": resumo_por_campo(trades, "direcao"),
        "por_horario": resumo_por_horario(trades),
    }
