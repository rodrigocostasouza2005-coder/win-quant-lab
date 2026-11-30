"""Testes de `engine/strategy_state.py` com numeros SINTETICOS (nao
depende do backtest real) -- cobre as transicoes de estado isoladamente."""

from __future__ import annotations

from engine.strategy_state import (
    MAX_DRAWDOWN_LIMIAR_VALIDACAO,
    N_MINIMO_BACKTEST,
    N_MINIMO_VALIDACAO,
    PROFIT_FACTOR_MINIMO_VALIDACAO,
    CriteriosEstrategia,
    EstadoEstrategia,
    avaliar_estado,
)


def _criterios_base(**overrides) -> CriteriosEstrategia:
    """Criterios que passariam em TODOS os gates (caso "ideal") -- cada
    teste sobrescreve so o que quer violar."""
    base = dict(
        n_trades=100,
        win_rate=0.60,
        win_rate_ic95=(0.55, 0.65),
        profit_factor=1.8,
        expectancy=1.0,
        max_drawdown=-0.01,
        sharpe=0.8,
        sortino=0.6,
        montecarlo_retorno_p5=0.02,
        oos_degradou=False,
        parametro_robusto=True,
        look_ahead_confirmado_ausente=True,
    )
    base.update(overrides)
    return CriteriosEstrategia(**base)


def test_look_ahead_nao_confirmado_e_sempre_rejected():
    c = _criterios_base(look_ahead_confirmado_ausente=False)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.REJECTED
    assert any("look-ahead" in linha for linha in resultado.justificativa)


def test_poucos_trades_fica_em_research():
    c = _criterios_base(n_trades=N_MINIMO_BACKTEST - 1)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.RESEARCH
    assert resultado.criterios["n_minimo_backtest"] is False


def test_profit_factor_baixo_e_rejected():
    c = _criterios_base(profit_factor=0.9)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.REJECTED


def test_expectancy_negativa_e_rejected_mesmo_com_pf_alto():
    # PF pode ser > 1 com expectancy negativa em casos patologicos de
    # poucos ganhos grandes e muitas perdas pequenas na mesma proporcao --
    # o gate deve capturar os dois sinais, nao so o profit factor.
    c = _criterios_base(profit_factor=1.5, expectancy=-0.1)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.REJECTED


def test_degradacao_out_of_sample_e_rejected():
    c = _criterios_base(oos_degradou=True)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.REJECTED


def test_todos_criterios_de_promocao_passam_fica_em_validation_elegivel():
    c = _criterios_base()
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert all(
        resultado.criterios[k]
        for k in (
            "n_minimo_validacao",
            "profit_factor_com_margem",
            "montecarlo_p5_positivo",
            "max_drawdown_dentro_limite",
            "oos_nao_degradou",
            "parametro_robusto",
        )
    )
    assert any("elegivel para PAPER_TRADING" in linha for linha in resultado.justificativa)


def test_montecarlo_p5_negativo_bloqueia_promocao_mas_nao_e_rejected():
    c = _criterios_base(montecarlo_retorno_p5=-0.001)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["montecarlo_p5_positivo"] is False
    assert any("NAO e REJECTED" in linha for linha in resultado.justificativa)


def test_montecarlo_p5_none_bloqueia_promocao():
    c = _criterios_base(montecarlo_retorno_p5=None)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["montecarlo_p5_positivo"] is False


def test_n_trades_insuficiente_para_validacao_mas_suficiente_para_backtest():
    c = _criterios_base(n_trades=N_MINIMO_VALIDACAO - 1)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["n_minimo_backtest"] is True
    assert resultado.criterios["n_minimo_validacao"] is False


def test_drawdown_pior_que_limiar_bloqueia_promocao():
    c = _criterios_base(max_drawdown=MAX_DRAWDOWN_LIMIAR_VALIDACAO - 0.01)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["max_drawdown_dentro_limite"] is False


def test_parametro_nao_robusto_bloqueia_promocao():
    c = _criterios_base(parametro_robusto=False)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["parametro_robusto"] is False


def test_win_rate_ic95_incluindo_50pct_nao_bloqueia_promocao_isoladamente():
    # Win rate fraco e so um alerta documentado, nao um gate por si so --
    # com todo o resto favoravel, a estrategia ainda fica elegivel.
    c = _criterios_base(win_rate=0.52, win_rate_ic95=(0.45, 0.60))
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["win_rate_ic95_exclui_50pct"] is False
    assert any("elegivel para PAPER_TRADING" in linha for linha in resultado.justificativa)


def test_profit_factor_margem_insuficiente_bloqueia_promocao():
    c = _criterios_base(profit_factor=PROFIT_FACTOR_MINIMO_VALIDACAO - 0.01)
    resultado = avaliar_estado(c)
    assert resultado.estado == EstadoEstrategia.VALIDATION
    assert resultado.criterios["profit_factor_com_margem"] is False
