"""Testes de `engine/portfolio_manager.py` (Fase 5) -- cenarios SINTETICOS
(nenhum bot real hoje esta em PAPER_TRADING/APPROVED, ver
docs/fase5_portfolio_manager_2026-11-29.md) + integracao com o estado
real do breakout (VALIDATION -- deve receber ZERO alocacao)."""

from __future__ import annotations

import pandas as pd
import pytest

from engine.portfolio_manager import (
    EXPOSICAO_AGREGADA_MAXIMA_PADRAO,
    FRACAO_MAXIMA_POR_BOT_PADRAO,
    Bot,
    alocar_capital,
    calcular_correlacoes,
)
from engine.strategy_state import EstadoEstrategia


def test_bot_elegivel_so_em_paper_trading_ou_approved():
    assert Bot("a", "fam", EstadoEstrategia.PAPER_TRADING).elegivel is True
    assert Bot("b", "fam", EstadoEstrategia.APPROVED).elegivel is True
    for estado in (
        EstadoEstrategia.RESEARCH,
        EstadoEstrategia.BACKTEST,
        EstadoEstrategia.VALIDATION,
        EstadoEstrategia.REJECTED,
        EstadoEstrategia.QUARANTINED,
    ):
        assert Bot("x", "fam", estado).elegivel is False, estado


def test_nenhum_bot_elegivel_aloca_100pct_em_caixa():
    bots = [Bot("breakout", "breakout_false_breakout", EstadoEstrategia.VALIDATION)]
    decisao = alocar_capital(bots)
    assert decisao.fracao_por_bot == {}
    assert decisao.fracao_caixa == 1.0
    assert any("NAO e uma falha" in linha or "comportamento CORRETO" in linha for linha in decisao.justificativa)


def test_breakout_real_hoje_recebe_zero_alocacao():
    # Integracao com o estado REAL do projeto apos a Fase 3: breakout
    # ficou em VALIDATION, nao PAPER_TRADING -- Portfolio Manager deve
    # recusar alocar capital, provando o gate de seguranca.
    bots = [Bot("breakout", "breakout_false_breakout", EstadoEstrategia.VALIDATION)]
    decisao = alocar_capital(bots)
    assert decisao.fracao_por_bot.get("breakout", 0.0) == 0.0
    assert decisao.fracao_caixa == 1.0


def test_1_bot_elegivel_e_limitado_pelo_menor_dos_2_limites_de_concentracao():
    # Com so 1 bot elegivel, o limite de concentracao POR BOT (50% default)
    # e mais restritivo que o de exposicao agregada (80% default) -- o
    # menor dos dois vence, exatamente o comportamento de seguranca esperado.
    bots = [Bot("a", "fam_a", EstadoEstrategia.PAPER_TRADING)]
    decisao = alocar_capital(bots)
    assert decisao.fracao_por_bot["a"] == pytest.approx(FRACAO_MAXIMA_POR_BOT_PADRAO)
    assert decisao.fracao_por_bot["a"] < EXPOSICAO_AGREGADA_MAXIMA_PADRAO
    assert decisao.fracao_caixa == pytest.approx(1.0 - FRACAO_MAXIMA_POR_BOT_PADRAO)


def test_2_bots_elegiveis_dividem_igualmente_sem_correlacao():
    bots = [
        Bot("a", "fam_a", EstadoEstrategia.PAPER_TRADING),
        Bot("b", "fam_b", EstadoEstrategia.APPROVED),
    ]
    decisao = alocar_capital(bots)
    assert decisao.fracao_por_bot["a"] == pytest.approx(decisao.fracao_por_bot["b"])
    assert sum(decisao.fracao_por_bot.values()) <= EXPOSICAO_AGREGADA_MAXIMA_PADRAO + 1e-9


def test_concentracao_maxima_por_bot_respeitada_mesmo_com_poucos_elegiveis():
    bots = [Bot("a", "fam_a", EstadoEstrategia.PAPER_TRADING)]
    decisao = alocar_capital(bots, fracao_maxima_por_bot=0.3, exposicao_agregada_maxima=0.9)
    assert decisao.fracao_por_bot["a"] == pytest.approx(0.3)


def test_correlacao_alta_entre_2_bots_reduz_alocacao_combinada():
    retorno_a = pd.Series([1.0, -1.0, 2.0, -2.0, 3.0, -3.0, 4.0, -4.0])
    retorno_b = retorno_a.copy()  # correlacao = 1.0 (identica)
    bots = [
        Bot("a", "fam_a", EstadoEstrategia.PAPER_TRADING, retornos_por_trade=retorno_a),
        Bot("b", "fam_b", EstadoEstrategia.APPROVED, retornos_por_trade=retorno_b),
    ]
    decisao_correlacionada = alocar_capital(bots)

    retorno_c = pd.Series([1.0, 1.0, -1.0, -1.0, 1.0, 1.0, -1.0, -1.0])
    retorno_d = pd.Series([-1.0, 1.0, 1.0, -1.0, -1.0, 1.0, 1.0, -1.0])
    bots_sem_correlacao = [
        Bot("c", "fam_c", EstadoEstrategia.PAPER_TRADING, retornos_por_trade=retorno_c),
        Bot("d", "fam_d", EstadoEstrategia.APPROVED, retornos_por_trade=retorno_d),
    ]
    decisao_sem_correlacao = alocar_capital(bots_sem_correlacao)

    assert decisao_correlacionada.correlacoes_altas_detectadas != []
    assert sum(decisao_correlacionada.fracao_por_bot.values()) < sum(decisao_sem_correlacao.fracao_por_bot.values())


def test_calcular_correlacoes_com_menos_de_2_bots_com_retorno_retorna_vazio():
    bots = [Bot("a", "fam_a", EstadoEstrategia.PAPER_TRADING, retornos_por_trade=pd.Series([1.0, 2.0]))]
    assert calcular_correlacoes(bots).empty


def test_exposicao_agregada_nunca_supera_o_limite_configurado():
    bots = [
        Bot("a", "fam_a", EstadoEstrategia.PAPER_TRADING),
        Bot("b", "fam_b", EstadoEstrategia.APPROVED),
        Bot("c", "fam_c", EstadoEstrategia.PAPER_TRADING),
    ]
    decisao = alocar_capital(bots, exposicao_agregada_maxima=0.6)
    assert sum(decisao.fracao_por_bot.values()) <= 0.6 + 1e-9
