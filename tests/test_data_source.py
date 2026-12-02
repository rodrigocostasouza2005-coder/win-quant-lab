"""Testes de engine/data_source.py (MarketDataInterface / YFinanceSource).

Fase 0: estes testes usam o cache parquet JA EXISTENTE em data/raw/ (nao
fazem download via yfinance) -- cobrem carregamento + cache, sem exigir
rede nem alterar os arquivos de dados reais.
"""

from __future__ import annotations

import pandas as pd
import pytest

from engine.data_source import PERIODO_PADRAO, TICKERS, MarketDataInterface, YFinanceSource
from engine.data_loader import load_all, load_ticker


def test_yfinance_source_cumpre_o_protocolo_market_data_interface():
    fonte = YFinanceSource()
    assert isinstance(fonte, MarketDataInterface)


def test_yfinance_source_carrega_do_cache_existente_sem_rede():
    fonte = YFinanceSource()
    df = fonte.load("sp500")

    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert isinstance(df.index, pd.DatetimeIndex)
    assert len(df) > 0


def test_yfinance_source_todos_os_tickers_tem_cache_valido():
    fonte = YFinanceSource()
    dados = fonte.load_all()

    assert set(dados) == set(TICKERS)
    for nome, df in dados.items():
        assert len(df) > 0, f"ticker {nome} sem barras"


def test_data_loader_wrapper_delega_para_yfinance_source_mesmo_resultado():
    # engine/data_loader.py precisa continuar funcionando como wrapper fino
    # -- mesmo DataFrame que chamar YFinanceSource diretamente.
    fonte = YFinanceSource()
    df_direto = fonte.load("sp500")
    df_wrapper = load_ticker("sp500")

    pd.testing.assert_frame_equal(df_direto, df_wrapper)


def test_data_loader_load_all_wrapper_mesmo_resultado_para_todos():
    fonte = YFinanceSource()
    dados_direto = fonte.load_all()
    dados_wrapper = load_all()

    assert set(dados_direto) == set(dados_wrapper)
    for nome in dados_direto:
        pd.testing.assert_frame_equal(dados_direto[nome], dados_wrapper[nome])


def test_ticker_desconhecido_sem_cache_levanta_keyerror(tmp_path):
    fonte = YFinanceSource(raw_dir=tmp_path)
    with pytest.raises(KeyError):
        fonte.load("ticker_que_nao_existe")


def test_periodo_padrao_exposto_e_consistente():
    assert PERIODO_PADRAO == "10y"


# --- Sanity check de preco, restrito ao WIN (missao 2026-11-30) ---
#
# Restrito ao WIN de proposito: os outros 5 mercados de contexto tem
# eventos REAIS de mercado que violariam um sanity check generico (ex:
# petroleo foi a -37.63 em 2020-04-20; bitcoin ja teve >35% de salto
# diario real) -- ver docstring de LIMIAR_SALTO_PCT_DIARIO_WIN em
# engine/data_source.py. Estes testes usam monkeypatch em yf.download,
# sem rede real.


def _df_diario_sintetico(n=30, preco_base=100.0):
    import numpy as np

    datas = pd.date_range("2024-01-01", periods=n, freq="B")
    precos = np.full(n, preco_base)
    return pd.DataFrame(
        {"Open": precos, "High": precos + 0.5, "Low": precos - 0.5, "Close": precos, "Volume": [1000.0] * n},
        index=datas,
    )


def test_load_rejeita_candle_win_com_preco_negativo(monkeypatch, tmp_path):
    import engine.data_source as mod

    df = _df_diario_sintetico()
    df.loc[df.index[5], "Close"] = -1.0
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df)
    fonte = YFinanceSource(raw_dir=tmp_path)
    with pytest.raises(RuntimeError, match="preco <= 0"):
        fonte.load("win", ticker="^BVSP")


def test_load_rejeita_salto_implausivel_de_preco_win(monkeypatch, tmp_path):
    import engine.data_source as mod

    df = _df_diario_sintetico()
    # +80% em 1 dia -- bem acima do limiar diario calibrado (25%, ver
    # LIMIAR_SALTO_PCT_DIARIO_WIN), mesmo sendo generoso o bastante pra
    # nao rejeitar o pior salto diario REAL ja observado no projeto (~14,8%).
    df.loc[df.index[5], ["Open", "High", "Low", "Close"]] = df.loc[df.index[4], "Close"] * 1.8
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df)
    fonte = YFinanceSource(raw_dir=tmp_path)
    with pytest.raises(RuntimeError, match="salto implausivel"):
        fonte.load("win", ticker="^BVSP")


def test_load_aceita_candle_win_normal_sem_quebrar(monkeypatch, tmp_path):
    import engine.data_source as mod

    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_diario_sintetico())
    fonte = YFinanceSource(raw_dir=tmp_path)
    df = fonte.load("win", ticker="^BVSP")
    assert len(df) == 30


def test_load_remove_candle_duplicado_e_reordena_fresh_download(monkeypatch, tmp_path):
    # Fechamento de incidente 2026-12-02 (secao 4): mesma garantia
    # defensiva do path intraday, aplicada ao path diario -- candle
    # duplicado/fora de ordem no download fresco nao deve corromper
    # qual barra e a "ultima" para o sanity-check de salto.
    import engine.data_source as mod

    df = _df_diario_sintetico()
    duplicata = df.iloc[[5]].copy()
    duplicata["Close"] = duplicata["Close"].iloc[0] + 0.5  # diferente mas dentro do limiar diario (25%)
    df_sujo = pd.concat([df, duplicata])
    df_sujo = df_sujo.iloc[[0, 2, 1] + list(range(3, len(df_sujo)))]  # desordena o inicio tambem
    assert len(df_sujo) == 31
    assert not df_sujo.index.is_monotonic_increasing

    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df_sujo)
    fonte = YFinanceSource(raw_dir=tmp_path)
    df_carregado = fonte.load("win", ticker="^BVSP")

    assert len(df_carregado) == 30
    assert df_carregado.index.is_monotonic_increasing
    assert not df_carregado.index.duplicated().any()
    assert df_carregado.loc[df.index[5], "Close"] == df.loc[df.index[5], "Close"] + 0.5


def test_load_sanity_check_nao_se_aplica_a_outros_mercados_de_contexto(monkeypatch, tmp_path):
    # Mesmo um salto/preco que violaria o limiar do WIN passa sem
    # problema para petroleo/bitcoin/etc -- por design (ver docstring de
    # LIMIAR_SALTO_PCT_DIARIO_WIN): esses mercados tem eventos reais de
    # mercado (ex: petroleo negativo em 2020) que nao sao corrupcao de dado.
    import engine.data_source as mod

    df = _df_diario_sintetico()
    df.loc[df.index[5], "Close"] = -5.0  # evento real p/ petroleo (CL=F), nao corrupcao
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df)
    fonte = YFinanceSource(raw_dir=tmp_path)
    df_resultado = fonte.load("petroleo", ticker="CL=F")  # nao deve levantar
    assert len(df_resultado) == 30
