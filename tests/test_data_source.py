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
