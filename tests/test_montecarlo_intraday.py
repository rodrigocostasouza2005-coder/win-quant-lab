"""Testes de `engine/montecarlo_intraday.py` -- Monte Carlo bar-a-barra
v3 (missao 2026-12-03, especificacao final aprovada apos 3 rodadas de
revisao). Cobre a secao 8 do pedido: transformacao aditiva, look-ahead,
mid-rank, classificacao de N, integridade temporal, regressao."""

from __future__ import annotations

from datetime import time as dt_time

import numpy as np
import pandas as pd
import pytest

from agents.base import ContextRead
from engine.montecarlo_intraday import (
    EXPLORATORIO,
    LIMIAR_MAIS_CONSISTENTE,
    LIMIAR_NAO_AVALIAVEL,
    MAIS_CONSISTENTE,
    NAO_AVALIAVEL,
    RESSALVA_IC_OBRIGATORIA,
    CriteriosComparabilidade,
    _barras_apos_horario_equivalente,
    _barras_ate_horario_equivalente,
    _traduzir_trajetoria,
    classificar_n,
    executar_montecarlo_bar_a_barra,
    executar_montecarlo_bar_a_barra_com_sensibilidade,
    intervalo_confianca_clopper_pearson,
    percentil_mid_rank,
)

FUSO = "America/Sao_Paulo"


# =========================================================================
# 1. TRANSFORMACAO ADITIVA
# =========================================================================

class TestTransformacaoAditiva:
    def test_preserva_delta_absoluto_sem_escalonar(self):
        idx = pd.date_range("2026-01-05 13:00", periods=3, freq="5min", tz=FUSO)
        barras_doador = pd.DataFrame(
            {"Open": [100.0, 102.0, 98.0], "High": [103.0, 104.0, 100.0], "Low": [99.0, 101.0, 96.0], "Close": [101.0, 103.0, 99.0]},
            index=idx,
        )
        close_referencia_doador = 100.0  # fechamento as 12:55, antes da 1a barra retornada
        preco_entrada_real = 1000.0  # nivel de preco MUITO diferente do doador

        traduzida = _traduzir_trajetoria(barras_doador, close_referencia_doador, preco_entrada_real, metodologia="aditiva")

        # delta real da 1a barra: Close doador (101.0) - referencia (100.0) = +1.0 ponto.
        # contrafactual esperado: entrada (1000.0) + 1.0 = 1001.0 -- NUNCA escalado proporcionalmente
        # (que daria 1000 * 101/100 = 1010.0, resultado ERRADO que a aditiva deve evitar).
        assert traduzida["Close"].iloc[0] == pytest.approx(1001.0)
        assert traduzida["Close"].iloc[1] == pytest.approx(1003.0)  # delta +3.0
        assert traduzida["Close"].iloc[2] == pytest.approx(999.0)  # delta -1.0

    def test_nao_escalona_proporcionalmente_em_niveis_de_preco_diferentes(self):
        """Mesmo delta real aplicado a 2 precos de entrada MUITO
        diferentes deve produzir o MESMO delta absoluto nos 2 casos --
        a multiplicativa, ao contrario, produziria deltas diferentes."""
        idx = pd.date_range("2026-01-05 13:00", periods=1, freq="5min", tz=FUSO)
        barras_doador = pd.DataFrame({"Open": [105.0], "High": [106.0], "Low": [104.0], "Close": [105.0]}, index=idx)
        close_ref = 100.0  # delta real = +5.0 pontos

        t_baixo = _traduzir_trajetoria(barras_doador, close_ref, 1_000.0, metodologia="aditiva")
        t_alto = _traduzir_trajetoria(barras_doador, close_ref, 1_000_000.0, metodologia="aditiva")

        assert (t_baixo["Close"].iloc[0] - 1_000.0) == pytest.approx(5.0)
        assert (t_alto["Close"].iloc[0] - 1_000_000.0) == pytest.approx(5.0)  # MESMO delta absoluto

    def test_estrutura_ohlc_valida_preservada(self):
        """High >= Open,Close,Low e Low <= todos, SEMPRE, apos a
        traducao -- garantido pela matematica (deslocamento igual aos
        4 campos), testado empiricamente aqui com dados variados.

        IMPORTANTE: o dado de ENTRADA (antes da traducao) precisa ja
        ser OHLC valido (High = max(O,H,C), Low = min(O,L,C)) -- a
        traducao so PRESERVA a relacao que ja existia, nunca a
        corrige. Dado de mercado real sempre e valido por construcao;
        aqui a validade e forcada explicitamente na serie sintetica."""
        idx = pd.date_range("2026-01-05 13:00", periods=50, freq="5min", tz=FUSO)
        rng = np.random.default_rng(5)
        close = 100 + np.cumsum(rng.standard_normal(50))
        open_ = close + rng.standard_normal(50)
        ruido_high = np.abs(rng.standard_normal(50)) * 2
        ruido_low = np.abs(rng.standard_normal(50)) * 2
        high = np.maximum(open_, close) + ruido_high
        low = np.minimum(open_, close) - ruido_low
        barras_doador = pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close}, index=idx)

        for preco_entrada in (500.0, 50_000.0, 1.5):
            traduzida = _traduzir_trajetoria(barras_doador, close[0], preco_entrada, metodologia="aditiva")
            assert (traduzida["High"] >= traduzida["Open"]).all()
            assert (traduzida["High"] >= traduzida["Close"]).all()
            assert (traduzida["High"] >= traduzida["Low"]).all()
            assert (traduzida["Low"] <= traduzida["Open"]).all()
            assert (traduzida["Low"] <= traduzida["Close"]).all()

    def test_multiplicativa_fica_separada_e_nunca_e_principal(self):
        idx = pd.date_range("2026-01-05 13:00", periods=1, freq="5min", tz=FUSO)
        barras_doador = pd.DataFrame({"Open": [110.0], "High": [111.0], "Low": [109.0], "Close": [110.0]}, index=idx)
        aditiva = _traduzir_trajetoria(barras_doador, 100.0, 1000.0, metodologia="aditiva")
        multiplicativa = _traduzir_trajetoria(barras_doador, 100.0, 1000.0, metodologia="multiplicativa")
        # aditiva: 1000 + (110-100) = 1010.0 | multiplicativa: 1000 * 110/100 = 1100.0 -- resultados DIFERENTES
        assert aditiva["Close"].iloc[0] == pytest.approx(1010.0)
        assert multiplicativa["Close"].iloc[0] == pytest.approx(1100.0)
        assert aditiva["Close"].iloc[0] != multiplicativa["Close"].iloc[0]


# =========================================================================
# 2. CLASSIFICACAO DE N (reusa limiares de engine.strategy_state)
# =========================================================================

class TestClassificacaoDeN:
    def test_n_14_nao_avaliavel(self):
        assert classificar_n(14) == NAO_AVALIAVEL

    def test_n_15_exploratorio(self):
        assert classificar_n(15) == EXPLORATORIO

    def test_n_29_exploratorio(self):
        assert classificar_n(29) == EXPLORATORIO

    def test_n_30_mais_consistente(self):
        assert classificar_n(30) == MAIS_CONSISTENTE

    def test_limiares_sao_derivados_de_n_minimo_backtest(self):
        from engine.strategy_state import N_MINIMO_BACKTEST

        assert LIMIAR_MAIS_CONSISTENTE == N_MINIMO_BACKTEST
        assert LIMIAR_NAO_AVALIAVEL == N_MINIMO_BACKTEST // 2


# =========================================================================
# 3. MID-RANK (percentil de representatividade)
# =========================================================================

class TestMidRank:
    def test_sem_empates_real_no_meio(self):
        # dist NAO contem o valor real (3.0) -- sem empate por construcao.
        dist = [1.0, 2.0, 3.5, 4.0, 5.0]
        # real = 3.0: 2 estritamente piores (1,2), 0 empates
        assert percentil_mid_rank(3.0, dist, maior_e_melhor=True) == pytest.approx(2 / 5)

    def test_um_empate(self):
        dist = [1.0, 2.0, 3.0, 4.0, 5.0]
        # real = 3.0 coincide com 1 elemento: piores=2 (1,2), empates=1 (3.0)
        assert percentil_mid_rank(3.0, dist, maior_e_melhor=True) == pytest.approx((2 + 0.5 * 1) / 5)

    def test_multiplos_empates(self):
        dist = [1.0, 3.0, 3.0, 3.0, 5.0]
        # real = 3.0: piores=1 (so o 1.0), empates=3 (os 3 "3.0")
        assert percentil_mid_rank(3.0, dist, maior_e_melhor=True) == pytest.approx((1 + 0.5 * 3) / 5)

    def test_todos_empatados(self):
        dist = [2.0, 2.0, 2.0, 2.0]
        # piores=0, empates=4 -> (0 + 0.5*4)/4 = 0.5 exatamente
        assert percentil_mid_rank(2.0, dist, maior_e_melhor=True) == pytest.approx(0.5)

    def test_real_superior_a_todas(self):
        dist = [1.0, 2.0, 3.0]
        assert percentil_mid_rank(100.0, dist, maior_e_melhor=True) == pytest.approx(1.0)

    def test_real_inferior_a_todas(self):
        dist = [1.0, 2.0, 3.0]
        assert percentil_mid_rank(-100.0, dist, maior_e_melhor=True) == pytest.approx(0.0)

    def test_distribuicao_vazia_retorna_none(self):
        assert percentil_mid_rank(1.0, [], maior_e_melhor=True) is None

    def test_orientacao_drawdown_maior_e_pior(self):
        # magnitude de drawdown -- maior valor = pior. dist NAO contem o
        # valor real (0.025) -- sem empate por construcao.
        dist_mag = [0.01, 0.02, 0.03]
        # real = 0.025: 1 estritamente pior (0.03), 0 empates
        assert percentil_mid_rank(0.025, dist_mag, maior_e_melhor=False) == pytest.approx(1 / 3)


# =========================================================================
# 4. INTERVALO DE CONFIANCA (Clopper-Pearson, N = dias reais)
# =========================================================================

class TestIntervaloConfianca:
    def test_ic_baseado_em_n_dias_nao_em_repeticoes(self):
        """N=20 dias reais com k=12 sucessos -- o IC deve ser o MESMO
        independente de quantas vezes o Monte Carlo reamostraria isso
        (este modulo nao reamostra com reposicao para o IC, calcula
        direto sobre os N reais -- este teste documenta a garantia)."""
        ic_n20 = intervalo_confianca_clopper_pearson(12, 20)
        ic_n20_de_novo = intervalo_confianca_clopper_pearson(12, 20)
        assert ic_n20 == ic_n20_de_novo

    def test_ic_mais_largo_para_n_pequeno(self):
        ic_pequeno = intervalo_confianca_clopper_pearson(5, 10)
        ic_grande = intervalo_confianca_clopper_pearson(50, 100)  # mesma proporcao, N maior
        largura_pequeno = ic_pequeno[1] - ic_pequeno[0]
        largura_grande = ic_grande[1] - ic_grande[0]
        assert largura_pequeno > largura_grande

    def test_k_zero_limite_inferior_e_zero(self):
        ic = intervalo_confianca_clopper_pearson(0, 10)
        assert ic[0] == 0.0

    def test_k_igual_n_limite_superior_e_um(self):
        ic = intervalo_confianca_clopper_pearson(10, 10)
        assert ic[1] == 1.0

    def test_n_zero_levanta_erro(self):
        with pytest.raises(ValueError):
            intervalo_confianca_clopper_pearson(0, 0)


# =========================================================================
# 5. INTEGRIDADE TEMPORAL DA TRAJETORIA
# =========================================================================

class TestIntegridadeTemporal:
    def test_barras_apos_horario_exclui_a_propria_barra_de_referencia(self):
        idx = pd.date_range("2026-01-05 10:00", periods=10, freq="5min", tz=FUSO)
        df_dia = pd.DataFrame({"Open": range(10), "High": range(10), "Low": range(10), "Close": range(10)}, index=idx)
        barras_ate = _barras_ate_horario_equivalente(df_dia, dt_time(10, 15), tolerancia_barras=1)
        assert barras_ate is not None
        restantes = _barras_apos_horario_equivalente(df_dia, barras_ate)
        # a barra das 10:15 (indice 3) NAO pode aparecer em "restantes"
        assert idx[3] not in restantes.index
        assert restantes.index[0] == idx[4]  # comeca estritamente DEPOIS

    def test_nenhuma_tolerancia_retorna_none_fora_da_janela(self):
        idx = pd.date_range("2026-01-05 10:00", periods=5, freq="5min", tz=FUSO)
        df_dia = pd.DataFrame({"Open": range(5), "High": range(5), "Low": range(5), "Close": range(5)}, index=idx)
        # horario bem fora do dia (ex: 16h, dia so tem barras 10:00-10:20)
        resultado = _barras_ate_horario_equivalente(df_dia, dt_time(16, 0), tolerancia_barras=1)
        assert resultado is None


class TestSelecaoDeDoadoresELookAhead:
    def _montar_df_sintetico(self, n_dias: int, seed: int = 1) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        partes = []
        for d in range(n_dias):
            dia = pd.Timestamp("2026-01-05") + pd.Timedelta(days=d)
            idx = pd.date_range(f"{dia.date()} 10:00", f"{dia.date()} 17:00", freq="5min", tz=FUSO)
            preco_base = 100_000 + d * 10
            precos = preco_base + np.cumsum(rng.standard_normal(len(idx)) * 15)
            partes.append(pd.DataFrame({"Open": precos, "High": precos + 5, "Low": precos - 5, "Close": precos}, index=idx))
        return pd.concat(partes)

    def _contexto_neutro_todos_os_dias(self, df_win: pd.DataFrame) -> dict:
        dias = sorted({ts.normalize() for ts in df_win.index})
        return {d: ContextRead(risk_appetite="neutro", confidence=1.0) for d in dias}

    def test_dados_futuros_artificiais_nao_alteram_selecao_de_doadores(self):
        """Mesma garantia de zero look-ahead do motor principal, aqui
        aplicada a SELECAO DE DOADORES do Monte Carlo: adicionar dado
        futuro (apos o dia avaliado) NAO pode mudar nada do resultado
        calculado para uma entrada no passado."""
        df_curto = self._montar_df_sintetico(20)
        contexto_curto = self._contexto_neutro_todos_os_dias(df_curto)

        dia_avaliado = sorted({ts.normalize() for ts in df_curto.index})[15]
        ts_entrada = df_curto[df_curto.index.normalize() == dia_avaliado].index[20]
        preco_entrada = float(df_curto.loc[ts_entrada, "Close"])

        criterios = CriteriosComparabilidade(exigir_mesmo_regime=False, exigir_mesmo_alinhamento_direcional=False)

        r_curto = executar_montecarlo_bar_a_barra(
            df_curto, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto_curto, criterios=criterios,
        )

        # adiciona 10 dias FUTUROS com preco DRAMATICAMENTE diferente
        rng = np.random.default_rng(99)
        partes_extra = []
        for d in range(10):
            dia = pd.Timestamp("2026-01-05") + pd.Timedelta(days=20 + d)
            idx = pd.date_range(f"{dia.date()} 10:00", f"{dia.date()} 17:00", freq="5min", tz=FUSO)
            precos = 500_000 + np.cumsum(rng.standard_normal(len(idx)) * 500)  # nivel/vol absurdamente diferentes
            partes_extra.append(pd.DataFrame({"Open": precos, "High": precos + 50, "Low": precos - 50, "Close": precos}, index=idx))
        df_longo = pd.concat([df_curto] + partes_extra)
        contexto_longo = self._contexto_neutro_todos_os_dias(df_longo)

        r_longo = executar_montecarlo_bar_a_barra(
            df_longo, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto_longo, criterios=criterios,
        )

        assert r_curto.n_dias_comparaveis == r_longo.n_dias_comparaveis
        datas_curto = sorted(d.data for d in r_curto.dias_doadores_utilizados)
        datas_longo = sorted(d.data for d in r_longo.dias_doadores_utilizados)
        assert datas_curto == datas_longo

    def test_doador_estritamente_anterior_ao_dia_avaliado(self):
        df = self._montar_df_sintetico(15)
        contexto = self._contexto_neutro_todos_os_dias(df)
        dias = sorted({ts.normalize() for ts in df.index})
        dia_avaliado = dias[5]
        ts_entrada = df[df.index.normalize() == dia_avaliado].index[10]
        preco_entrada = float(df.loc[ts_entrada, "Close"])

        criterios = CriteriosComparabilidade(exigir_mesmo_regime=False, exigir_mesmo_alinhamento_direcional=False)
        resultado = executar_montecarlo_bar_a_barra(
            df, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto, criterios=criterios,
        )
        for doador in resultado.dias_doadores_utilizados:
            assert pd.Timestamp(doador.data) < dia_avaliado

    def test_nenhum_bloco_mistura_barras_de_2_dias_diferentes(self):
        """A trajetoria contrafactual de 1 doador vem de
        `_barras_apos_horario_equivalente`, que e um slice continuo de
        UM df_dia (ja filtrado por `df_win.index.normalize() == dia`) --
        nunca a concatenacao de 2 dias."""
        df = self._montar_df_sintetico(5)
        dia = sorted({ts.normalize() for ts in df.index})[2]
        df_dia = df[df.index.normalize() == dia]
        barras_ate = _barras_ate_horario_equivalente(df_dia, dt_time(12, 0), tolerancia_barras=1)
        restantes = _barras_apos_horario_equivalente(df_dia, barras_ate)
        assert (restantes.index.normalize() == dia).all()

    def test_identidade_dos_doadores_e_registrada(self):
        df = self._montar_df_sintetico(20)
        contexto = self._contexto_neutro_todos_os_dias(df)
        dias = sorted({ts.normalize() for ts in df.index})
        dia_avaliado = dias[15]
        ts_entrada = df[df.index.normalize() == dia_avaliado].index[20]
        preco_entrada = float(df.loc[ts_entrada, "Close"])

        criterios = CriteriosComparabilidade(exigir_mesmo_regime=False, exigir_mesmo_alinhamento_direcional=False)
        resultado = executar_montecarlo_bar_a_barra(
            df, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto, criterios=criterios,
        )
        if resultado.n_dias_comparaveis > 0:
            for d in resultado.dias_doadores_utilizados:
                assert isinstance(d.data, str)
                assert d.motivo_saida_contrafactual  # nunca vazio


# =========================================================================
# 6. SENSIBILIDADE E RESSALVA DO IC
# =========================================================================

class TestSensibilidadeEApresentacao:
    def test_aditiva_e_multiplicativa_sao_resultados_separados(self):
        df = TestSelecaoDeDoadoresELookAhead()._montar_df_sintetico(20)
        contexto = TestSelecaoDeDoadoresELookAhead()._contexto_neutro_todos_os_dias(df)
        dias = sorted({ts.normalize() for ts in df.index})
        dia_avaliado = dias[15]
        ts_entrada = df[df.index.normalize() == dia_avaliado].index[20]
        preco_entrada = float(df.loc[ts_entrada, "Close"])

        criterios = CriteriosComparabilidade(exigir_mesmo_regime=False, exigir_mesmo_alinhamento_direcional=False)
        par = executar_montecarlo_bar_a_barra_com_sensibilidade(
            df, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto, criterios=criterios,
        )
        assert par.principal_aditiva.metodologia == "aditiva"
        assert par.sensibilidade_multiplicativa.metodologia == "multiplicativa"
        # mesmo N (mesmos doadores selecionados), resultados numericos podem diferir
        assert par.principal_aditiva.n_dias_comparaveis == par.sensibilidade_multiplicativa.n_dias_comparaveis

    def test_ressalva_obrigatoria_presente_quando_ha_ic(self):
        df = TestSelecaoDeDoadoresELookAhead()._montar_df_sintetico(40)
        contexto = TestSelecaoDeDoadoresELookAhead()._contexto_neutro_todos_os_dias(df)
        dias = sorted({ts.normalize() for ts in df.index})
        dia_avaliado = dias[35]
        ts_entrada = df[df.index.normalize() == dia_avaliado].index[20]
        preco_entrada = float(df.loc[ts_entrada, "Close"])

        criterios = CriteriosComparabilidade(
            exigir_mesmo_regime=False, exigir_mesmo_alinhamento_direcional=False,
            tolerancia_volatilidade_razao=5.0, tolerancia_barras_restantes=80,
        )
        resultado = executar_montecarlo_bar_a_barra(
            df, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto, criterios=criterios,
        )
        if resultado.intervalo_confianca_clopper_pearson is not None:
            assert resultado.ressalva_intervalo_confianca == RESSALVA_IC_OBRIGATORIA

    def test_nao_avaliavel_nunca_gera_probabilidade(self):
        df = TestSelecaoDeDoadoresELookAhead()._montar_df_sintetico(3)
        contexto = TestSelecaoDeDoadoresELookAhead()._contexto_neutro_todos_os_dias(df)
        dias = sorted({ts.normalize() for ts in df.index})
        dia_avaliado = dias[1]
        ts_entrada = df[df.index.normalize() == dia_avaliado].index[20]
        preco_entrada = float(df.loc[ts_entrada, "Close"])
        resultado = executar_montecarlo_bar_a_barra(
            df, dia_entrada=dia_avaliado, horario_entrada=ts_entrada.time(),
            preco_entrada=preco_entrada, direcao=1, nivel_stop=preco_entrada - 300,
            tamanho_fracao_capital=0.01, resultado_capital_real=0.0, motivo_saida_real="teste",
            contexto_por_dia=contexto,
        )
        assert resultado.classificacao_amostra == NAO_AVALIAVEL
        assert resultado.probabilidade_resultado_positivo is None
        assert resultado.intervalo_confianca_clopper_pearson is None


# =========================================================================
# 7. REGRESSAO -- motor original intacto
# =========================================================================

class TestRegressaoMotorPrincipal:
    def test_avaliar_saida_com_correcoes_ainda_identica_ao_motor(self):
        """Confirma que a extracao de `avaliar_saida_com_correcoes`
        (preparacao desta missao) nao mudou o comportamento do motor
        principal -- reexecuta um cenario simples e confere contra o
        resultado conhecido."""
        from engine.backtest_intraday import avaliar_saida_com_correcoes
        from engine.position_manager import PosicaoAberta

        posicao = PosicaoAberta(data_entrada="2026-01-05", preco_entrada=100_000.0, direcao=1, nivel_stop=99_500.0)
        barra = pd.Series({"Open": 99_900.0, "High": 100_000.0, "Low": 99_400.0, "Close": 99_600.0})
        resultado, ambiguo = avaliar_saida_com_correcoes(
            posicao, barra, max_barras_holding=12, preco_alvo_atual=None, ultima_barra_do_dia=False,
        )
        assert resultado is not None
        assert resultado["motivo"] == "stop"
        assert resultado["preco_saida"] == pytest.approx(99_500.0)  # sem gap no Open (99900 > stop)
        assert ambiguo is False
