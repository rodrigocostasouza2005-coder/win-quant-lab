"""Testes de `engine/market_calendar.py` -- horarios fixos, sem depender
do relogio real da maquina (sempre passa `agora` explicito)."""

from __future__ import annotations

from datetime import datetime

from engine.market_calendar import FUSO_B3, mercado_aberto_agora, status_mercado


def _dt(ano, mes, dia, hora, minuto):
    return datetime(ano, mes, dia, hora, minuto, tzinfo=FUSO_B3)


def test_segunda_dentro_do_horario_esta_aberto():
    # 2026-11-30 e segunda-feira
    assert mercado_aberto_agora(_dt(2026, 11, 30, 11, 0)) is True


def test_sabado_esta_fechado():
    assert mercado_aberto_agora(_dt(2026, 11, 28, 11, 0)) is False


def test_domingo_esta_fechado():
    assert mercado_aberto_agora(_dt(2026, 11, 29, 11, 0)) is False


def test_antes_da_abertura_esta_fechado():
    assert mercado_aberto_agora(_dt(2026, 11, 30, 9, 59)) is False


def test_exatamente_na_abertura_esta_aberto():
    assert mercado_aberto_agora(_dt(2026, 11, 30, 10, 0)) is True


def test_exatamente_no_fechamento_esta_fechado():
    assert mercado_aberto_agora(_dt(2026, 11, 30, 17, 0)) is False


def test_um_minuto_antes_do_fechamento_esta_aberto():
    assert mercado_aberto_agora(_dt(2026, 11, 30, 16, 59)) is True


def test_status_mercado_traz_motivo_legivel():
    status = status_mercado(_dt(2026, 11, 28, 11, 0))
    assert status.aberto is False
    assert "fim de semana" in status.motivo
