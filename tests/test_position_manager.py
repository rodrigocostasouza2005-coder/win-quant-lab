"""Testes de engine/position_manager.py (stop por ATR(14) + saida por tempo
maximo).

Fase 2 do roadmap: os casos de ATR/stop/tempo-maximo abaixo sao calculados
NA MAO (ver comentarios) -- nao reproduzem nenhum numero do backtest real
(que depende dos 260 dias de aquecimento), ao contrario de
tests/test_execution.py (Fase 0+1).
"""

from __future__ import annotations

import pandas as pd
import pytest

from engine.position_manager import (
    MAX_BARRAS_HOLDING,
    MULTIPLICADOR_ATR_STOP,
    PosicaoAberta,
    abrir_posicao,
    avaliar_saida,
    calcular_atr,
)


def _df_atr_sintetico() -> pd.DataFrame:
    # 4 barras, True Range calculado na mao (periodo=3 nos testes, nao 14,
    # para o calculo manual ficar tratavel):
    #   Bar1: H=10, L=8,  C=9                        -> TR1 = H-L        = 2   (sem Close_anterior)
    #   Bar2: H=11, L=9,  C=10, Close_anterior=9      -> TR2 = max(2,2,0) = 2
    #   Bar3: H=9,  L=7,  C=8,  Close_anterior=10     -> TR3 = max(2,1,3) = 3
    #   Bar4: H=13, L=11, C=12, Close_anterior=8      -> TR4 = max(2,5,3) = 5
    # ATR(3) na ultima barra = media(TR2, TR3, TR4) = media(2, 3, 5) = 10/3
    datas = pd.date_range("2024-01-02", periods=4, freq="B")
    return pd.DataFrame(
        {
            "Open": [9.5, 10.5, 8.0, 12.0],
            "High": [10, 11, 9, 13],
            "Low": [8, 9, 7, 11],
            "Close": [9, 10, 8, 12],
            "Volume": [1000, 1000, 1000, 1000],
        },
        index=datas,
    )


def test_calcular_atr_caso_sintetico_calculado_na_mao():
    df = _df_atr_sintetico()
    atr = calcular_atr(df, periodo=3)
    assert atr == pytest.approx(10 / 3)


def test_calcular_atr_levanta_erro_com_historico_insuficiente():
    df = _df_atr_sintetico().iloc[:2]  # só 2 barras, periodo exige 3
    with pytest.raises(ValueError):
        calcular_atr(df, periodo=3)


def test_abrir_posicao_compra_deriva_nivel_stop_2x_atr_abaixo():
    df = _df_atr_sintetico()
    atr = 10 / 3
    posicao = abrir_posicao(
        data_entrada="2024-01-10",
        preco_entrada=100.0,
        direcao=1,
        df_atv_historico_ate_entrada=df,
        periodo_atr=3,
    )
    assert posicao.direcao == 1
    assert posicao.preco_entrada == pytest.approx(100.0)
    assert posicao.nivel_stop == pytest.approx(100.0 - MULTIPLICADOR_ATR_STOP * atr)
    assert posicao.barras_desde_entrada == 0
    assert posicao.data_entrada == "2024-01-10"


def test_abrir_posicao_venda_deriva_nivel_stop_2x_atr_acima():
    df = _df_atr_sintetico()
    atr = 10 / 3
    posicao = abrir_posicao(
        data_entrada="2024-01-10",
        preco_entrada=100.0,
        direcao=-1,
        df_atv_historico_ate_entrada=df,
        periodo_atr=3,
    )
    assert posicao.direcao == -1
    assert posicao.nivel_stop == pytest.approx(100.0 + MULTIPLICADOR_ATR_STOP * atr)


def test_abrir_posicao_direcao_invalida_levanta_erro():
    df = _df_atr_sintetico()
    with pytest.raises(ValueError):
        abrir_posicao("2024-01-10", 100.0, direcao=0, df_atv_historico_ate_entrada=df, periodo_atr=3)


def test_avaliar_saida_stop_dispara_compra_ja_na_primeira_barra_apos_entrada():
    # Off-by-one: a primeira chamada de avaliar_saida (barra do dia
    # SEGUINTE a entrada) ja pode disparar o stop -- nao ha delay extra.
    posicao = PosicaoAberta(data_entrada="2024-01-10", preco_entrada=100.0, direcao=1, nivel_stop=95.0)
    barra = {"High": 101.0, "Low": 94.0, "Close": 96.0}  # Low <= 95 -> stop

    resultado = avaliar_saida(posicao, barra)

    assert resultado == {"preco_saida": 95.0, "motivo": "stop"}
    assert posicao.barras_desde_entrada == 1  # incrementado mesmo ao fechar


def test_avaliar_saida_stop_dispara_venda():
    posicao = PosicaoAberta(data_entrada="2024-01-10", preco_entrada=100.0, direcao=-1, nivel_stop=105.0)
    barra = {"High": 106.0, "Low": 99.0, "Close": 103.0}  # High >= 105 -> stop

    resultado = avaliar_saida(posicao, barra)

    assert resultado == {"preco_saida": 105.0, "motivo": "stop"}


def test_avaliar_saida_nao_dispara_quando_preco_fica_dentro_da_faixa():
    posicao = PosicaoAberta(data_entrada="2024-01-10", preco_entrada=100.0, direcao=1, nivel_stop=95.0)
    barra = {"High": 102.0, "Low": 98.0, "Close": 100.0}  # Low > 95, nao dispara

    resultado = avaliar_saida(posicao, barra)

    assert resultado is None
    assert posicao.barras_desde_entrada == 1


def test_avaliar_saida_tempo_maximo_quando_stop_nunca_dispara():
    # Compra com stop bem abaixo (nunca sera tocado pelas barras do teste).
    posicao = PosicaoAberta(data_entrada="2024-01-10", preco_entrada=100.0, direcao=1, nivel_stop=50.0)
    barras = [
        {"High": 101.0, "Low": 99.0, "Close": 100.5},
        {"High": 102.0, "Low": 100.0, "Close": 101.5},
        {"High": 103.0, "Low": 101.0, "Close": 102.5},
        {"High": 104.0, "Low": 102.0, "Close": 103.5},
        {"High": 105.0, "Low": 103.0, "Close": 104.5},  # 5a barra -> tempo maximo
    ]

    resultados = [avaliar_saida(posicao, barra) for barra in barras]

    assert resultados[:4] == [None, None, None, None]
    assert resultados[4] == {"preco_saida": 104.5, "motivo": "tempo_maximo"}
    assert posicao.barras_desde_entrada == MAX_BARRAS_HOLDING


def test_avaliar_saida_stop_tem_prioridade_sobre_tempo_maximo_na_mesma_barra():
    # Na 5a barra (limite de tempo), o stop TAMBEM dispara -- stop deve
    # ganhar (motivo="stop", preco_saida=nivel_stop, nao o Close).
    posicao = PosicaoAberta(data_entrada="2024-01-10", preco_entrada=100.0, direcao=1, nivel_stop=95.0)
    barras_sem_disparo = [
        {"High": 101.0, "Low": 99.0, "Close": 100.5},
        {"High": 102.0, "Low": 100.0, "Close": 101.5},
        {"High": 103.0, "Low": 101.0, "Close": 102.5},
        {"High": 104.0, "Low": 102.0, "Close": 103.5},
    ]
    for barra in barras_sem_disparo:
        assert avaliar_saida(posicao, barra) is None
    assert posicao.barras_desde_entrada == 4

    barra_5 = {"High": 106.0, "Low": 94.0, "Close": 103.0}  # Low<=95 E seria a 5a barra
    resultado = avaliar_saida(posicao, barra_5)

    assert resultado == {"preco_saida": 95.0, "motivo": "stop"}
    assert posicao.barras_desde_entrada == MAX_BARRAS_HOLDING


def test_avaliar_saida_aceita_pandas_series_como_barra():
    posicao = PosicaoAberta(data_entrada="2024-01-10", preco_entrada=100.0, direcao=1, nivel_stop=95.0)
    linha = pd.Series({"Open": 100.0, "High": 101.0, "Low": 94.0, "Close": 96.0, "Volume": 1000})

    resultado = avaliar_saida(posicao, linha)

    assert resultado == {"preco_saida": 95.0, "motivo": "stop"}
