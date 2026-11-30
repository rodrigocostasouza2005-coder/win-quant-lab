"""Testes de `agents/strategy.py` (Fase 4): regressao do breakout
(deve ser byte-a-byte identico ao comportamento pre-Fase 4 de
`WinAgent._detecta_breakout`) + comportamento novo de
`EstrategiaMeanReversion`."""

from __future__ import annotations

import numpy as np
import pandas as pd

from agents.base import ContextRead
from agents.strategy import (
    EstrategiaBreakoutFalseBreakout,
    EstrategiaMeanReversion,
    EstrategiaMomentumAbsoluto,
    EstrategiaTrendFollowingMediasMoveis,
    EstrategiaVolatilityExpansion,
)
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


# --- EstrategiaTrendFollowingMediasMoveis (nova, Fase 4b/5-prep) ---

_CLOSES_GOLDEN_CROSS = [101, 100, 99, 98, 97, 96, 95, 94, 93, 95, 98, 102]
_CLOSES_DEATH_CROSS = [200 - c for c in _CLOSES_GOLDEN_CROSS]


def test_trend_following_detecta_golden_cross_confirmado():
    df = _df_ohlcv(_CLOSES_GOLDEN_CROSS)
    est = EstrategiaTrendFollowingMediasMoveis(sma_curta=3, sma_longa=8, janela_inclinacao=1)
    deteccao = est.detectar(df)
    assert deteccao.setup == "golden_cross"
    assert deteccao.direcao == "compra"
    assert deteccao.confirmado is True


def test_trend_following_detecta_death_cross_confirmado():
    df = _df_ohlcv(_CLOSES_DEATH_CROSS)
    est = EstrategiaTrendFollowingMediasMoveis(sma_curta=3, sma_longa=8, janela_inclinacao=1)
    deteccao = est.detectar(df)
    assert deteccao.setup == "death_cross"
    assert deteccao.direcao == "venda"
    assert deteccao.confirmado is True


def test_trend_following_sem_cruzamento_em_serie_flat():
    closes = [100.0] * 12  # constante -- SMA curta e longa sempre iguais, nunca cruzam
    df = _df_ohlcv(closes)
    est = EstrategiaTrendFollowingMediasMoveis(sma_curta=3, sma_longa=8, janela_inclinacao=1)
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"
    assert deteccao.direcao == "nenhuma"


def test_trend_following_cruzamento_sem_inclinacao_confirmada_e_descartado():
    # janela_inclinacao maior (3) sobre a mesma serie de golden cross --
    # a SMA longa ainda nao tinha virado claramente nos 3 dias anteriores.
    df = _df_ohlcv(_CLOSES_GOLDEN_CROSS)
    est = EstrategiaTrendFollowingMediasMoveis(sma_curta=3, sma_longa=8, janela_inclinacao=3)
    deteccao = est.detectar(df)
    assert deteccao.setup == "golden_cross"
    assert deteccao.confirmado is False
    assert deteccao.direcao == "nenhuma"


def test_trend_following_historico_insuficiente_retorna_nenhum():
    df = _df_ohlcv([100.0] * 5)
    est = EstrategiaTrendFollowingMediasMoveis(sma_curta=3, sma_longa=8, janela_inclinacao=1)
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"
    assert "insuficiente" in deteccao.motivo


def test_trend_following_sma_curta_deve_ser_menor_que_sma_longa():
    import pytest

    with pytest.raises(ValueError):
        EstrategiaTrendFollowingMediasMoveis(sma_curta=50, sma_longa=10)


def test_win_agent_com_estrategia_trend_following_plugada():
    df = _df_ohlcv(_CLOSES_GOLDEN_CROSS)
    estrategia = EstrategiaTrendFollowingMediasMoveis(sma_curta=3, sma_longa=8, janela_inclinacao=1)
    sinal = WinAgent(estrategia=estrategia).read(df, _contexto_neutro())
    assert sinal.setup == "golden_cross"
    assert sinal.direcao == "compra"
    assert sinal.confianca > 0


# --- EstrategiaVolatilityExpansion (nova, Fase 4c) ---


def _serie_squeeze(seed=7, n_base=125, choque_pct=0.05):
    rng = np.random.default_rng(seed)
    retornos_base = rng.normal(0, 0.001, n_base)
    precos = list(100 * np.cumprod(1 + retornos_base))
    precos.append(precos[-1] * (1 + choque_pct))
    return precos


def test_volatility_expansion_detecta_expansao_de_alta_apos_squeeze():
    df = _df_ohlcv(_serie_squeeze(choque_pct=0.05))
    est = EstrategiaVolatilityExpansion(janela_vol=20, janela_percentil=100, percentil_squeeze_maximo=0.20, multiplicador_expansao=2.0)
    deteccao = est.detectar(df)
    assert deteccao.setup == "expansao_alta"
    assert deteccao.direcao == "compra"
    assert deteccao.confirmado is True


def test_volatility_expansion_detecta_expansao_de_baixa_apos_squeeze():
    df = _df_ohlcv(_serie_squeeze(choque_pct=-0.05))
    est = EstrategiaVolatilityExpansion(janela_vol=20, janela_percentil=100, percentil_squeeze_maximo=0.20, multiplicador_expansao=2.0)
    deteccao = est.detectar(df)
    assert deteccao.setup == "expansao_baixa"
    assert deteccao.direcao == "venda"
    assert deteccao.confirmado is True


def test_volatility_expansion_sem_squeeze_nao_detecta():
    rng = np.random.default_rng(3)
    retornos = rng.normal(0, 0.01, 126)
    precos = list(100 * np.cumprod(1 + retornos))
    df = _df_ohlcv(precos)
    est = EstrategiaVolatilityExpansion(janela_vol=20, janela_percentil=100, percentil_squeeze_maximo=0.20, multiplicador_expansao=2.0)
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"
    assert "sem squeeze" in deteccao.motivo


def test_volatility_expansion_squeeze_sem_expansao_nao_detecta():
    df = _df_ohlcv(_serie_squeeze(choque_pct=0.0004))  # continua quieto, sem choque real
    est = EstrategiaVolatilityExpansion(janela_vol=20, janela_percentil=100, percentil_squeeze_maximo=0.20, multiplicador_expansao=2.0)
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"
    assert "sem expansao" in deteccao.motivo


def test_volatility_expansion_historico_insuficiente_retorna_nenhum():
    df = _df_ohlcv([100.0] * 10)
    est = EstrategiaVolatilityExpansion()
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"
    assert "insuficiente" in deteccao.motivo


def test_win_agent_com_estrategia_volatility_expansion_plugada():
    df = _df_ohlcv(_serie_squeeze(choque_pct=0.05))
    estrategia = EstrategiaVolatilityExpansion(janela_vol=20, janela_percentil=100, percentil_squeeze_maximo=0.20, multiplicador_expansao=2.0)
    sinal = WinAgent(estrategia=estrategia).read(df, _contexto_neutro())
    assert sinal.setup == "expansao_alta"
    assert sinal.direcao == "compra"
    assert sinal.confianca > 0


# --- exigir_volume=False (Paper Trading Intraday, 2026-11-30) ---


def test_breakout_com_exigir_volume_false_confirma_sem_volume():
    closes = [100.0] * 20 + [103.0]
    volumes = [0.0] * 21  # intraday: volume SEMPRE zero (achado empirico)
    df = _df_ohlcv(closes, volumes)

    deteccao = EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False).detectar(df)
    assert deteccao.setup == "breakout_alta"
    assert deteccao.direcao == "compra"
    assert deteccao.confirmado is True
    assert "DESATIVADO" in deteccao.motivo


def test_breakout_default_continua_exigindo_volume():
    # Regressao: default (exigir_volume=True) nao muda -- com volume zero,
    # a estrategia NAO confirma, exatamente como antes desta extensao.
    closes = [100.0] * 20 + [103.0]
    volumes = [0.0] * 21
    df = _df_ohlcv(closes, volumes)

    deteccao = EstrategiaBreakoutFalseBreakout(n_lookback=20).detectar(df)
    assert deteccao.confirmado is False
    assert "sem confirmacao de volume" in deteccao.motivo


# --- EstrategiaMomentumAbsoluto (nova, Fase 4d) ---


def test_momentum_absoluto_detecta_cruzamento_de_alta():
    precos = [100.0] * 253 + [116.0]
    df = _df_ohlcv(precos)
    est = EstrategiaMomentumAbsoluto(janela=252, limiar=0.10)
    deteccao = est.detectar(df)
    assert deteccao.setup == "momentum_alto"
    assert deteccao.direcao == "compra"
    assert deteccao.confirmado is True


def test_momentum_absoluto_detecta_cruzamento_de_baixa():
    precos = [100.0] * 253 + [84.0]
    df = _df_ohlcv(precos)
    est = EstrategiaMomentumAbsoluto(janela=252, limiar=0.10)
    deteccao = est.detectar(df)
    assert deteccao.setup == "momentum_baixo"
    assert deteccao.direcao == "venda"
    assert deteccao.confirmado is True


def test_momentum_absoluto_sem_cruzamento_em_serie_flat():
    precos = [100.0] * 254
    df = _df_ohlcv(precos)
    est = EstrategiaMomentumAbsoluto(janela=252, limiar=0.10)
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"


def test_momentum_absoluto_nao_dispara_repetidamente_apos_a_travessia():
    # Depois do dia de cruzamento, se o retorno acumulado continuar
    # ACIMA do limiar (sem nova travessia), nao deve gerar novo evento --
    # garante que o sinal e discreto (1 evento por travessia), nao um
    # estado continuo.
    precos = [100.0] * 253 + [116.0, 117.0]
    df = _df_ohlcv(precos)
    est = EstrategiaMomentumAbsoluto(janela=252, limiar=0.10)
    deteccao = est.detectar(df)
    assert deteccao.setup == "nenhum"


def test_momentum_absoluto_historico_insuficiente_retorna_nenhum():
    df = _df_ohlcv([100.0] * 10)
    deteccao = EstrategiaMomentumAbsoluto(janela=252).detectar(df)
    assert deteccao.setup == "nenhum"
    assert "insuficiente" in deteccao.motivo


def test_win_agent_com_estrategia_momentum_absoluto_plugada():
    precos = [100.0] * 253 + [116.0]
    df = _df_ohlcv(precos)
    estrategia = EstrategiaMomentumAbsoluto(janela=252, limiar=0.10)
    sinal = WinAgent(estrategia=estrategia).read(df, _contexto_neutro())
    assert sinal.setup == "momentum_alto"
    assert sinal.direcao == "compra"
    assert sinal.confianca > 0
