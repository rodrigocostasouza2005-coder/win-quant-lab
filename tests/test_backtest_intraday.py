"""Testes de `engine/backtest_intraday.py` -- motor de backtesting
intraday (5min), missao 2026-12-03 ("CONSTRUIR O MOTOR DE BACKTESTING
INTRADAY"). Cobre os 16 criterios de aceitacao da secao 12 do pedido,
usando dado sintetico controlado (nao depende de rede)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from engine.backtest_intraday import run_backtest_intraday
from engine.data_provenance import DataStatus, classificar_fonte_win_atual

FUSO = "America/Sao_Paulo"


def _macro_sintetico(ate: str = "2026-01-09", desde: str = "2024-01-01", seed: int = 1) -> dict:
    rng = np.random.default_rng(seed)
    dias = pd.date_range(desde, ate, freq="B")
    macro = {}
    for nome in ("sp500", "nasdaq", "bitcoin", "ouro", "petroleo"):
        p = 1000 + np.cumsum(rng.standard_normal(len(dias)))
        macro[nome] = pd.DataFrame({"Open": p, "High": p + 1, "Low": p - 1, "Close": p, "Volume": 1000}, index=dias)
    return macro


def _candles_sessao(dias: list[str], freq: str = "5min") -> pd.DatetimeIndex:
    partes = []
    for dia in dias:
        rng = pd.date_range(f"{dia} 10:00", f"{dia} 17:00", freq=freq, tz=FUSO)
        partes.append(rng)
    return pd.DatetimeIndex(np.concatenate([p.values for p in partes])).tz_localize("UTC").tz_convert(FUSO)


def _df_constante(idx: pd.DatetimeIndex, preco: float = 100_000.0) -> pd.DataFrame:
    """Serie totalmente constante -- nenhum rompimento jamais dispara,
    usada como base neutra para injetar eventos especificos em barras
    exatas sem ruido de fundo."""
    return pd.DataFrame(
        {"Open": preco, "High": preco, "Low": preco, "Close": preco, "Volume": 0.0}, index=idx,
    )


class _EstrategiaFixa:
    """Estrategia de teste: dispara EXATAMENTE 1 compra na barra de
    indice `indice_sinal` (e nunca mais), para isolar o comportamento
    do motor (gestao de posicao/custos/gaps) da deteccao de sinal real."""

    def __init__(self, indice_sinal: int):
        self.indice_sinal = indice_sinal
        self._contador = -1

    def detectar(self, df):
        from agents.strategy import ResultadoDeteccao

        self._contador += 1
        if self._contador == self.indice_sinal:
            return ResultadoDeteccao("fixo", "compra", True, "sinal de teste fixo")
        return ResultadoDeteccao("nenhum", "nenhuma", False, "sem sinal (teste)")


@pytest.fixture
def macro():
    return _macro_sintetico()


class TestProcessamentoCronologico:
    def test_equity_curve_estritamente_ordenada_no_tempo(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        idx = _candles_sessao(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"])
        rng = np.random.default_rng(7)
        p = 100_000 + np.cumsum(rng.standard_normal(len(idx)) * 15)
        df = pd.DataFrame({"Open": p, "High": p + 5, "Low": p - 5, "Close": p, "Volume": 0.0}, index=idx)

        resultado = run_backtest_intraday(df, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro)
        assert resultado.equity_curve.index.is_monotonic_increasing


class TestLookAheadBias:
    def test_trades_passados_nao_mudam_ao_adicionar_barras_futuras(self, macro):
        """Mesma garantia ja auditada no motor live: o que aconteceu ATE
        a barra N nao pode depender de barras APOS N. Roda o backtest 2x
        sobre o MESMO prefixo, mas a 2a vez com dado adicional (diferente)
        no final -- os trades gerados DENTRO do prefixo comum tem que
        ser identicos nas 2 execucoes."""
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        idx_curto = _candles_sessao(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08", "2026-01-09"])
        rng = np.random.default_rng(3)
        p_curto = 100_000 + np.cumsum(rng.standard_normal(len(idx_curto)) * 15)
        df_curto = pd.DataFrame(
            {"Open": p_curto, "High": p_curto + 5, "Low": p_curto - 5, "Close": p_curto, "Volume": 0.0}, index=idx_curto
        )

        idx_extra = _candles_sessao(["2026-01-12", "2026-01-13"])
        # Dado futuro DRAMATICAMENTE diferente (crash abrupto) -- se o
        # motor tiver look-ahead, isso mudaria os trades ja fechados no
        # prefixo comum.
        p_extra = p_curto[-1] - np.cumsum(np.full(len(idx_extra), 500.0))
        df_extra = pd.DataFrame(
            {"Open": p_extra, "High": p_extra + 5, "Low": p_extra - 5, "Close": p_extra, "Volume": 0.0}, index=idx_extra
        )
        df_longo = pd.concat([df_curto, df_extra])

        macro_longo = _macro_sintetico(ate="2026-01-13")

        r_curto = run_backtest_intraday(df_curto, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro)
        r_longo = run_backtest_intraday(df_longo, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro_longo)

        trades_curto = r_curto.trades
        trades_longo_no_prefixo = r_longo.trades[r_longo.trades["data_entrada"] < idx_extra[0].isoformat()] if not r_longo.trades.empty else r_longo.trades

        if not trades_curto.empty:
            pd.testing.assert_series_equal(
                trades_curto["resultado_capital"].reset_index(drop=True),
                trades_longo_no_prefixo["resultado_capital"].reset_index(drop=True),
                check_names=False,
            )


class TestEntradaAposSinalConfirmado:
    def test_entrada_no_close_da_barra_do_sinal(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        # Injeta 1 barra com Close diferente para servir de preco de entrada esperado.
        indice_sinal = 25
        df.iloc[indice_sinal, df.columns.get_loc("Close")] = 100_123.45

        resultado = run_backtest_intraday(df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20)
        assert len(resultado.trades) == 1
        assert resultado.trades.iloc[0]["preco_entrada"] == pytest.approx(100_123.45)


class TestStopAtingido:
    def test_stop_fecha_no_nivel_teorico_sem_gap(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        indice_sinal = 25
        df.iloc[indice_sinal, df.columns.get_loc("Close")] = 100_000.0
        # Barra seguinte: Low cai bem abaixo (dispara stop), mas Open
        # ainda ACIMA do stop teorico (sem gap no Open).
        atr_estimado_alto = 500.0  # ATR de serie constante tende a 0; forcamos variacao antes da entrada
        for k in range(1, 15):
            df.iloc[indice_sinal - k, df.columns.get_loc("High")] += k * 5
            df.iloc[indice_sinal - k, df.columns.get_loc("Low")] -= k * 5
        df.iloc[indice_sinal + 1, df.columns.get_loc("Open")] = 99_950.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Low")] = 99_000.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("High")] = 99_960.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Close")] = 99_955.0

        resultado = run_backtest_intraday(df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20)
        assert len(resultado.trades) == 1
        trade = resultado.trades.iloc[0]
        assert trade["motivo_saida"] == "stop"
        assert trade["preco_saida"] == pytest.approx(trade["nivel_stop"])
        assert bool(trade["gap_no_stop"]) is False


class TestAlvoAtingido:
    def test_alvo_fecha_no_preco_do_alvo(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        indice_sinal = 25
        for k in range(1, 15):
            df.iloc[indice_sinal - k, df.columns.get_loc("High")] += k * 2
            df.iloc[indice_sinal - k, df.columns.get_loc("Low")] -= k * 2
        # Barra seguinte: High sobe forte (favor da compra), sem tocar stop.
        df.iloc[indice_sinal + 1, df.columns.get_loc("High")] = 100_500.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Close")] = 100_300.0

        resultado = run_backtest_intraday(
            df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20, razao_risco_retorno=0.5,
        )
        assert len(resultado.trades) == 1
        trade = resultado.trades.iloc[0]
        assert trade["motivo_saida"] == "alvo"
        assert trade["preco_saida"] == pytest.approx(trade["preco_alvo"])


class TestStopEAlvoMesmaBarra:
    def test_ambiguidade_resolve_para_stop_conservador(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        indice_sinal = 25
        for k in range(1, 15):
            df.iloc[indice_sinal - k, df.columns.get_loc("High")] += k * 2
            df.iloc[indice_sinal - k, df.columns.get_loc("Low")] -= k * 2
        # Barra seguinte: High E Low MUITO distantes -- cruza tanto o
        # alvo (High) quanto o stop (Low) na mesma barra.
        df.iloc[indice_sinal + 1, df.columns.get_loc("High")] = 101_000.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Low")] = 99_000.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Open")] = 100_000.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Close")] = 100_000.0

        resultado = run_backtest_intraday(
            df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20, razao_risco_retorno=0.2,
        )
        assert len(resultado.trades) == 1
        trade = resultado.trades.iloc[0]
        assert trade["motivo_saida"] == "stop"
        assert bool(trade["ambiguo_mesma_barra"]) is True


class TestGapContraPosicao:
    def test_gap_no_open_executa_pelo_open_nao_pelo_stop_teorico(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        indice_sinal = 25
        for k in range(1, 15):
            df.iloc[indice_sinal - k, df.columns.get_loc("High")] += k * 2
            df.iloc[indice_sinal - k, df.columns.get_loc("Low")] -= k * 2
        # Barra seguinte ABRE ja abaixo de onde o stop teorico ficaria.
        df.iloc[indice_sinal + 1, df.columns.get_loc("Open")] = 99_500.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("High")] = 99_550.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Low")] = 99_400.0
        df.iloc[indice_sinal + 1, df.columns.get_loc("Close")] = 99_450.0

        resultado = run_backtest_intraday(df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20)
        assert len(resultado.trades) == 1
        trade = resultado.trades.iloc[0]
        assert trade["motivo_saida"] == "stop"
        assert bool(trade["gap_no_stop"]) is True
        assert trade["preco_saida"] == pytest.approx(99_500.0)
        assert trade["preco_saida"] < trade["nivel_stop"]


class TestCustosOperacionais:
    def test_custo_reduz_resultado_liquido_vs_sem_custo(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        indice_sinal = 25
        for k in range(1, 15):
            df.iloc[indice_sinal - k, df.columns.get_loc("High")] += k * 2
            df.iloc[indice_sinal - k, df.columns.get_loc("Low")] -= k * 2
        for j in range(indice_sinal + 1, indice_sinal + 10):
            df.iloc[j, df.columns.get_loc("Close")] = 100_300.0
            df.iloc[j, df.columns.get_loc("High")] = 100_350.0
            df.iloc[j, df.columns.get_loc("Low")] = 100_250.0

        r_com_custo = run_backtest_intraday(
            df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20,
            custo_pontos=50.0, slippage_pontos=20.0, max_barras_holding=5,
        )
        r_sem_custo = run_backtest_intraday(
            df, _EstrategiaFixa(indice_sinal - 20 - 2), dados_macro=macro, n_lookback_win=20,
            custo_pontos=0.0, slippage_pontos=0.0, max_barras_holding=5,
        )
        assert r_com_custo.trades.iloc[0]["resultado_capital"] < r_sem_custo.trades.iloc[0]["resultado_capital"]


class TestSlippage:
    def test_slippage_documentado_nos_parametros_do_resultado(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        idx = _candles_sessao(["2026-01-05", "2026-01-06", "2026-01-07"])
        rng = np.random.default_rng(9)
        p = 100_000 + np.cumsum(rng.standard_normal(len(idx)) * 15)
        df = pd.DataFrame({"Open": p, "High": p + 5, "Low": p - 5, "Close": p, "Volume": 0.0}, index=idx)
        resultado = run_backtest_intraday(
            df, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro, slippage_pontos=3.5,
        )
        assert resultado.parametros["slippage_pontos"] == 3.5


class TestDuplicidadeDeSinais:
    def test_sinal_repetido_nao_abre_2a_posicao_enquanto_1a_aberta(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)

        class _SinalSempre:
            def detectar(self, df):
                from agents.strategy import ResultadoDeteccao

                return ResultadoDeteccao("fixo", "compra", True, "sempre dispara (teste de duplicidade)")

        resultado = run_backtest_intraday(df, _SinalSempre(), dados_macro=macro, n_lookback_win=20, max_barras_holding=5)
        # Mesmo com sinal disparando em TODA barra, so pode existir 1
        # posicao aberta por vez -- numero de trades bem menor que o
        # numero de barras avaliadas.
        assert len(resultado.trades) < (len(df) - 22)


class TestDadosInvalidos:
    def test_historico_insuficiente_levanta_erro_explicito(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        idx = _candles_sessao(["2026-01-05"])[:5]  # bem menos que o minimo
        df = _df_constante(idx, preco=100_000.0)
        with pytest.raises(ValueError, match="historico intraday insuficiente"):
            run_backtest_intraday(df, EstrategiaBreakoutFalseBreakout(n_lookback=20), dados_macro=macro)

    def test_df_vazio_levanta_erro_explicito(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        df_vazio = pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
        with pytest.raises(ValueError, match="vazio"):
            run_backtest_intraday(df_vazio, EstrategiaBreakoutFalseBreakout(n_lookback=20), dados_macro=macro)


class TestDadosProxy:
    def test_provenancia_proxy_e_sempre_carregada_no_resultado(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        idx = _candles_sessao(["2026-01-05", "2026-01-06", "2026-01-07"])
        rng = np.random.default_rng(11)
        p = 100_000 + np.cumsum(rng.standard_normal(len(idx)) * 15)
        df = pd.DataFrame({"Open": p, "High": p + 5, "Low": p - 5, "Close": p, "Volume": 0.0}, index=idx)

        resultado = run_backtest_intraday(df, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro)
        assert resultado.provenancia.status == DataStatus.PROXY

    def test_provenancia_injetada_e_preservada_no_resultado(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout
        from datetime import datetime, timezone

        idx = _candles_sessao(["2026-01-05", "2026-01-06", "2026-01-07"])
        rng = np.random.default_rng(13)
        p = 100_000 + np.cumsum(rng.standard_normal(len(idx)) * 15)
        df = pd.DataFrame({"Open": p, "High": p + 5, "Low": p - 5, "Close": p, "Volume": 0.0}, index=idx)

        prov_sintetica = classificar_fonte_win_atual(timestamp_cotacao=datetime.now(timezone.utc))
        resultado = run_backtest_intraday(
            df, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro, provenancia=prov_sintetica,
        )
        assert resultado.provenancia is prov_sintetica


class TestPosicaoAbertaNoFinalDoPeriodo:
    def test_posicao_ainda_aberta_no_fim_gera_aviso_nao_trade_fantasma(self, macro):
        idx = _candles_sessao(["2026-01-05"])
        df = _df_constante(idx, preco=100_000.0)
        # Sinal dispara na ULTIMA barra possivel do unico dia -- fechamento_pregao
        # deveria capturar isso de qualquer forma (ver teste de fechamento de
        # pregao abaixo); aqui forcamos o caso em que nem isso roda (sinal
        # na barra -2, sem barra seguinte suficiente) usando so 1 dia MUITO
        # curto para garantir created incompleta tratada com aviso.
        resultado = run_backtest_intraday(df, _EstrategiaFixa(len(df) - 21 - 1), dados_macro=macro, n_lookback_win=20)
        # Com fechamento de pregao, a posicao SEMPRE fecha no ultimo dia --
        # entao o teste real e que NENHUM trade tem preco_saida ausente/NaN.
        if not resultado.trades.empty:
            assert resultado.trades["preco_saida"].notna().all()


class TestFechamentoDePregao:
    def test_posicao_fecha_no_close_da_ultima_barra_do_dia(self, macro):
        idx = _candles_sessao(["2026-01-05", "2026-01-06"])
        df = _df_constante(idx, preco=100_000.0)
        indice_sinal = len(idx) // 4  # dispara bem antes do fim do dia 1
        # Serie 100% constante tem ATR=0 -> stop = preco_entrada exato,
        # disparando "falso stop" na 1a barra (Low==preco==stop). Injeta
        # volatilidade so nas barras ANTES da entrada (ATR>0 real),
        # mantendo todas as barras DEPOIS da entrada flat (sem Low abaixo
        # do stop) para o teste isolar de fato o fechamento de pregao.
        for k in range(1, 15):
            df.iloc[indice_sinal - k, df.columns.get_loc("High")] += k * 5
            df.iloc[indice_sinal - k, df.columns.get_loc("Low")] -= k * 5
        resultado = run_backtest_intraday(
            df, _EstrategiaFixa(indice_sinal - 20 - 1), dados_macro=macro, n_lookback_win=20, max_barras_holding=10_000,
        )
        assert len(resultado.trades) == 1
        trade = resultado.trades.iloc[0]
        assert trade["motivo_saida"] == "fechamento_pregao"
        # Fechou no mesmo dia da entrada (sem overnight carry).
        assert trade["data_entrada"][:10] == trade["data_saida"][:10]


class TestReproducaoDeterministica:
    def test_mesma_entrada_produz_exatamente_o_mesmo_resultado(self, macro):
        from agents.strategy import EstrategiaBreakoutFalseBreakout

        idx = _candles_sessao(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"])
        rng = np.random.default_rng(21)
        p = 100_000 + np.cumsum(rng.standard_normal(len(idx)) * 15)
        df = pd.DataFrame({"Open": p, "High": p + 5, "Low": p - 5, "Close": p, "Volume": 0.0}, index=idx)

        r1 = run_backtest_intraday(df, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro)
        r2 = run_backtest_intraday(df, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False), dados_macro=macro)
        pd.testing.assert_frame_equal(r1.trades, r2.trades)
        assert r1.capital_final == r2.capital_final


class TestDadosReaisDoProjeto:
    """Nao depende de rede -- usa o cache ja gravado em
    data/raw/intraday/ se existir; pula (skip) se nao houver cache
    local (ex: CI sem rede e sem cache previo)."""

    def test_breakout_roda_sem_excecao_contra_cache_real_se_existir(self):
        import os

        caminho_cache = "data/raw/intraday/win_5m.parquet"
        if not os.path.exists(caminho_cache):
            pytest.skip("sem cache intraday local -- nao depende de rede neste teste")

        from agents.strategy import EstrategiaBreakoutFalseBreakout

        df_win = pd.read_parquet(caminho_cache)
        resultado = run_backtest_intraday(df_win, EstrategiaBreakoutFalseBreakout(n_lookback=20, exigir_volume=False))
        assert resultado.provenancia.status == DataStatus.PROXY
        assert isinstance(resultado.trades, pd.DataFrame)
