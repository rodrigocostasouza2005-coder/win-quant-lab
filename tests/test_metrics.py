"""Testes de `engine/metrics.py::sortino_ratio` (Fase 3) com series
sinteticas calculadas na mao -- segue o mesmo padrao de rigor da
auditoria do Sharpe (ver `engine/metrics.py::sharpe_ratio`)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from engine.metrics import sortino_ratio

TRADES_DUMMY = pd.DataFrame({"resultado_capital": [1.0, -1.0, 2.0]})


def _serie(valores: list[float]) -> pd.Series:
    datas = pd.date_range("2024-01-01", periods=len(valores), freq="D")
    return pd.Series(valores, index=datas, name="equity")


def test_sortino_retorna_zero_quando_trades_vazio():
    trades_vazio = pd.DataFrame({"resultado_capital": []})
    assert sortino_ratio(trades_vazio, 10_000.0, _serie([10_000.0, 10_001.0])) == 0.0


def test_sortino_retorna_none_sem_equity_curve_suficiente():
    assert sortino_ratio(TRADES_DUMMY, 10_000.0, None) is None
    assert sortino_ratio(TRADES_DUMMY, 10_000.0, _serie([10_000.0])) is None


def test_sortino_retorna_none_quando_nenhum_retorno_diario_negativo():
    # Serie so sobe -- downside deviation = 0, Sortino "infinito" nao e
    # util, deve retornar None (mesma filosofia do Sharpe com desvio 0).
    serie = _serie([10_000.0, 10_100.0, 10_200.0, 10_300.0])
    assert sortino_ratio(TRADES_DUMMY, 10_000.0, serie) is None


def test_sortino_calculado_na_mao_caso_sintetico():
    # Retornos diarios: +1%, -2%, +1%, -1% (sobre o valor do dia anterior)
    valores = [10_000.0]
    for r in (0.01, -0.02, 0.01, -0.01):
        valores.append(valores[-1] * (1 + r))
    serie = _serie(valores)

    retornos = serie.pct_change().dropna()
    media = retornos.mean()
    negativos = retornos[retornos < 0]
    downside_dev_esperado = float(np.sqrt((negativos**2).mean()))
    sortino_esperado = (media / downside_dev_esperado) * np.sqrt(252)

    resultado = sortino_ratio(TRADES_DUMMY, 10_000.0, serie)
    assert resultado is not None
    assert abs(resultado - sortino_esperado) < 1e-9


def test_sortino_usa_denominador_diferente_do_sharpe():
    # Sortino e Sharpe usam o MESMO numerador (media dos retornos diarios)
    # mas denominadores diferentes (downside deviation, sqrt(media dos
    # retornos NEGATIVOS ao quadrado) vs. desvio padrao total da serie,
    # que usa a media da serie como referencia) -- numa serie assimetrica
    # os dois denominadores nao coincidem, logo os ratios devem DIFERIR.
    from engine.metrics import sharpe_ratio

    valores = [10_000.0]
    for r in (0.005, 0.005, 0.005, -0.08, 0.005, 0.005):
        valores.append(valores[-1] * (1 + r))
    serie = _serie(valores)

    sharpe = sharpe_ratio(TRADES_DUMMY, 10_000.0, serie)
    sortino = sortino_ratio(TRADES_DUMMY, 10_000.0, serie)
    assert sharpe is not None and sortino is not None
    assert sortino != sharpe
