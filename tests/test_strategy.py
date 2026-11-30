"""Testes de `agents/strategy.py` (Fase 4): regressao do breakout
(deve ser byte-a-byte identico ao comportamento pre-Fase 4 de
`WinAgent._detecta_breakout`) + comportamento novo de
`EstrategiaMeanReversion`."""

from __future__ import annotations

import numpy as np
import pandas as pd

from agents.base import ContextRead
from agents.strategy import EstrategiaBreakoutFalseBreakout, EstrategiaMeanReversion
from agents.win_agent import WinAgent


def _df_ohlcv(closes: list[float], volumes: list[float] | None = None) -> pd.DataFrame:
    datas = pd.date_range("2024-01-01", periods=len(closes), freq="B")
    closes_arr = np.array(closes, dtype=float)
    if volumes is None:
        volumes = [1_000_000.0] * len(closes)
    return pd.DataFrame(
        {
            "Open": closes_arr,
            "High": closes_arr * 1.001,
            "Low": closes_arr * 0.999,
            "Close": closes_arr,
            "Volume": volumes,
        },
        index=datas,
    )


def _contexto_neutro() -> ContextRead:
    return ContextRead(risk_appetite="neutro", confidence=0.5, divergences=[], detalhes=[])


# --- Regressao: EstrategiaBreakoutFalseBreakout via WinAgent (estrategia padrao) ---


def test_win_agent_default_usa_breakout_e_detecta_rompimento_alta_com_volume():
    closes = [100.0] * 20 + [103.0]  # rompe a maxima dos 20 anteriores
    volumes = [1_000_000.0] * 20 + [2_000_000.0]  # volume bem acima da media
    df = _df_ohlcv(closes, volumes)

    sinal = WinAgent(n_lookback=20).read(df, _contexto_neutro())
    assert sinal.setup == "breakout_alta"
    assert sinal.direcao == "compra"
    assert sinal.confianca > 0


def test_win_agent_default_sem_rompimento_retorna_nenhum():
    closes = [100.0 + (i % 2) * 0.1 for i in range(25)]  # lateral, sem rompimento
    df = _df_ohlcv(closes)
    sinal = WinAgent(n_lookback=20).read(df, _contexto_neutro())
    assert sinal.setup == "nenhum"
    assert sinal.direcao == "nenhuma"
    assert sinal.confianca == 0.0


def test_win_agent_default_rompimento_sem_volume_nao_gera_sinal():
    closes = [100.0] * 20 + [103.0]
    volumes = [1_000_000.0] * 21  # volume igual a media -- nao confirma
    df = _df_ohlcv(closes, volumes)
    sinal = WinAgent(n_lookback=20).read(df, _contexto_neutro())
    assert sinal.setup == "nenhum"
    assert "sem confirmacao de volume" in sinal.motivo


def test_estrategia_breakout_isolada_mesmo_resultado_que_via_win_agent():
    # Prova de regressao: chamar a estrategia direto produz o MESMO setup
    # que WinAgent (default) produzia antes da extracao para agents/strategy.py.
    closes = [100.0] * 20 + [96.0]  # rompe a MINIMA
    volumes = [1_000_000.0] * 20 + [3_000_000.0]
    df = _df_ohlcv(closes, volumes)

    deteccao = EstrategiaBreakoutFalseBreakout(n_lookback=20).detectar(df)
    sinal = WinAgent(n_lookback=20).read(df, _contexto_neutro())

    assert deteccao.setup == "breakout_baixa" == sinal.setup
    assert deteccao.direcao == "venda" == sinal.direcao


# --- EstrategiaMeanReversion (nova, Fase 4) ---


def test_mean_reversion_detecta_sobrevenda_com_volume_nao_elevado():
    # 20 barras estaveis em 100, depois uma queda forte (fora da faixa normal)
    closes = [100.0] * 20 + [90.0]
    volumes = [1_000_000.0] * 21  # volume normal, nao elevado
    df = _df_ohlcv(closes, volumes)

    deteccao = EstrategiaMeanReversion(janela=20, z_limiar=2.0).detectar(df)
    assert deteccao.setup == "reversao_alta"
    assert deteccao.direcao == "compra"
    assert deteccao.confirmado is True


def test_mean_reversion_detecta_sobrecompra_com_volume_nao_elevado():
    closes = [100.0] * 20 + [110.0]
    volumes = [1_000_000.0] * 21
    df = _df_ohlcv(closes, volumes)

    deteccao = EstrategiaMeanReversion(janela=20, z_limiar=2.0).detectar(df)
    assert deteccao.setup == "reversao_baixa"
    assert deteccao.direcao == "venda"
    assert deteccao.confirmado is True


def test_mean_reversion_descarta_sinal_quando_volume_elevado():
    # Mesmo desvio extremo, mas com volume MUITO acima da media -- hipotese:
    # pode ser mudanca de regime real, nao ruido -- NAO deve confirmar.
    closes = [100.0] * 20 + [90.0]
    volumes = [1_000_000.0] * 20 + [5_000_000.0]
    df = _df_ohlcv(closes, volumes)

    deteccao = EstrategiaMeanReversion(janela=20, z_limiar=2.0, filtro_volume_multiplicador_maximo=1.2).detectar(df)
    assert deteccao.setup == "reversao_alta"
    assert deteccao.confirmado is False
    assert deteccao.direcao == "nenhuma"
    assert "volume ELEVADO" in deteccao.motivo


def test_mean_reversion_sem_desvio_extremo_retorna_nenhum():
    closes = [100.0 + (i % 2) * 0.05 for i in range(25)]  # quase sem variacao
    df = _df_ohlcv(closes)
    deteccao = EstrategiaMeanReversion(janela=20, z_limiar=2.0).detectar(df)
    assert deteccao.setup == "nenhum"
    assert deteccao.direcao == "nenhuma"


def test_mean_reversion_historico_insuficiente_retorna_nenhum():
    df = _df_ohlcv([100.0] * 10)
    deteccao = EstrategiaMeanReversion(janela=20).detectar(df)
    assert deteccao.setup == "nenhum"
    assert "insuficiente" in deteccao.motivo


def test_win_agent_com_estrategia_mean_reversion_plugada():
    closes = [100.0] * 20 + [90.0]
    volumes = [1_000_000.0] * 21
    df = _df_ohlcv(closes, volumes)

    estrategia = EstrategiaMeanReversion(janela=20, z_limiar=2.0)
    sinal = WinAgent(estrategia=estrategia).read(df, _contexto_neutro())
    assert sinal.setup == "reversao_alta"
    assert sinal.direcao == "compra"
    assert sinal.confianca > 0
