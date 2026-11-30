"""Testes de `engine/paper_trading_analytics.py` -- trades sinteticos
(dicts), nunca chama `ler_trades()` real (sempre passa `trades=` explicito)."""

from __future__ import annotations

from engine.paper_trading_analytics import (
    N_MINIMO_GRUPO_CONFIAVEL,
    resumo_completo,
    resumo_por_campo,
    resumo_por_horario,
)


def _trade(resultado, estrategia="breakout_false_breakout_intraday", agente="WinAgent", direcao="compra", hora="10"):
    return {
        "resultado_capital": resultado,
        "estrategia": estrategia,
        "agente_origem": agente,
        "direcao": direcao,
        "data_entrada": f"2026-11-30T{hora}:05:00-03:00",
    }


def test_resumo_vazio_sem_trades():
    resultado = resumo_completo(trades=[])
    assert resultado["n_trades_total"] == 0
    assert "mensagem" in resultado


def test_resumo_por_campo_quebra_por_direcao():
    trades = [_trade(1.0, direcao="compra"), _trade(-0.5, direcao="compra"), _trade(2.0, direcao="venda")]
    resultado = resumo_por_campo(trades, "direcao")
    assert resultado["compra"]["n_trades"] == 2
    assert resultado["venda"]["n_trades"] == 1
    assert resultado["venda"]["resultado_total"] == 2.0


def test_resumo_por_campo_vazio_sem_trades():
    assert resumo_por_campo([], "direcao") == {}


def test_resumo_por_campo_sem_o_campo_retorna_vazio():
    trades = [{"resultado_capital": 1.0}]
    assert resumo_por_campo(trades, "estrategia") == {}


def test_amostra_insuficiente_marcada_corretamente():
    trades = [_trade(1.0) for _ in range(N_MINIMO_GRUPO_CONFIAVEL - 1)]
    resultado = resumo_por_campo(trades, "estrategia")
    assert resultado["breakout_false_breakout_intraday"]["amostra_insuficiente"] is True


def test_amostra_suficiente_nao_marcada():
    trades = [_trade(1.0) for _ in range(N_MINIMO_GRUPO_CONFIAVEL)]
    resultado = resumo_por_campo(trades, "estrategia")
    assert resultado["breakout_false_breakout_intraday"]["amostra_insuficiente"] is False


def test_resumo_por_horario_agrupa_corretamente():
    trades = [_trade(1.0, hora="10"), _trade(-1.0, hora="10"), _trade(2.0, hora="14")]
    resultado = resumo_por_horario(trades)
    assert resultado["10h"]["n_trades"] == 2
    assert resultado["14h"]["n_trades"] == 1


def test_resumo_por_horario_vazio_sem_trades():
    assert resumo_por_horario([]) == {}


def test_resumo_completo_agrega_todas_as_quebras():
    trades = [
        _trade(1.0, estrategia="breakout", direcao="compra", hora="10"),
        _trade(-0.5, estrategia="breakout", direcao="venda", hora="11"),
        _trade(2.0, estrategia="momentum", direcao="compra", hora="10"),
    ]
    resultado = resumo_completo(trades=trades)
    assert resultado["n_trades_total"] == 3
    assert resultado["geral"]["n_trades"] == 3
    assert set(resultado["por_estrategia"].keys()) == {"breakout", "momentum"}
    assert set(resultado["por_direcao"].keys()) == {"compra", "venda"}
    assert set(resultado["por_horario"].keys()) == {"10h", "11h"}


def test_nenhum_resumo_calcula_sharpe():
    # Decisao deliberada (ver docstring do modulo) -- nunca deve
    # aparecer "sharpe" em nenhuma quebra por subgrupo.
    trades = [_trade(1.0) for _ in range(5)]
    resultado = resumo_completo(trades=trades)
    assert "sharpe" not in resultado["geral"]
    for grupo in resultado["por_estrategia"].values():
        assert "sharpe" not in grupo
