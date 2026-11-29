"""Testes de engine/execution.py (simular_fechamento).

Fase 0: funcao pura isolada do loop de decisao. Os testes reproduzem o
calculo na mao (caso sintetico simples) e tambem o trade #0 real e
conhecido do backtest histórico (ver docs/correcao_fase1b_circuitbreaker_2026-11-29.md
e docs/fase0_1_fundacao_2026-11-29.md), para garantir que a extracao da
funcao nao mudou nenhum numero.
"""

from __future__ import annotations

import pytest

from engine.execution import simular_fechamento


def test_simular_fechamento_compra_com_lucro_caso_sintetico():
    # Caso sintetico calculado na mao:
    # delta_pontos = (108 - 100) * 1 = 8
    # delta_pontos_liquido = 8 - 5 - 2 = 1
    # resultado_capital = 10000 * 0.01 * (1 / 100) = 1.0
    # capital_apos = 10000 + 1.0 = 10001.0
    resultado = simular_fechamento(
        preco_entrada=100.0,
        preco_saida=108.0,
        direcao=1,
        custo_pontos=5.0,
        slippage_pontos=2.0,
        capital=10_000.0,
        tamanho_fracao=0.01,
    )
    assert resultado["delta_pontos"] == pytest.approx(8.0)
    assert resultado["delta_pontos_liquido"] == pytest.approx(1.0)
    assert resultado["resultado_capital"] == pytest.approx(1.0)
    assert resultado["capital_apos"] == pytest.approx(10_001.0)


def test_simular_fechamento_venda_com_lucro_caso_sintetico():
    # Short: preco cai de 100 para 95 -> lucro para quem vendeu.
    # delta_pontos = (95 - 100) * -1 = 5
    # delta_pontos_liquido = 5 - 5 - 2 = -2  (custos superam o ganho bruto)
    # resultado_capital = 10000 * 0.01 * (-2 / 100) = -2.0
    # capital_apos = 10000 - 2.0 = 9998.0
    resultado = simular_fechamento(
        preco_entrada=100.0,
        preco_saida=95.0,
        direcao=-1,
        custo_pontos=5.0,
        slippage_pontos=2.0,
        capital=10_000.0,
        tamanho_fracao=0.01,
    )
    assert resultado["delta_pontos"] == pytest.approx(5.0)
    assert resultado["delta_pontos_liquido"] == pytest.approx(-2.0)
    assert resultado["resultado_capital"] == pytest.approx(-2.0)
    assert resultado["capital_apos"] == pytest.approx(9_998.0)


def test_simular_fechamento_reproduz_trade_0_real_do_backtest_historico():
    # Trade #0 real, extraido de `python -m engine.backtest` (Fase 1b, antes
    # desta refatoracao): data_entrada=2018-01-04, compra, preco_entrada=
    # 78647.0, preco_saida=79071.0, tamanho=0.01, capital ANTES do trade =
    # 10000.0 (e o primeiro trade, capital inicial). Valores conhecidos:
    # delta_pontos_liquido=417.0, resultado_capital=0.5302173000877337,
    # capital_apos=10000.530217300087.
    resultado = simular_fechamento(
        preco_entrada=78647.0,
        preco_saida=79071.0,
        direcao=1,  # "comprar"
        custo_pontos=5.0,
        slippage_pontos=2.0,
        capital=10_000.0,
        tamanho_fracao=0.01,
    )
    assert resultado["delta_pontos_liquido"] == pytest.approx(417.0)
    assert resultado["resultado_capital"] == pytest.approx(0.5302173000877337)
    assert resultado["capital_apos"] == pytest.approx(10_000.530217300087)


def test_simular_fechamento_sem_custos_nem_slippage_eh_so_o_delta_bruto():
    resultado = simular_fechamento(
        preco_entrada=50.0,
        preco_saida=55.0,
        direcao=1,
        custo_pontos=0.0,
        slippage_pontos=0.0,
        capital=1_000.0,
        tamanho_fracao=1.0,
    )
    assert resultado["delta_pontos_liquido"] == pytest.approx(5.0)
    # 1000 * 1.0 * (5/50) = 100.0
    assert resultado["resultado_capital"] == pytest.approx(100.0)
    assert resultado["capital_apos"] == pytest.approx(1_100.0)
