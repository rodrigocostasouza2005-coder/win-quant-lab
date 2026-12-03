"""Testes de `engine/observability.py` -- modulo read-only de metricas
operacionais derivadas de eventos/trades/log reais (missao 2026-12-02/03,
"CONCLUIR OBSERVABILIDADE E VALIDAR OPERACAO INTRADAY")."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from engine.observability import (
    ESTADO_FEED_DADOS_ATRASADOS,
    ESTADO_FEED_FONTE_DESCONECTADA,
    ESTADO_FEED_MERCADO_FECHADO,
    ESTADO_FEED_MOTOR_PARADO,
    ESTADO_FEED_PROCESSANDO_NORMALMENTE,
    ESTADO_FEED_SEM_INFORMACAO,
    calcular_resumo_operacional,
    classificar_estado_feed,
)


def _ev(tipo: str, detalhe: str = "", **extra) -> dict:
    return {"timestamp": "2026-12-03T10:00:00+00:00", "tipo": tipo, "detalhe": detalhe, **extra}


class TestResumoOperacionalSemLog:
    def test_sem_sync_log_ticks_ficam_none_nao_zero(self, monkeypatch, tmp_path):
        import engine.observability as obs

        monkeypatch.setattr(obs, "_SYNC_LOG_PATH", tmp_path / "nao_existe.log")
        r = calcular_resumo_operacional(eventos=[], trades=[])
        assert r.ticks_totais is None
        assert r.ticks_com_sucesso is None
        assert r.horario_ultimo_tick is None
        assert any("nao instrumentado" not in o and "indisponiveis" in o for o in r.observacoes)

    def test_sem_eventos_contadores_zerados_nao_none(self):
        r = calcular_resumo_operacional(eventos=[], trades=[])
        assert r.desconexoes_total == 0
        assert r.dados_rejeitados_total == 0
        assert r.sinais_identificados_total == 0
        assert r.trades_simulados_total == 0


class TestDesconexaoVsRejeicao:
    def test_erro_dados_com_marcador_rejeitado_conta_como_dados_rejeitados(self):
        eventos = [_ev("erro_dados", "intraday win (^BVSP): salto implausivel -- dado rejeitado (sanity check...)")]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.dados_rejeitados_total == 1
        assert r.desconexoes_total == 0

    def test_erro_dados_sem_marcador_conta_como_desconexao(self):
        eventos = [_ev("erro_dados", "yfinance nao retornou dados intraday para ticker=^BVSP")]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.desconexoes_total == 1
        assert r.dados_rejeitados_total == 0

    def test_reconexao_contada_apos_erro_seguido_de_evento_normal(self):
        eventos = [
            _ev("erro_dados", "falha de rede"),
            _ev("erro_dados", "falha de rede"),  # 2 erros seguidos nao contam reconexao entre eles
            _ev("atualizacao_mercado", "novo candle WIN intraday em 2026-12-03T10:05:00-03:00"),
        ]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.desconexoes_total == 2
        assert r.reconexoes_total == 1

    def test_sem_evento_apos_erro_nao_conta_reconexao(self):
        eventos = [_ev("erro_dados", "falha de rede")]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.reconexoes_total == 0


class TestSinaisEBloqueios:
    def test_analise_sem_rompimento_nao_conta_como_sinal_identificado(self):
        eventos = [_ev("analise_agente_win", "sem rompimento valido")]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.sinais_identificados_total == 0

    def test_breakout_detectado_conta_como_sinal_identificado(self):
        eventos = [_ev("analise_agente_win", "breakout_alta (filtro de volume DESATIVADO...)")]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.sinais_identificados_total == 1

    def test_decisao_comite_comprar_vender_conta_aprovado_nenhuma_nao_conta(self):
        eventos = [
            _ev("decisao_comite", "acao=comprar"),
            _ev("decisao_comite", "acao=vender"),
            _ev("decisao_comite", "acao=nenhuma"),
        ]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.sinais_aprovados_total == 2

    def test_entrada_bloqueada_conta_e_preserva_motivo_real(self):
        eventos = [
            _ev("entrada_bloqueada", "fonte de dados do WIN e PROXY -- bloqueado por seguranca de dados"),
            _ev("entrada_bloqueada", "fonte de dados do WIN e PROXY -- bloqueado por seguranca de dados"),
            _ev("entrada_bloqueada", "novas entradas pausadas"),
        ]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.sinais_bloqueados_total == 3
        assert r.motivos_bloqueio["fonte de dados do WIN e PROXY -- bloqueado por seguranca de dados"] == 2
        assert r.motivos_bloqueio["novas entradas pausadas"] == 1


class TestCandlesEGaps:
    def test_candles_via_gap_extraido_da_mensagem_real(self):
        eventos = [
            _ev("gap_de_candles_detectado", "102 candles novos desde o ultimo tick (provavel atraso do agendador) -- resto"),
        ]
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.candles_novos_estimados_via_gap == 102
        assert r.gaps_detectados_total == 1

    def test_atualizacao_mercado_incrementa_candles_novos_eventos(self):
        eventos = [_ev("atualizacao_mercado", "novo candle WIN intraday em X")] * 3
        r = calcular_resumo_operacional(eventos=eventos, trades=[])
        assert r.candles_novos_eventos == 3


class TestTradesFechados:
    def test_stop_e_alvo_contados_separadamente(self):
        trades = [
            {"motivo_saida": "stop"},
            {"motivo_saida": "stop"},
            {"motivo_saida": "tempo_maximo"},
        ]
        r = calcular_resumo_operacional(eventos=[], trades=trades)
        assert r.trades_simulados_total == 3
        assert r.stops_executados_total == 2
        assert r.alvos_atingidos_total == 0


class TestClassificarEstadoFeed:
    def test_mercado_fechado_tem_precedencia_sobre_tudo(self):
        agora = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)  # domingo
        estado = classificar_estado_feed(
            ultimo_erro="algum erro", atraso_minutos=999, atraso_alerta=True, sessao_ativa=True, agora=agora
        )
        assert estado == ESTADO_FEED_MERCADO_FECHADO

    def test_sessao_inativa_durante_pregao_e_sem_informacao_nao_normal(self):
        agora = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)  # quinta, horario de pregao BRT
        estado = classificar_estado_feed(
            ultimo_erro=None, atraso_minutos=None, atraso_alerta=False, sessao_ativa=False, agora=agora
        )
        assert estado == ESTADO_FEED_SEM_INFORMACAO

    def test_erro_ativo_classifica_fonte_desconectada(self):
        agora = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
        estado = classificar_estado_feed(
            ultimo_erro="yfinance falhou", atraso_minutos=2, atraso_alerta=False, sessao_ativa=True, agora=agora
        )
        assert estado == ESTADO_FEED_FONTE_DESCONECTADA

    def test_atraso_grande_classifica_motor_parado(self):
        agora = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
        estado = classificar_estado_feed(
            ultimo_erro=None, atraso_minutos=120, atraso_alerta=True, sessao_ativa=True, agora=agora
        )
        assert estado == ESTADO_FEED_MOTOR_PARADO

    def test_atraso_moderado_classifica_dados_atrasados_nao_parado(self):
        agora = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
        # 40min > STALENESS_ALERTA_MINUTOS (35, dispara atraso_alerta=True)
        # mas < limiar_motor_parado_minutos (60, default) -- fica em
        # dados_atrasados, nao escala ainda para motor_parado.
        estado = classificar_estado_feed(
            ultimo_erro=None, atraso_minutos=40, atraso_alerta=True, sessao_ativa=True, agora=agora
        )
        assert estado == ESTADO_FEED_DADOS_ATRASADOS

    def test_sem_atraso_classifica_processando_normalmente(self):
        agora = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
        estado = classificar_estado_feed(
            ultimo_erro=None, atraso_minutos=3, atraso_alerta=False, sessao_ativa=True, agora=agora
        )
        assert estado == ESTADO_FEED_PROCESSANDO_NORMALMENTE

    def test_atraso_none_durante_pregao_e_sem_informacao(self):
        agora = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
        estado = classificar_estado_feed(
            ultimo_erro=None, atraso_minutos=None, atraso_alerta=False, sessao_ativa=True, agora=agora
        )
        assert estado == ESTADO_FEED_SEM_INFORMACAO
