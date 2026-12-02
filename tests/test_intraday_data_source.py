"""Testes de `engine/intraday_data_source.py`. NAO chama yfinance de
verdade (sem rede) -- usa monkeypatch em `yf.download` com dados
sinteticos controlados, seguindo o padrao de isolamento ja usado em
`tests/test_data_source.py`."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

import engine.intraday_data_source as mod
from engine.intraday_data_source import IntradayDataInterface, YFinanceIntradaySource


def _df_sintetico(n=50):
    datas = pd.date_range("2026-11-27 10:00", periods=n, freq="5min", tz="America/Sao_Paulo")
    precos = 100 + np.arange(n) * 0.1
    return pd.DataFrame(
        {"Open": precos, "High": precos + 0.1, "Low": precos - 0.1, "Close": precos, "Volume": [0.0] * n},
        index=datas,
    )


def test_yfinance_intraday_source_cumpre_o_protocolo():
    assert isinstance(YFinanceIntradaySource(), IntradayDataInterface)


def test_load_intraday_retorna_dataframe_ohlcv(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_sintetico())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    df = source.load_intraday("win", "^BVSP")
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert len(df) == 50


def test_load_intraday_grava_cache_best_effort(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_sintetico())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    source.load_intraday("win", "^BVSP", interval="5m")
    assert (tmp_path / "win_5m.parquet").exists()


def test_load_intraday_levanta_erro_quando_yfinance_retorna_vazio(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: pd.DataFrame())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    with pytest.raises(RuntimeError, match="nao retornou dados intraday"):
        source.load_intraday("win", "^BVSP")


def test_load_intraday_funciona_mesmo_se_cache_falhar(monkeypatch):
    # cache_dir invalido (ex: caminho que nao pode ser criado) nao deve
    # impedir o load real de dado -- cache e best-effort.
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_sintetico())
    source = YFinanceIntradaySource(cache_dir=None)
    monkeypatch.setattr(source, "_cache_dir", Pseudo_path_que_falha())
    df = source.load_intraday("win", "^BVSP")
    assert len(df) == 50


class Pseudo_path_que_falha:
    def mkdir(self, *a, **k):
        raise OSError("falha simulada de disco")


# --- Sanity check de preco (missao 2026-11-30 -- gap real de auditoria) ---


def _df_com_candle_negativo(n=30):
    df = _df_sintetico(n)
    df.loc[df.index[10], "Close"] = -1.0
    return df


def _df_com_preco_zero(n=30):
    df = _df_sintetico(n)
    df.loc[df.index[10], "Open"] = 0.0
    return df


def _df_com_salto_implausivel(n=30):
    df = _df_sintetico(n)
    # candle 15 pula 50% em relacao ao candle 14 -- bem acima do limiar
    # de 10% calibrado para barras de 5min do WIN (ver LIMIAR_SALTO_PCT_INTRADAY).
    df.loc[df.index[15], ["Open", "High", "Low", "Close"]] = df.loc[df.index[14], "Close"] * 1.5
    return df


def test_load_intraday_rejeita_candle_com_preco_negativo(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_com_candle_negativo())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    with pytest.raises(RuntimeError, match="preco <= 0"):
        source.load_intraday("win", "^BVSP")


def test_load_intraday_rejeita_candle_com_preco_zero(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_com_preco_zero())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    with pytest.raises(RuntimeError, match="preco <= 0"):
        source.load_intraday("win", "^BVSP")


def test_load_intraday_rejeita_salto_implausivel_de_preco(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_com_salto_implausivel())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    with pytest.raises(RuntimeError, match="salto implausivel"):
        source.load_intraday("win", "^BVSP")


def test_load_intraday_aceita_candle_normal_sem_quebrar(monkeypatch, tmp_path):
    # Dado "bom" (mesmo usado pelos outros testes deste arquivo) nunca
    # deve ser rejeitado -- sem regressao no caso feliz.
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: _df_sintetico())
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    df = source.load_intraday("win", "^BVSP")
    assert len(df) == 50


# --- Regressao do incidente real de 2026-12-01 (teste A/B do pedido de
# fechamento de incidente): o sanity-check so deve considerar as ultimas
# `JANELA_SALTO_INTRADAY` barras -- uma anomalia FORA dessa janela (ja
# "velha" no cache de 60 dias) nao pode travar o feed indefinidamente,
# mas uma anomalia DENTRO da janela (recente) ainda precisa ser pega.
# Os testes acima (`_df_com_salto_implausivel`, n=50) nunca exercitam
# isso de fato -- 50 < JANELA_SALTO_INTRADAY=300, entao `df.tail(300)`
# nesses testes sempre devolve o df inteiro, mascarando o comportamento
# de janela. Aqui o df e deliberadamente MAIOR que a janela.


def _df_grande_com_anomalia(indice_anomalia: int, n: int = 400) -> pd.DataFrame:
    datas = pd.date_range("2026-10-01 10:00", periods=n, freq="5min", tz="America/Sao_Paulo")
    precos = 100 + np.arange(n) * 0.01  # tendencia leve, sem saltos
    df = pd.DataFrame(
        {"Open": precos, "High": precos + 0.1, "Low": precos - 0.1, "Close": precos, "Volume": [0.0] * n},
        index=datas,
    )
    df.loc[df.index[indice_anomalia], ["Open", "High", "Low", "Close"]] = df.loc[df.index[indice_anomalia - 1], "Close"] * 1.5
    return df


def test_load_intraday_anomalia_fora_da_janela_recente_nao_bloqueia(monkeypatch, tmp_path):
    n = 400
    indice_antigo = 10  # bem fora das ultimas mod.JANELA_SALTO_INTRADAY (300) barras
    assert (n - 1) - indice_antigo > mod.JANELA_SALTO_INTRADAY  # confirma que o teste exercita o cenario certo
    df = _df_grande_com_anomalia(indice_antigo, n=n)
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df)
    source = YFinanceIntradaySource(cache_dir=tmp_path)

    df_carregado = source.load_intraday("win", "^BVSP")  # nao deve levantar

    assert len(df_carregado) == n


def test_load_intraday_anomalia_dentro_da_janela_recente_ainda_e_rejeitada(monkeypatch, tmp_path):
    n = 400
    indice_recente = n - 5  # dentro das ultimas 300 barras
    assert (n - 1) - indice_recente < mod.JANELA_SALTO_INTRADAY
    df = _df_grande_com_anomalia(indice_recente, n=n)
    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df)
    source = YFinanceIntradaySource(cache_dir=tmp_path)

    with pytest.raises(RuntimeError, match="salto implausivel"):
        source.load_intraday("win", "^BVSP")


# --- Fechamento de incidente 2026-12-02 (secao 4 da missao de integracao):
# `validar_candles_ohlc` usa `df.tail(janela_salto)`, que depende de
# ordem ascendente -- sem normalizacao defensiva, candle duplicado ou
# fora de ordem (nunca observado no yfinance real, mas sem garantia)
# poderia corromper silenciosamente qual barra e considerada "recente".


def test_load_intraday_remove_candle_duplicado_mantendo_o_mais_recente(monkeypatch, tmp_path):
    df = _df_sintetico(n=10)
    duplicata = df.iloc[[5]].copy()
    duplicata["Close"] = duplicata["Close"].iloc[0] + 0.05  # diferente mas dentro do limiar, pra nao disparar o sanity-check de salto
    df_com_duplicata = pd.concat([df, duplicata]).sort_index(kind="stable")
    assert len(df_com_duplicata) == 11

    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df_com_duplicata)
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    df_carregado = source.load_intraday("win", "^BVSP")

    assert len(df_carregado) == 10
    assert not df_carregado.index.duplicated().any()
    assert df_carregado.loc[df.index[5], "Close"] == df.loc[df.index[5], "Close"] + 0.05  # ultima ocorrencia e a mantida


def test_load_intraday_reordena_candles_fora_de_ordem_temporal(monkeypatch, tmp_path):
    df = _df_sintetico(n=10)
    df_fora_de_ordem = df.iloc[[3, 0, 1, 2, 4, 5, 6, 7, 8, 9]]  # embaralha so o inicio
    assert not df_fora_de_ordem.index.is_monotonic_increasing

    monkeypatch.setattr(mod.yf, "download", lambda *a, **k: df_fora_de_ordem)
    source = YFinanceIntradaySource(cache_dir=tmp_path)
    df_carregado = source.load_intraday("win", "^BVSP")

    assert df_carregado.index.is_monotonic_increasing
    assert len(df_carregado) == 10
