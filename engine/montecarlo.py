"""
Simulacao de Monte Carlo via bootstrap: reamostra com reposicao a sequencia
de retornos por trade produzida pelo backtest, gera N cenarios (padrao
5.000) e retorna a distribuicao de drawdown maximo e de retorno final
acumulado em cada cenario (percentis 5/50/95).

Isso serve para estimar o quao sensivel o resultado do backtest e a ordem
especifica em que os trades ocorreram historicamente -- uma estrategia
robusta deve manter resultados aceitaveis mesmo com a ordem dos trades
embaralhada.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

N_SIMULACOES_PADRAO = 5000


@dataclass
class ResultadoMonteCarlo:
    n_simulacoes: int
    retornos_finais: np.ndarray  # retorno acumulado (fracao do capital) por cenario
    drawdowns_maximos: np.ndarray  # drawdown maximo (fracao, negativo) por cenario

    def percentis_retorno(self, percentis=(5, 50, 95)) -> dict[int, float]:
        return {p: float(np.percentile(self.retornos_finais, p)) for p in percentis}

    def percentis_drawdown(self, percentis=(5, 50, 95)) -> dict[int, float]:
        return {p: float(np.percentile(self.drawdowns_maximos, p)) for p in percentis}

    def resumo(self) -> str:
        ret_p = self.percentis_retorno()
        dd_p = self.percentis_drawdown()
        linhas = [
            f"=== Monte Carlo (bootstrap, {self.n_simulacoes} cenarios) ===",
            f"Retorno final acumulado -- p5: {ret_p[5]:+.2%}  p50: {ret_p[50]:+.2%}  p95: {ret_p[95]:+.2%}",
            f"Drawdown maximo        -- p5: {dd_p[5]:.2%}  p50: {dd_p[50]:.2%}  p95: {dd_p[95]:.2%}",
        ]
        return "\n".join(linhas)


def _max_drawdown_de_serie(equity: np.ndarray) -> float:
    pico = np.maximum.accumulate(equity)
    drawdown = (equity - pico) / pico
    return float(drawdown.min())


def run_montecarlo(
    trades: pd.DataFrame,
    capital_inicial: float,
    n_simulacoes: int = N_SIMULACOES_PADRAO,
    seed: int | None = 42,
) -> ResultadoMonteCarlo:
    if trades.empty:
        raise ValueError("DataFrame de trades vazio -- nao ha retornos para bootstrap")

    retornos_capital = trades["resultado_capital"].to_numpy()
    n_trades = len(retornos_capital)

    rng = np.random.default_rng(seed)

    retornos_finais = np.empty(n_simulacoes)
    drawdowns_maximos = np.empty(n_simulacoes)

    for i in range(n_simulacoes):
        amostra = rng.choice(retornos_capital, size=n_trades, replace=True)
        equity = capital_inicial + np.cumsum(amostra)
        equity_com_inicio = np.concatenate(([capital_inicial], equity))
        retornos_finais[i] = (equity[-1] - capital_inicial) / capital_inicial
        drawdowns_maximos[i] = _max_drawdown_de_serie(equity_com_inicio)

    return ResultadoMonteCarlo(
        n_simulacoes=n_simulacoes,
        retornos_finais=retornos_finais,
        drawdowns_maximos=drawdowns_maximos,
    )


if __name__ == "__main__":
    from engine.backtest import run_backtest

    resultado_bt = run_backtest()
    resultado_mc = run_montecarlo(resultado_bt.trades, resultado_bt.capital_inicial)
    print(resultado_mc.resumo())
