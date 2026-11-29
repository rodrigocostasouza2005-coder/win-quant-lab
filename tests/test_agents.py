"""Testes dos agentes (agents/) com dados sinteticos."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from agents.base import RiskDecision, WinSignal
from agents.committee_agent import CommitteeAgent
from agents.context_agent import ContextAgent
from agents.market_agent import MarketAgent


def _dataset_sintetico(n=400, tendencia=0.0005, vol=0.01, seed=1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    retornos = rng.normal(loc=tendencia, scale=vol, size=n)
    preco = 100 * np.cumprod(1 + retornos)
    datas = pd.date_range("2022-01-01", periods=n, freq="B")
    df = pd.DataFrame(
        {
            "Open": preco,
            "High": preco * 1.002,
            "Low": preco * 0.998,
            "Close": preco,
            "Volume": rng.integers(1_000_000, 2_000_000, size=n),
        },
        index=datas,
    )
    return df


def test_market_agent_tendencia_alta_clara():
    df = _dataset_sintetico(tendencia=0.004, vol=0.004, seed=2)
    leitura = MarketAgent("TEST", "teste").read(df)
    assert leitura.trend == "alta"


def test_market_agent_tendencia_baixa_clara():
    df = _dataset_sintetico(tendencia=-0.004, vol=0.004, seed=3)
    leitura = MarketAgent("TEST", "teste").read(df)
    assert leitura.trend == "baixa"


def test_market_agent_vol_regime_alta_com_volatilidade_artificial():
    # primeiros 2 anos com vol baixa estavel, ultimos 20 dias com vol muito alta
    base = _dataset_sintetico(n=500, tendencia=0.0, vol=0.003, seed=4)
    rng = np.random.default_rng(5)
    preco_base = base["Close"].iloc[-1]
    choque = rng.normal(loc=0.0, scale=0.08, size=20)  # vol MUITO maior que a base
    preco_choque = preco_base * np.cumprod(1 + choque)
    datas_choque = pd.date_range(base.index[-1] + pd.Timedelta(days=1), periods=20, freq="B")
    df_choque = pd.DataFrame(
        {
            "Open": preco_choque,
            "High": preco_choque * 1.01,
            "Low": preco_choque * 0.99,
            "Close": preco_choque,
            "Volume": rng.integers(1_000_000, 2_000_000, size=20),
        },
        index=datas_choque,
    )
    df = pd.concat([base, df_choque])

    leitura = MarketAgent("TEST", "teste").read(df)
    assert leitura.vol_regime == "alta"


def test_context_agent_cinco_leituras_favoraveis_risk_on():
    df_alta = _dataset_sintetico(tendencia=0.004, vol=0.004, seed=10)
    leituras = {
        nome: MarketAgent(nome, nome).read(_dataset_sintetico(tendencia=0.004, vol=0.004, seed=10 + i))
        for i, nome in enumerate(["sp500", "nasdaq", "bitcoin", "ouro", "petroleo"])
    }
    contexto = ContextAgent().consolidate(leituras)
    assert contexto.risk_appetite == "risk-on"
    assert contexto.confidence >= 0.6


def test_context_agent_leituras_mistas_registra_divergencia():
    leituras = {
        "sp500": MarketAgent("sp500", "sp500").read(_dataset_sintetico(tendencia=0.005, vol=0.004, seed=20)),
        "nasdaq": MarketAgent("nasdaq", "nasdaq").read(_dataset_sintetico(tendencia=-0.005, vol=0.004, seed=21)),
        "bitcoin": MarketAgent("bitcoin", "bitcoin").read(_dataset_sintetico(tendencia=0.0, vol=0.004, seed=22)),
        "ouro": MarketAgent("ouro", "ouro").read(_dataset_sintetico(tendencia=0.0, vol=0.004, seed=23)),
        "petroleo": MarketAgent("petroleo", "petroleo").read(_dataset_sintetico(tendencia=0.0, vol=0.004, seed=24)),
    }
    contexto = ContextAgent().consolidate(leituras)
    assert len(contexto.divergences) >= 1


def test_committee_agent_nunca_aprova_quando_risco_veta():
    sinal = WinSignal(setup="breakout_alta", direcao="compra", confirma_contexto=True, confianca=0.9)
    risco = RiskDecision(aprovado=False, tamanho=0.0, motivo="circuit breaker")
    contexto = ContextAgent().consolidate(
        {
            nome: MarketAgent(nome, nome).read(_dataset_sintetico(tendencia=0.004, vol=0.004, seed=30 + i))
            for i, nome in enumerate(["sp500", "nasdaq", "bitcoin", "ouro", "petroleo"])
        }
    )

    decisao = CommitteeAgent().decide("2024-01-01", contexto, sinal, risco)
    assert decisao.acao == "nenhuma"


def test_market_agent_erro_com_historico_insuficiente():
    df_curto = _dataset_sintetico(n=10)
    with pytest.raises(ValueError):
        MarketAgent("TEST", "teste").read(df_curto)
