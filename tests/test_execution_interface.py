"""Testes de `engine/execution_interface.py` (Fase 8) -- garante que
`SimulationExecutionAdapter` funciona de ponta a ponta e que
`MT5ExecutionAdapter` NUNCA executa nada de verdade (so levanta
NotImplementedError)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from engine.execution_interface import (
    MT5ExecutionAdapter,
    OrderExecutionInterface,
    SimulationExecutionAdapter,
)


def _historico(n=30, preco_base=100.0) -> pd.DataFrame:
    datas = pd.date_range("2024-01-01", periods=n, freq="B")
    precos = np.full(n, preco_base)
    return pd.DataFrame(
        {"Open": precos, "High": precos * 1.01, "Low": precos * 0.99, "Close": precos, "Volume": [1_000_000.0] * n},
        index=datas,
    )


def test_simulation_adapter_cumpre_o_protocolo():
    assert isinstance(SimulationExecutionAdapter(), OrderExecutionInterface)


def test_simulation_adapter_abre_e_fecha_posicao_por_tempo_maximo():
    adapter = SimulationExecutionAdapter()
    hist = _historico()
    r_abertura = adapter.abrir_posicao(hist.index[-1], 100.0, 1, hist)
    assert r_abertura.sucesso is True
    assert adapter.posicao_aberta() is not None

    datas_futuras = pd.date_range(hist.index[-1] + pd.Timedelta(days=1), periods=6, freq="B")
    fechado = None
    for data in datas_futuras:
        barra = {"High": 100.5, "Low": 99.5, "Close": 100.0}
        resultado = adapter.avaliar_e_fechar_se_necessario(barra)
        if resultado is not None:
            fechado = resultado
            break
    assert fechado is not None
    assert fechado.sucesso is True
    assert "tempo_maximo" in fechado.detalhe
    assert adapter.posicao_aberta() is None


def test_simulation_adapter_nunca_abre_2_posicoes_sobrepostas():
    adapter = SimulationExecutionAdapter()
    hist = _historico()
    adapter.abrir_posicao(hist.index[-1], 100.0, 1, hist)
    segunda = adapter.abrir_posicao(hist.index[-1], 101.0, 1, hist)
    assert segunda.sucesso is False
    assert "ja existe posicao" in segunda.detalhe


def test_simulation_adapter_avaliar_sem_posicao_retorna_none():
    adapter = SimulationExecutionAdapter()
    assert adapter.avaliar_e_fechar_se_necessario({"High": 1, "Low": 1, "Close": 1}) is None


def test_mt5_adapter_nunca_executa_nada_de_verdade():
    adapter = MT5ExecutionAdapter()
    with pytest.raises(NotImplementedError, match="esqueleto"):
        adapter.abrir_posicao(None, 100.0, 1, None)
    with pytest.raises(NotImplementedError, match="esqueleto"):
        adapter.avaliar_e_fechar_se_necessario(None)
    with pytest.raises(NotImplementedError, match="esqueleto"):
        adapter.posicao_aberta()


def test_mt5_adapter_nao_importa_biblioteca_mt5_real():
    import engine.execution_interface as mod

    codigo_fonte = open(mod.__file__, encoding="utf-8").read()
    assert "import MetaTrader5" not in codigo_fonte
    assert "mt5.initialize" not in codigo_fonte
