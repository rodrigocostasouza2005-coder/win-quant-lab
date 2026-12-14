"""Testes de `engine/paper_trading_engine.py` -- isola TODOS os
caminhos de persistencia via monkeypatch (mesmo padrao de
`tests/test_research_memory.py`/`tests/test_scheduler.py`), nunca toca
em arquivos reais. Fonte intraday e loader diario SEMPRE injetados --
nenhum teste chama rede/yfinance de verdade."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

import engine.paper_trading_engine as ptem
from engine.data_provenance import DataStatus, QuoteProvenance
from engine.market_calendar import FUSO_B3


def _isolar(tmp_path, monkeypatch):
    monkeypatch.setattr(ptem, "_PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(ptem, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(ptem, "TRADES_LOG_PATH", tmp_path / "trades.jsonl")
    monkeypatch.setattr(ptem, "EVENTS_LOG_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(ptem, "LOCK_PATH", tmp_path / "lock.flag")
    monkeypatch.setattr(ptem, "KILL_SWITCH_PATH", tmp_path / "kill_switch.flag")


class FonteIntradayFake:
    """Fonte intraday controlavel pelo teste -- `set_df` troca o
    DataFrame retornado pela PROXIMA chamada de `load_intraday`,
    simulando "chegou um candle novo" entre ticks."""

    def __init__(self, df: pd.DataFrame):
        self._df = df

    def set_df(self, df: pd.DataFrame) -> None:
        self._df = df

    def load_intraday(self, nome, ticker, interval=None, periodo=None) -> pd.DataFrame:
        return self._df


def _barras_quietas(n: int, preco_base: float = 100.0, inicio: str = "2026-11-30 10:00") -> pd.DataFrame:
    """N barras de 5min, OHLC estavel em `preco_base`, Volume=0 (realidade
    empirica do proxy ^BVSP intraday -- ver auditoria)."""
    datas = pd.date_range(inicio, periods=n, freq="5min", tz=FUSO_B3)
    precos = np.full(n, preco_base)
    return pd.DataFrame(
        {"Open": precos, "High": precos + 0.5, "Low": precos - 0.5, "Close": precos, "Volume": [0.0] * n},
        index=datas,
    )


def _concat_barra(df: pd.DataFrame, close: float, high: float | None = None, low: float | None = None) -> pd.DataFrame:
    """Adiciona 1 barra nova ao final de `df`, 5 minutos depois da ultima."""
    nova_data = df.index[-1] + pd.Timedelta(minutes=5)
    high = high if high is not None else close + 0.5
    low = low if low is not None else close - 0.5
    nova_linha = pd.DataFrame(
        {"Open": [close], "High": [high], "Low": [low], "Close": [close], "Volume": [0.0]},
        index=[nova_data],
    )
    return pd.concat([df, nova_linha])


def _daily_loader_fake():
    """5 mercados globais DIARIOS com historico suficiente (MarketAgent
    exige >= SMA_LENTA+1=51 barras) -- serie estavel, sem tendencia
    forte, pra manter o contexto NEUTRO e nao interferir no teste do
    sinal WIN."""
    def _df(seed):
        rng = np.random.default_rng(seed)
        n = 260
        retornos = rng.normal(0, 0.001, n)
        precos = 100 * np.cumprod(1 + retornos)
        datas = pd.date_range("2025-01-01", periods=n, freq="B")
        return pd.DataFrame(
            {"Open": precos, "High": precos * 1.001, "Low": precos * 0.999, "Close": precos, "Volume": [1_000_000.0] * n},
            index=datas,
        )

    return {
        "sp500": _df(1), "nasdaq": _df(2), "bitcoin": _df(3), "ouro": _df(4), "petroleo": _df(5),
    }


def _agora_mercado_aberto() -> datetime:
    return datetime(2026, 11, 30, 10, 30, tzinfo=FUSO_B3)  # segunda, dentro do horario


def _iniciar(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    ptem.iniciar_sessao()


def _provenancia_real() -> QuoteProvenance:
    """Provenance REAL -- usada via monkeypatch nos testes que simulam
    "fonte de dados confiavel", sem depender do estado real do projeto
    (que hoje e sempre PROXY -- ver tests/test_data_provenance.py e o
    gate em `engine.paper_trading_engine.tick`)."""
    agora = datetime.now(timezone.utc)
    return QuoteProvenance(
        ativo="WIN", bolsa="B3", tipo="futuro", contrato=None, vencimento=None,
        fonte="fonte real simulada para teste", timestamp_cotacao=agora,
        timestamp_ingestao=agora, timeframe="5m", status=DataStatus.REAL,
    )


def _destravar_fonte_de_dados(monkeypatch) -> None:
    monkeypatch.setattr(ptem, "classificar_fonte_win_atual", _provenancia_real)


# --- Sessao / controle basico ---


def test_tick_sem_sessao_ativa_nao_faz_nada(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=FonteIntradayFake(_barras_quietas(25)), pular_lock=True)
    assert resultado["status"] == "sessao_parada"


def test_iniciar_sessao_cria_sessao_id_novo(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    estado = ptem.iniciar_sessao()
    assert estado.sessao_ativa is True
    assert estado.sessao_id is not None


def test_tick_fora_do_horario_de_pregao_nao_processa_pipeline(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    agora_fechado = datetime(2026, 11, 30, 20, 0, tzinfo=FUSO_B3)
    resultado = ptem.tick(agora=agora_fechado, intraday_source=FonteIntradayFake(_barras_quietas(25)), pular_lock=True)
    assert resultado["status"] == "mercado_fechado"


def test_tick_com_falha_na_fonte_de_dados_nao_quebra_e_marca_erro(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)

    class FonteQuebrada:
        def load_intraday(self, *a, **k):
            raise RuntimeError("falha simulada de rede")

    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=FonteQuebrada(), pular_lock=True)
    assert resultado["status"] == "erro_dados"
    estado = ptem._ler_estado()
    assert estado.status_exibicao() == "ERROR"


def test_candle_duplicado_nao_reprocessa_pipeline(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(25)
    fonte = FonteIntradayFake(df)

    r1 = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    assert r1["candle_novo"] is True

    r2 = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    assert r2["candle_novo"] is False


# --- Abertura de posicao: LONG e SHORT ---


def test_abre_posicao_long_em_rompimento_de_alta(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    _destravar_fonte_de_dados(monkeypatch)
    df = _barras_quietas(25)
    df = _concat_barra(df, close=110.0, high=110.5, low=109.5)  # rompe a maxima das 20 anteriores (~100.5)
    fonte = FonteIntradayFake(df)

    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    assert resultado["posicao_aberta"] is True

    estado = ptem._ler_estado()
    assert estado.posicao_aberta["direcao"] == "compra"
    assert estado.posicao_aberta["preco_entrada"] == 110.0


def test_abre_posicao_short_em_rompimento_de_baixa(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    _destravar_fonte_de_dados(monkeypatch)
    df = _barras_quietas(25)
    df = _concat_barra(df, close=90.0, high=90.5, low=89.5)  # rompe a minima das 20 anteriores (~99.5)
    fonte = FonteIntradayFake(df)

    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    assert resultado["posicao_aberta"] is True

    estado = ptem._ler_estado()
    assert estado.posicao_aberta["direcao"] == "venda"


def test_sinal_gerado_documenta_volume_desativado(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(25)
    df = _concat_barra(df, close=110.0, high=110.5, low=109.5)
    fonte = FonteIntradayFake(df)

    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    eventos = ptem.ler_eventos()
    analise = [e for e in eventos if e["tipo"] == "analise_agente_win"]
    assert len(analise) == 1
    assert "DESATIVADO" in analise[0]["detalhe"]


# --- Proveniencia de dados (missao 2026-11-30, gate removido 2026-12-14) ---


def test_entrada_executada_mesmo_com_fonte_proxy(tmp_path, monkeypatch):
    # NAO chama _destravar_fonte_de_dados -- usa o
    # classificar_fonte_win_atual() REAL do projeto, que hoje SEMPRE
    # retorna PROXY (ver tests/test_data_provenance.py). Ate 2026-12-14
    # isso bloqueava a entrada; Rodrigo decidiu reverter o bloqueio (ver
    # docs/decisao_reverter_bloqueio_proxy_2026-12-14.md) -- a entrada
    # agora e executada, mas o status PROXY continua registrado no evento
    # e na posicao, pra nao virar algo implicito.
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(25)
    df = _concat_barra(df, close=110.0, high=110.5, low=109.5)  # mesmo setup de test_abre_posicao_long_em_rompimento_de_alta
    fonte = FonteIntradayFake(df)

    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["posicao_aberta"] is True
    estado = ptem._ler_estado()
    assert estado.posicao_aberta is not None
    assert estado.posicao_aberta["fonte_dados_provenancia"] == "PROXY"

    eventos = ptem.ler_eventos()
    assert not any(e["tipo"] == "entrada_bloqueada" for e in eventos)
    executadas = [e for e in eventos if e["tipo"] == "entrada_executada"]
    assert len(executadas) == 1
    assert "PROXY" in executadas[0]["detalhe"]


def test_entrada_permitida_quando_fonte_de_dados_e_real(tmp_path, monkeypatch):
    # Com fonte REAL (monkeypatch), a entrada tambem e executada -- status
    # da fonte nunca bloqueia abertura, so fica registrado na posicao.
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    estado = ptem._ler_estado()
    assert estado.posicao_aberta is not None
    assert estado.posicao_aberta["fonte_dados_provenancia"] == "REAL"


def test_provenancia_de_fonte_nao_afeta_gestao_de_posicao_ja_aberta(tmp_path, monkeypatch):
    # Posicao aberta com fonte REAL; depois a fonte "piora" para PROXY
    # (volta ao classificar_fonte_win_atual REAL do projeto, que sempre
    # retorna PROXY) -- stop continua sendo avaliado normalmente, a
    # proveniencia nunca afetou a gestao de posicao ja aberta (so o
    # registro de entradas novas). NAO usa monkeypatch.undo() (desfaria
    # tambem o isolamento de arquivos de _isolar, arriscando ler/escrever
    # em dado real) -- so repatcheia a funcao especifica.
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    from engine.data_provenance import classificar_fonte_win_atual as _classificar_fonte_real
    monkeypatch.setattr(ptem, "classificar_fonte_win_atual", _classificar_fonte_real)

    estado = ptem._ler_estado()
    nivel_stop = estado.posicao_aberta["nivel_stop_atual"]
    df = _concat_barra(df, close=nivel_stop - 1, high=nivel_stop + 0.1, low=nivel_stop - 2)
    fonte.set_df(df)
    resultado = ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["posicao_aberta"] is False  # fechou por stop normalmente, gate nao bloqueou a GESTAO
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "stop"


# --- Gestao de posicao aberta: stop, tempo maximo, P&L ---


def _abrir_posicao_long(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    _destravar_fonte_de_dados(monkeypatch)
    df = _barras_quietas(25)
    df = _concat_barra(df, close=110.0, high=110.5, low=109.5)
    fonte = FonteIntradayFake(df)
    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    return fonte, df


def test_posicao_fecha_por_stop(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    estado = ptem._ler_estado()
    nivel_stop = estado.posicao_aberta["nivel_stop_atual"]

    df = _concat_barra(df, close=nivel_stop - 1, high=nivel_stop + 0.1, low=nivel_stop - 2)  # toca o stop
    fonte.set_df(df)
    resultado = ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["posicao_aberta"] is False
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "stop"


def test_gap_multiplo_com_stop_em_barra_antiga_fecha_na_barra_correta(tmp_path, monkeypatch):
    """Regressao do incidente real de 2026-12-01 (teste C do pedido de
    fechamento de incidente): quando varias barras chegam de uma vez
    (gap do agendador) e o STOP foi tocado numa barra ANTIGA do lote
    (nao a mais recente), o motor deve fechar a posicao no preco/
    timestamp dessa barra antiga -- nunca no preco mais recente, mesmo
    que o preco tenha se recuperado depois. Isso e exatamente o que
    aconteceu de verdade: posicao aberta 2026-11-30 15:20, stop tocado
    as 15:30 (10min depois), mas o motor so conseguiu reprocessar as
    14:14 UTC do dia seguinte -- e fechou corretamente na barra das
    15:30, nao na mais recente."""
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    estado = ptem._ler_estado()
    nivel_stop = estado.posicao_aberta["nivel_stop_atual"]

    # Barra antiga (a 2a do lote) toca o stop; as barras seguintes do
    # MESMO lote recuperam bem acima do stop -- simula exatamente o
    # cenario real (preco voltou pra ~178k enquanto o stop era ~177.9k).
    barra_do_stop = df.index[-1] + pd.Timedelta(minutes=5)
    df = _concat_barra(df, close=nivel_stop - 1, high=nivel_stop + 0.1, low=nivel_stop - 2)
    df = _concat_barra(df, close=nivel_stop + 50, high=nivel_stop + 60, low=nivel_stop + 40)
    df = _concat_barra(df, close=nivel_stop + 100, high=nivel_stop + 110, low=nivel_stop + 90)
    fonte.set_df(df)

    # tick so roda bem depois (simula o atraso real -- varios ciclos de
    # agendador perdidos de uma vez, como no incidente), mas ainda
    # dentro do pregao (10:00-17:00, ver engine/market_calendar.py) --
    # senao o tick retorna cedo por mercado fechado, sem processar nada.
    resultado = ptem.tick(
        agora=_agora_mercado_aberto() + timedelta(hours=3),
        intraday_source=fonte,
        daily_loader=_daily_loader_fake,
        pular_lock=True,
    )

    assert resultado["posicao_aberta"] is False
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "stop"
    # fechou na barra ONDE o stop foi tocado, nao na ultima barra do lote
    assert trades[0]["data_saida"] == barra_do_stop.isoformat()
    assert trades[0]["preco_saida"] == pytest.approx(nivel_stop)
    # nao abriu nenhuma posicao fantasma nem reagiu as barras seguintes
    # (que estariam bem acima do stop, sem motivo pra nenhuma acao)
    estado_final = ptem._ler_estado()
    assert estado_final.posicao_aberta is None


def test_posicao_fecha_por_tempo_maximo(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)

    agora = _agora_mercado_aberto()
    # avanca MAX_BARRAS_HOLDING_INTRADAY candles sem tocar o stop
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        resultado = ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["posicao_aberta"] is False
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "tempo_maximo"


def test_pnl_nao_realizado_atualiza_a_cada_tick_sem_fechar(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    df = _concat_barra(df, close=112.0, high=112.3, low=111.8)
    fonte.set_df(df)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    estado = ptem._ler_estado()
    assert estado.posicao_aberta is not None
    assert estado.posicao_aberta["pnl_nao_realizado"] > 0  # LONG com preco subindo


def test_trade_fechado_registra_custo_e_slippage(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trade = ptem.ler_trades()[0]
    assert trade["custos"] == ptem.CUSTO_FIXO_PONTOS
    assert trade["slippage_pontos"] == ptem.SLIPPAGE_PONTOS


# --- Nao duplica entrada / limite de exposicao ---


def test_nao_abre_segunda_posicao_enquanto_a_primeira_esta_aberta(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    df = _concat_barra(df, close=130.0, high=130.5, low=129.5)  # outro rompimento de alta
    fonte.set_df(df)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    estado = ptem._ler_estado()
    assert estado.posicao_aberta["preco_entrada"] == 110.0  # ainda a primeira, nao trocou


def test_cooldown_bloqueia_reentrada_no_mesmo_candle_do_fechamento(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    estado = ptem._ler_estado()
    nivel_stop = estado.posicao_aberta["nivel_stop_atual"]
    # mesma barra fecha por stop E teria sinal de rompimento de baixa logo depois -- cooldown deve bloquear
    df = _concat_barra(df, close=nivel_stop - 1, high=nivel_stop + 0.1, low=nivel_stop - 20)
    fonte.set_df(df)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    estado = ptem._ler_estado()
    assert estado.posicao_aberta is None
    assert estado.barras_cooldown_restantes >= 1


# --- Pausar / retomar / encerrar sessao ---


def test_pausar_novas_entradas_nao_abre_posicao_mas_nao_afeta_sessao(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    ptem.pausar_novas_entradas()
    df = _barras_quietas(25)
    df = _concat_barra(df, close=110.0, high=110.5, low=109.5)
    fonte = FonteIntradayFake(df)

    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    assert resultado["posicao_aberta"] is False
    estado = ptem._ler_estado()
    assert estado.status_exibicao() == "PAUSED"


def test_pausar_nao_interrompe_gestao_de_posicao_ja_aberta(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    ptem.pausar_novas_entradas()

    estado = ptem._ler_estado()
    nivel_stop = estado.posicao_aberta["nivel_stop_atual"]
    df = _concat_barra(df, close=nivel_stop - 1, high=nivel_stop + 0.1, low=nivel_stop - 2)
    fonte.set_df(df)
    resultado = ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["posicao_aberta"] is False  # stop continuou sendo avaliado e fechou normalmente


def test_retomar_novas_entradas_remove_pausa_de_fato(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    ptem.pausar_novas_entradas()
    assert ptem._ler_estado().status_exibicao() == "PAUSED"
    ptem.retomar_novas_entradas()
    assert ptem._ler_estado().status_exibicao() == "RUNNING"


def test_encerrar_sessao_fecha_posicao_aberta_explicitamente(tmp_path, monkeypatch):
    _abrir_posicao_long(tmp_path, monkeypatch)
    estado = ptem.encerrar_sessao(preco_fechamento=115.0)

    assert estado.sessao_ativa is False
    assert estado.posicao_aberta is None
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "encerramento_manual_sessao"
    assert trades[0]["preco_saida"] == 115.0


def test_encerrar_sessao_sem_posicao_aberta_apenas_para(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    estado = ptem.encerrar_sessao()
    assert estado.sessao_ativa is False
    assert ptem.ler_trades() == []


def test_fechamento_automatico_no_fim_do_pregao(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora_apos_fechamento = datetime(2026, 11, 30, 17, 1, tzinfo=FUSO_B3)
    resultado = ptem.tick(agora=agora_apos_fechamento, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["status"] == "mercado_fechado"
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "fechamento_pregao"


# --- Recuperacao apos reinicio / idempotencia ---


def test_estado_sobrevive_a_recarregar_do_disco(tmp_path, monkeypatch):
    _abrir_posicao_long(tmp_path, monkeypatch)
    # Simula "reinicio do motor": nenhum estado em memoria, so o que
    # esta persistido em disco.
    estado_recarregado = ptem._ler_estado()
    assert estado_recarregado.posicao_aberta is not None
    assert estado_recarregado.posicao_aberta["direcao"] == "compra"


def test_lock_bloqueia_execucao_concorrente(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    assert ptem._lock_adquirir() is True
    assert ptem._lock_adquirir() is False  # segundo "processo" nao consegue
    ptem._lock_liberar()
    assert ptem._lock_adquirir() is True


def test_lock_obsoleto_e_sobrescrito(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    import json

    antigo = datetime.now(timezone.utc) - timedelta(seconds=ptem.LOCK_STALE_APOS_SEGUNDOS + 10)
    ptem.LOCK_PATH.write_text(json.dumps({"pid": 99999, "adquirido_em": antigo.isoformat()}), encoding="utf-8")
    assert ptem._lock_adquirir() is True


def test_tick_pula_execucao_quando_lock_esta_ativo(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    ptem._lock_adquirir()
    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=FonteIntradayFake(_barras_quietas(25)))
    assert resultado["status"] == "skipped_lock"
    ptem._lock_liberar()


# --- Kill switch (missao autonoma 2026-11-30, auditoria Fase 2) ---


def test_kill_switch_ativa_e_desativa(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    assert ptem.esta_kill_switch_ativo() is False
    ptem.ativar_kill_switch("teste")
    assert ptem.esta_kill_switch_ativo() is True
    ptem.desativar_kill_switch()
    assert ptem.esta_kill_switch_ativo() is False


def test_tick_com_kill_switch_ativo_sem_posicao_apenas_para_sessao(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    ptem.ativar_kill_switch("parada de emergencia")
    resultado = ptem.tick(agora=_agora_mercado_aberto(), intraday_source=FonteIntradayFake(_barras_quietas(25)), pular_lock=True)
    assert resultado["status"] == "kill_switch_acionado"
    estado = ptem._ler_estado()
    assert estado.sessao_ativa is False


def test_kill_switch_fecha_posicao_aberta_nunca_abandona(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    ptem.ativar_kill_switch("parada de emergencia")
    df = _concat_barra(df, close=112.0, high=112.3, low=111.8)
    fonte.set_df(df)

    resultado = ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    assert resultado["status"] == "kill_switch_acionado"
    estado = ptem._ler_estado()
    assert estado.posicao_aberta is None
    assert estado.sessao_ativa is False
    trades = ptem.ler_trades()
    assert len(trades) == 1
    assert trades[0]["motivo_saida"] == "kill_switch_acionado"
    assert trades[0]["preco_saida"] == 112.0


def test_kill_switch_usa_preco_conhecido_se_fonte_falhar(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    # marca a mercado 1x com sucesso antes do kill switch
    df = _concat_barra(df, close=113.0)
    fonte.set_df(df)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    ptem.ativar_kill_switch("teste")

    class FonteQuebrada:
        def load_intraday(self, *a, **k):
            raise RuntimeError("falha simulada")

    resultado = ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=10), intraday_source=FonteQuebrada(), pular_lock=True)
    assert resultado["status"] == "kill_switch_acionado"
    trades = ptem.ler_trades()
    assert trades[0]["preco_saida"] == 113.0  # ultimo preco_atual conhecido, nao bloqueou o encerramento


# --- Health check ---


def test_health_check_sem_sessao_ativa(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    resumo = ptem.health_check(agora=_agora_mercado_aberto())
    assert resumo["status_exibicao"] == "STOPPED"
    assert resumo["kill_switch_ativo"] is False
    assert resumo["atraso_minutos_desde_ultimo_candle"] is None


def test_health_check_detecta_atraso_apos_candle_processado(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    # usa o timestamp REAL do ultimo candle persistido (nao `agora` do
    # tick, que so controla o status do mercado -- os dois podem
    # divergir, ver fixture `_barras_quietas`/`_concat_barra`).
    ultimo_candle = datetime.fromisoformat(ptem._ler_estado().ultimo_candle_processado)
    agora_check = ultimo_candle + timedelta(minutes=ptem.STALENESS_ALERTA_MINUTOS + 10)

    resumo = ptem.health_check(agora=agora_check)
    assert resumo["atraso_minutos_desde_ultimo_candle"] > ptem.STALENESS_ALERTA_MINUTOS
    assert resumo["atraso_alerta"] is True


def test_health_check_sem_atraso_logo_apos_tick(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    ultimo_candle = datetime.fromisoformat(ptem._ler_estado().ultimo_candle_processado)
    resumo = ptem.health_check(agora=ultimo_candle + timedelta(minutes=1))
    assert resumo["atraso_alerta"] is False


def test_health_check_reflete_kill_switch_ativo(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    ptem.ativar_kill_switch("teste")
    resumo = ptem.health_check()
    assert resumo["kill_switch_ativo"] is True


# --- Gap de candles (observabilidade) ---


def test_gap_de_multiplos_candles_e_registrado_no_feed(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(25)
    fonte = FonteIntradayFake(df)
    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    # simula 3 candles novos de uma vez (ex: agendador atrasou)
    for _ in range(3):
        df = _concat_barra(df, close=100.0, high=100.3, low=99.8)
    fonte.set_df(df)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=20), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    eventos = ptem.ler_eventos()
    assert any(e["tipo"] == "gap_de_candles_detectado" for e in eventos)


def test_sem_gap_quando_candles_sao_sequenciais(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(25)
    fonte = FonteIntradayFake(df)
    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    df = _concat_barra(df, close=100.0)
    fonte.set_df(df)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    eventos = ptem.ler_eventos()
    assert not any(e["tipo"] == "gap_de_candles_detectado" for e in eventos)


# --- Integridade do registro de trade (bug real encontrado no 1o trade real, 2026-11-30) ---


def test_trade_fechado_grava_tamanho_fracao_capital(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trade = ptem.ler_trades()[0]
    assert "tamanho_fracao_capital" in trade
    assert trade["tamanho_fracao_capital"] > 0


def test_trade_fechado_grava_data_entrada_com_timestamp_completo(tmp_path, monkeypatch):
    # Bug real: o registro de trade usava a DATA truncada
    # (PosicaoAberta.data_entrada), nao o timestamp completo -- quebrava
    # a quebra "por horario" do analytics (sempre "desconhecida").
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trade = ptem.ler_trades()[0]
    assert "T" in trade["data_entrada"]  # timestamp completo, nao so "AAAA-MM-DD"


def test_trade_fechado_e_verificavel_pela_ferramenta_de_integridade(tmp_path, monkeypatch):
    from engine.integrity_check import verificar_integridade_trades

    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    relatorio = verificar_integridade_trades(ptem.ler_trades())
    assert relatorio.n_trades_verificados == 1  # antes do fix, ficava 0 (pulado)
    assert relatorio.integro is True


def test_trade_fechado_e_classificavel_por_horario_no_analytics(tmp_path, monkeypatch):
    from engine.paper_trading_analytics import resumo_por_horario

    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    resultado = resumo_por_horario(ptem.ler_trades())
    assert "desconhecida" not in resultado  # antes do fix, caia sempre aqui
    # entrada real e no ultimo candle de _abrir_posicao_long (12h05 -- a
    # fixture _barras_quietas comeca 10h00 com 25 barras de 5min = ate
    # 12h00, + 1 barra de _concat_barra = 12h05), nao em _agora_mercado_aberto
    # (que so controla o status do mercado, nao o timestamp do candle).
    assert "12h" in resultado


# --- data_saida deve ser o timestamp do CANDLE, nao o instante do tick (continuacao da auditoria) ---


def test_data_saida_por_stop_usa_timestamp_do_candle_nao_agora(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    estado = ptem._ler_estado()
    nivel_stop = estado.posicao_aberta["nivel_stop_atual"]

    df = _concat_barra(df, close=nivel_stop - 1, high=nivel_stop + 0.1, low=nivel_stop - 2)
    candle_do_stop = df.index[-1]
    fonte.set_df(df)
    # chama o tick MUITO depois (simula o atraso real do yfinance) --
    # data_saida deve refletir o CANDLE, nao esse "agora" tardio.
    agora_tardio = _agora_mercado_aberto() + timedelta(minutes=25)
    ptem.tick(agora=agora_tardio, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trade = ptem.ler_trades()[0]
    assert trade["data_saida"] == candle_do_stop.isoformat()
    assert trade["data_saida"] != agora_tardio.isoformat()


def test_data_saida_por_tempo_maximo_usa_timestamp_do_ultimo_candle(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trade = ptem.ler_trades()[0]
    assert trade["data_saida"] == df.index[-1].isoformat()


def test_data_saida_por_fechamento_de_pregao_usa_timestamp_do_ultimo_candle(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    ultimo_candle = df.index[-1]
    agora_apos_fechamento = datetime(2026, 11, 30, 17, 1, tzinfo=FUSO_B3)
    ptem.tick(agora=agora_apos_fechamento, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trade = ptem.ler_trades()[0]
    assert trade["data_saida"] == ultimo_candle.isoformat()
    assert trade["data_saida"] != agora_apos_fechamento.isoformat()


def test_data_saida_por_encerramento_manual_usa_agora_deliberadamente(tmp_path, monkeypatch):
    # Diferente dos casos acima: encerramento manual e um evento
    # OPERACIONAL (decidido por quem opera, nao pelo mercado) --
    # datetime.now() e a representacao CORRETA aqui, nao uma aproximacao.
    _abrir_posicao_long(tmp_path, monkeypatch)
    antes = datetime.now(timezone.utc)
    ptem.encerrar_sessao(preco_fechamento=115.0)
    depois = datetime.now(timezone.utc)

    trade = ptem.ler_trades()[0]
    data_saida = datetime.fromisoformat(trade["data_saida"])
    assert antes <= data_saida <= depois


def test_data_saida_por_kill_switch_usa_agora_deliberadamente(tmp_path, monkeypatch):
    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    ptem.ativar_kill_switch("teste")
    df = _concat_barra(df, close=112.0)
    fonte.set_df(df)

    antes = datetime.now(timezone.utc)
    ptem.tick(agora=_agora_mercado_aberto() + timedelta(minutes=5), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)
    depois = datetime.now(timezone.utc)

    trade = ptem.ler_trades()[0]
    data_saida = datetime.fromisoformat(trade["data_saida"])
    assert antes <= data_saida <= depois


def test_analytics_por_horario_usa_horario_real_de_entrada_e_saida(tmp_path, monkeypatch):
    from engine.paper_trading_analytics import resumo_por_horario

    fonte, df = _abrir_posicao_long(tmp_path, monkeypatch)
    agora = _agora_mercado_aberto()
    for _ in range(ptem.MAX_BARRAS_HOLDING_INTRADAY):
        df = _concat_barra(df, close=110.0, high=110.3, low=109.8)
        fonte.set_df(df)
        agora += timedelta(minutes=5)
        ptem.tick(agora=agora, intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    trades = ptem.ler_trades()
    trade = trades[0]
    hora_entrada_real = trade["data_entrada"].split("T")[1][:2]
    hora_saida_real = trade["data_saida"].split("T")[1][:2]

    resultado = resumo_por_horario(trades)
    assert f"{hora_entrada_real}h" in resultado
    # entrada e saida sao horas DIFERENTES aqui (12 barras de 5min = 1h
    # depois) -- prova que resumo_por_horario usa data_entrada (nao
    # confunde com data_saida), consistente com a decisao de design
    # documentada em engine/paper_trading_analytics.py.
    assert hora_entrada_real != hora_saida_real


# --- Cache de leitura de mercado (LIVE QUANT DESK, 2026-11-30) ---


def test_leitura_win_cache_populado_todo_tick(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(60)  # precisa >= SMA_LENTA+1=51 barras p/ MarketAgent
    fonte = FonteIntradayFake(df)
    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    estado = ptem._ler_estado()
    assert estado.leitura_win_cache is not None
    assert estado.leitura_win_cache["nome"] == "win"


def test_leituras_mercado_cache_populado_junto_com_contexto(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(60)
    fonte = FonteIntradayFake(df)
    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    estado = ptem._ler_estado()
    assert estado.leituras_mercado_cache is not None
    assert set(estado.leituras_mercado_cache.keys()) == {"sp500", "nasdaq", "bitcoin", "ouro", "petroleo"}
    assert "trend" in estado.leituras_mercado_cache["sp500"]


def test_caches_de_mercado_sobrevivem_a_recarregar_do_disco(tmp_path, monkeypatch):
    _iniciar(tmp_path, monkeypatch)
    df = _barras_quietas(60)
    fonte = FonteIntradayFake(df)
    ptem.tick(agora=_agora_mercado_aberto(), intraday_source=fonte, daily_loader=_daily_loader_fake, pular_lock=True)

    estado_recarregado = ptem._ler_estado()
    assert estado_recarregado.leitura_win_cache is not None
    assert estado_recarregado.leituras_mercado_cache is not None
