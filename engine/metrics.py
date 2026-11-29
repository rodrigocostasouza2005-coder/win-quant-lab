"""
Metricas de avaliacao do backtest a partir do DataFrame de trades produzido
por engine/backtest.py: win rate, profit factor, expectancy, max drawdown,
Sharpe ratio anualizado, distribuicao de ganhos/perdas, maior sequencia de
perdas consecutivas, e quebra de desempenho por regime de contexto
(risk-on vs risk-off vs neutro).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

DIAS_UTEIS_ANO = 252


def win_rate(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    return float((trades["resultado_capital"] > 0).mean())


def profit_factor(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    ganhos = trades.loc[trades["resultado_capital"] > 0, "resultado_capital"].sum()
    perdas = -trades.loc[trades["resultado_capital"] < 0, "resultado_capital"].sum()
    if perdas == 0:
        return float("inf") if ganhos > 0 else 0.0
    return float(ganhos / perdas)


def expectancy(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    return float(trades["resultado_capital"].mean())


def max_drawdown(equity_curve: pd.Series) -> float:
    """Retorna o drawdown maximo como fracao (negativo) do pico."""
    if equity_curve.empty:
        return 0.0
    pico = equity_curve.cummax()
    drawdown = (equity_curve - pico) / pico
    return float(drawdown.min())


def sharpe_ratio(trades: pd.DataFrame, capital_inicial: float) -> float:
    """Sharpe anualizado aproximado a partir dos retornos por trade
    (fracao do capital inicial), assumindo ~1 trade por barra diaria como
    unidade de tempo e anualizando por DIAS_UTEIS_ANO. Simplificacao
    documentada: nao modela o espacamento real entre trades."""
    if trades.empty or len(trades) < 2:
        return 0.0
    retornos = trades["resultado_capital"] / capital_inicial
    media = retornos.mean()
    desvio = retornos.std()
    if desvio == 0 or np.isnan(desvio):
        return 0.0
    return float((media / desvio) * np.sqrt(DIAS_UTEIS_ANO))


def maior_sequencia_perdas(trades: pd.DataFrame) -> int:
    if trades.empty:
        return 0
    maior = atual = 0
    for resultado in trades["resultado_capital"]:
        if resultado < 0:
            atual += 1
            maior = max(maior, atual)
        else:
            atual = 0
    return maior


def distribuicao_ganhos_perdas(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {}
    resultados = trades["resultado_capital"]
    ganhos = resultados[resultados > 0]
    perdas = resultados[resultados < 0]
    return {
        "n_ganhos": int(len(ganhos)),
        "n_perdas": int(len(perdas)),
        "ganho_medio": float(ganhos.mean()) if len(ganhos) else 0.0,
        "perda_media": float(perdas.mean()) if len(perdas) else 0.0,
        "ganho_maximo": float(ganhos.max()) if len(ganhos) else 0.0,
        "perda_maxima": float(perdas.min()) if len(perdas) else 0.0,
        "desvio_padrao": float(resultados.std()) if len(resultados) > 1 else 0.0,
    }


def desempenho_por_regime(trades: pd.DataFrame) -> dict:
    """Quebra win rate / expectancy / n_trades por regime de contexto
    (risk-on vs risk-off vs neutro), usando a coluna contexto_risk_appetite
    gravada no momento de cada trade."""
    if trades.empty or "contexto_risk_appetite" not in trades.columns:
        return {}
    resultado = {}
    for regime, grupo in trades.groupby("contexto_risk_appetite"):
        resultado[regime] = {
            "n_trades": int(len(grupo)),
            "win_rate": float((grupo["resultado_capital"] > 0).mean()),
            "expectancy": float(grupo["resultado_capital"].mean()),
            "profit_factor": profit_factor(grupo),
        }
    return resultado


def resumo_metricas(trades: pd.DataFrame, capital_inicial: float, equity_curve: pd.Series | None = None) -> str:
    if trades.empty:
        return "Nenhum trade executado no periodo -- sem metricas a reportar."

    if equity_curve is None:
        equity_curve = capital_inicial + trades["resultado_capital"].cumsum()

    linhas = [
        "=== Resumo de metricas do backtest ===",
        f"N trades: {len(trades)}",
        f"Win rate: {win_rate(trades):.2%}",
        f"Profit factor: {profit_factor(trades):.2f}",
        f"Expectancy por trade: R$ {expectancy(trades):.2f}",
        f"Max drawdown (equity): {max_drawdown(equity_curve):.2%}",
        f"Sharpe ratio (anualizado, aprox.): {sharpe_ratio(trades, capital_inicial):.2f}",
        f"Maior sequencia de perdas consecutivas: {maior_sequencia_perdas(trades)}",
    ]

    dist = distribuicao_ganhos_perdas(trades)
    if dist:
        linhas.append(
            f"Distribuicao: {dist['n_ganhos']} ganhos (media R$ {dist['ganho_medio']:.2f}) / "
            f"{dist['n_perdas']} perdas (media R$ {dist['perda_media']:.2f}); "
            f"desvio padrao R$ {dist['desvio_padrao']:.2f}"
        )

    regimes = desempenho_por_regime(trades)
    if regimes:
        linhas.append("Desempenho por regime de contexto:")
        for regime, m in regimes.items():
            linhas.append(
                f"  - {regime}: n={m['n_trades']}, win_rate={m['win_rate']:.2%}, "
                f"expectancy=R$ {m['expectancy']:.2f}, profit_factor={m['profit_factor']:.2f}"
            )

    return "\n".join(linhas)
