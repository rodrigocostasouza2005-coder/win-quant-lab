"""Testes do motor de backtest (engine/backtest.py) com dados sinteticos."""

from __future__ import annotations

import numpy as np
import pandas as pd

from engine.backtest import run_backtest


def _ticker_sintetico(n=320, seed=0, tendencia=0.0003, vol=0.01) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    retornos = rng.normal(loc=tendencia, scale=vol, size=n)
    preco = 100 * np.cumprod(1 + retornos)
    datas = pd.date_range("2023-01-02", periods=n, freq="B")
    return pd.DataFrame(
        {
            "Open": preco,
            "High": preco * (1 + rng.uniform(0.0, 0.01, size=n)),
            "Low": preco * (1 - rng.uniform(0.0, 0.01, size=n)),
            "Close": preco,
            "Volume": rng.integers(1_000_000, 5_000_000, size=n),
        },
        index=datas,
    )


def test_backtest_roda_sem_quebrar_e_gera_colunas_esperadas():
    dados = {
        "sp500": _ticker_sintetico(seed=1),
        "nasdaq": _ticker_sintetico(seed=2),
        "bitcoin": _ticker_sintetico(seed=3),
        "ouro": _ticker_sintetico(seed=4),
        "petroleo": _ticker_sintetico(seed=5),
        "win": _ticker_sintetico(seed=6, vol=0.015),
    }

    resultado = run_backtest(dados=dados, capital_inicial=10_000.0)

    colunas_esperadas = {
        "data_entrada",
        "data_saida",
        "direcao",
        "preco_entrada",
        "preco_saida",
        "delta_pontos_liquido",
        "tamanho_fracao_capital",
        "resultado_capital",
        "capital_apos",
        "contexto_risk_appetite",
        "confianca_comite",
    }
    assert colunas_esperadas.issubset(set(resultado.trades.columns))
    assert len(resultado.decisoes) > 0
