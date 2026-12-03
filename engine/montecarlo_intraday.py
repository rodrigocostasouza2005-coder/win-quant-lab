"""
Monte Carlo BAR-A-BARRA intraday v3 (missao 2026-12-03, "MONTE CARLO
BAR-A-BARRA V3" -- especificacao final aprovada apos 3 rodadas de
revisao com o Rodrigo).

## O que isto E e o que NAO E

Responde uma pergunta DIFERENTE do bootstrap de trade ja existente em
`engine/montecarlo.py` (que reembaralha os N RESULTADOS de trade com
reposicao -- fraco quando N e pequeno, ex: 10 ou 4 trades intraday).

Este modulo reamostra TRAJETORIAS DE PRECO REAIS de outros dias
("doadores"), traduz essas trajetorias pro preco de entrada real do
trade avaliado, e roda a MESMA logica de saida do motor real
(`engine.backtest_intraday.avaliar_saida_com_correcoes`) contra cada
trajetoria contrafactual. Isso aumenta a base de evidencia por ENTRADA
INDIVIDUAL (usa toda a estrutura intraday real de ~60-90 dias), mas
**NAO** aumenta o numero de trades reais agregados -- win rate/profit
factor continuam vindo so dos trades reais.

## Principio inegociavel (nao e um detalhe de implementacao, e a razao
de existir deste modulo)

"O Monte Carlo nao existe para validar artificialmente a estrategia.
Existe para tentar encontrar evidencias de que ela NAO possui vantagem
estatistica consistente." Toda escolha de design abaixo segue essa
diretiva: nunca afrouxar um filtro, nunca inflar N, nunca esconder
concentracao de doadores, nunca reportar um numero sem a ressalva
correspondente.

## As 4 garantias da especificacao v3 (resumo, ver historico da missao
para a justificativa completa de cada uma)

1. Transformacao ADITIVA e a metodologia principal (preserva pontos
   absolutos, nao proporcao -- stop/alvo do WIN sao em pontos).
   Multiplicativa existe SO como sensibilidade secundaria, sempre
   separada, nunca combinada.
2. Filtros de comparabilidade (volatilidade, direcao, duracao
   restante) usam SO barras do dia doador ATE o horario equivalente a
   entrada -- nunca o fechamento ou qualquer barra posterior daquele
   MESMO dia doador. Regime/contexto reusa `ContextAgent` exatamente
   como calculado hoje (1x/dia, fechamento do dia anterior -- ja
   seguro por construcao).
3. Unidade de amostragem e o DIA (trajetoria completa do doador, do
   horario equivalente ate o fim daquele pregao) -- nunca a barra
   individual isolada. Doador sempre estritamente ANTERIOR ao dia
   avaliado (zero look-ahead entre dias).
4. N classificado em 3 niveis (reusando limiares de
   `engine.strategy_state`, nunca inventados): <15 NAO_AVALIAVEL,
   15-29 EXPLORATORIO (minimo exploratorio, nao robusto), >=30 MAIS
   CONSISTENTE (nunca "prova"). IC (Clopper-Pearson, sobre N DIAS
   reais, nunca sobre repeticoes de reamostragem) sempre acompanhado
   da ressalva de dependencia residual entre dias.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time as dt_time

import numpy as np
import pandas as pd
from scipy import stats

from engine.backtest_intraday import avaliar_saida_com_correcoes
from engine.execution import simular_fechamento
from engine.position_manager import PosicaoAberta
from engine.strategy_state import N_MINIMO_BACKTEST

LIMIAR_NAO_AVALIAVEL = N_MINIMO_BACKTEST // 2
"""15 -- DERIVADO de `N_MINIMO_BACKTEST` (30), nao um limiar novo e
independente (regra explicita: "reutilizar os limiares existentes,
nao inventar"). Metade do minimo de backtest e o minimo EXPLORATORIO
aceitavel para esta analise complementar, mais fraca por natureza."""

LIMIAR_MAIS_CONSISTENTE = N_MINIMO_BACKTEST
"""30 -- o PROPRIO `N_MINIMO_BACKTEST`, reusado diretamente."""

NAO_AVALIAVEL = "NAO_AVALIAVEL"
EXPLORATORIO = "EXPLORATORIO"
MAIS_CONSISTENTE = "MAIS_CONSISTENTE"

RESSALVA_IC_OBRIGATORIA = (
    "Este intervalo assume independencia entre dias comparaveis, o que e so aproximado -- dias "
    "proximos no mesmo regime podem ser correlacionados entre si. Trate como limite inferior da "
    "incerteza real, nao como garantia precisa."
)
"""Texto EXATO exigido pela especificacao v3, secao 7 -- deve acompanhar
o IC em TODO lugar que ele aparecer (dashboard, relatorio, exportacao,
resumo). Constante, nunca reescrita/paraphraseada por quem consome
este modulo."""


def classificar_n(n: int) -> str:
    """3 niveis -- ver docstring do modulo. `n` e o numero de DIAS
    doadores comparaveis reais, NUNCA o numero de reamostragens."""
    if n < LIMIAR_NAO_AVALIAVEL:
        return NAO_AVALIAVEL
    if n < LIMIAR_MAIS_CONSISTENTE:
        return EXPLORATORIO
    return MAIS_CONSISTENTE


def intervalo_confianca_clopper_pearson(k: int, n: int, confianca: float = 0.95) -> tuple[float, float]:
    """IC exato binomial (Clopper-Pearson) para `k` sucessos em `n`
    tentativas -- `n` e SEMPRE a contagem de dias doadores reais
    (nunca o numero de reamostragens/repeticoes do Monte Carlo, que
    pode ser arbitrariamente grande sem criar informacao nova: ver
    docstring do modulo). Mais conservador (mais largo) que Wilson
    para N pequeno -- escolha deliberada, erra para o lado seguro.

    SEMPRE acompanhar o resultado com `RESSALVA_IC_OBRIGATORIA` em
    qualquer apresentacao (regra inegociavel da especificacao v3)."""
    if n == 0:
        raise ValueError("n=0 -- nao ha como calcular IC sem nenhuma observacao")
    alpha = 1.0 - confianca
    lo = 0.0 if k == 0 else stats.beta.ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else stats.beta.ppf(1 - alpha / 2, k + 1, n - k)
    return (float(lo), float(hi))


def percentil_mid_rank(valor_real: float, distribuicao: list[float], *, maior_e_melhor: bool = True) -> float | None:
    """Percentil de representatividade do resultado REAL dentro da
    distribuicao de resultados CONTRAFACTUAIS, com regra de EMPATE
    explicita (mid-rank/rank medio) -- especificacao v3, secao 6:

        percentil = (n_estritamente_piores + 0.5 * n_empatados) / N

    `maior_e_melhor=True` (ex: lucro -- valor MENOR e pior).
    `maior_e_melhor=False` (ex: drawdown -- valor MAIOR e pior).

    Retorna `None` se a distribuicao estiver vazia (sem base de
    comparacao -- nunca inventa um percentil sem dados)."""
    n = len(distribuicao)
    if n == 0:
        return None
    arr = np.asarray(distribuicao, dtype=float)
    if maior_e_melhor:
        piores = int(np.sum(arr < valor_real))
    else:
        piores = int(np.sum(arr > valor_real))
    empatados = int(np.sum(arr == valor_real))
    return (piores + 0.5 * empatados) / n


@dataclass
class CriteriosComparabilidade:
    """Todos os filtros sao calculados usando SO barras do dia doador
    ATE (inclusive) o horario equivalente a entrada -- ver
    `_filtrar_dia_doador`. Tolerancias sao HEURISTICAS documentadas,
    nao verdades absolutas -- podem precisar recalibracao."""

    tolerancia_horario_barras: int = 1
    """Diferenca maxima (em numero de barras de 5min) entre o horario
    do doador e o horario equivalente da entrada avaliada."""
    tolerancia_volatilidade_razao: float = 0.5
    """ATR do doador (ate o horario) precisa estar dentro de
    [1/(1+tol), 1+tol] relativo ao ATR do trade avaliado -- ex: 0.5
    aceita doadores com ATR entre ~67% e 150% do ATR avaliado."""
    tolerancia_barras_restantes: int = 12
    """Diferenca maxima no numero de barras restantes até o fechamento
    do pregao, entre o doador (no horario equivalente) e o trade
    avaliado -- 12 barras = ~1h, evita comparar uma entrada de manha
    (sessao toda pela frente) com um doador de fim de tarde."""
    exigir_mesmo_regime: bool = True
    """Doador precisa ter tido o MESMO `risk_appetite` (risk-on/
    risk-off) do ContextAgent no dia dele."""
    exigir_mesmo_alinhamento_direcional: bool = True
    """Doador precisa ter tido a MESMA relacao entre direcao do sinal
    e contexto macro (alinhado ou divergente) que o trade avaliado."""
    periodo_vol_e_direcao: int = 14
    """Janela (em barras) para calcular ATR simplificado e direcao
    recente do doador ate o horario equivalente -- mesmo valor de
    `PERIODO_ATR_PADRAO` (consistencia com o resto do projeto)."""


@dataclass
class DiaDoadorUsado:
    data: str
    distancia_dias_calendario: int
    risk_appetite: str
    alinhado_ao_contexto: bool
    motivo_saida_contrafactual: str
    resultado_capital_contrafactual: float | None


@dataclass
class ResultadoMonteCarloIntraday:
    metodologia: str
    """'aditiva' (principal) ou 'multiplicativa' (sensibilidade)."""
    classificacao_amostra: str
    n_dias_comparaveis: int
    probabilidade_resultado_positivo: float | None
    intervalo_confianca_clopper_pearson: tuple[float, float] | None
    ressalva_intervalo_confianca: str | None
    resultado_real_observado: dict
    percentil_representatividade: float | None
    distribuicao_motivo_saida: dict
    dias_doadores_utilizados: list[DiaDoadorUsado] = field(default_factory=list)
    concentracao_temporal: dict = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)


def _horario_barra(ts: pd.Timestamp) -> dt_time:
    return ts.time()


def _atr_simplificado(barras: pd.DataFrame, periodo: int) -> float | None:
    if len(barras) < periodo:
        return None
    tail = barras.tail(periodo)
    return float((tail["High"] - tail["Low"]).mean())


def _direcao_recente(barras: pd.DataFrame, periodo: int) -> int:
    """Sinal do retorno acumulado nas ultimas `periodo` barras -- 1 (alta),
    -1 (baixa), 0 (neutro/insuficiente). Heuristico simples, documentado."""
    if len(barras) < 2:
        return 0
    tail = barras.tail(min(periodo, len(barras)))
    retorno = float(tail["Close"].iloc[-1] - tail["Close"].iloc[0])
    if retorno > 0:
        return 1
    if retorno < 0:
        return -1
    return 0


def _barras_ate_horario_equivalente(
    df_dia: pd.DataFrame, horario_equivalente: dt_time, tolerancia_barras: int
) -> pd.DataFrame | None:
    """Retorna as barras do dia doador ATE a barra mais proxima do
    horario equivalente (inclusive) -- NUNCA uma barra posterior.
    `None` se nenhuma barra daquele dia estiver dentro da tolerancia."""
    horarios = df_dia.index.map(_horario_barra)
    diffs_minutos = np.array(
        [abs((h.hour * 60 + h.minute) - (horario_equivalente.hour * 60 + horario_equivalente.minute)) for h in horarios]
    )
    idx_mais_proximo = int(np.argmin(diffs_minutos))
    if diffs_minutos[idx_mais_proximo] > tolerancia_barras * 5:
        return None
    return df_dia.iloc[: idx_mais_proximo + 1]


def _barras_apos_horario_equivalente(df_dia: pd.DataFrame, barras_ate: pd.DataFrame) -> pd.DataFrame:
    """Complemento de `_barras_ate_horario_equivalente` -- as barras
    REMANESCENTES daquele dia doador, a partir da barra IMEDIATAMENTE
    seguinte ao horario equivalente (a trajetoria contrafactual nunca
    inclui a propria barra de referencia duas vezes)."""
    idx_referencia = len(barras_ate) - 1
    return df_dia.iloc[idx_referencia + 1 :]


def _traduzir_trajetoria(
    barras_doador_restantes: pd.DataFrame, close_referencia_doador: float, preco_entrada_real: float, *, metodologia: str
) -> pd.DataFrame:
    """Traduz a trajetoria REAL do doador para o preco de entrada real
    avaliado -- `metodologia='aditiva'` (PRINCIPAL, especificacao v3):

        delta_i = OHLC_i(doador) - Close_referencia(doador)
        contrafactual_i = preco_entrada_real + delta_i

    `metodologia='multiplicativa'` (SENSIBILIDADE SECUNDARIA, nunca o
    numero principal):

        razao_i = OHLC_i(doador) / Close_referencia(doador)
        contrafactual_i = preco_entrada_real * razao_i

    Em ambos os casos, a sequencia real de barras e preservada
    EXATAMENTE (mesma ordem, mesmo numero de barras, mesma estrutura
    OHLC interna de cada barra -- deslocamento/escala e aplicado
    IGUALMENTE aos 4 campos de uma mesma barra, entao a validade OHLC
    -- High >= Open,Close,Low; Low <= todos -- e preservada por
    construcao matematica, nunca verificada/corrigida a posteriori)."""
    colunas = ["Open", "High", "Low", "Close"]
    if metodologia == "aditiva":
        delta = barras_doador_restantes[colunas] - close_referencia_doador
        traduzida = delta + preco_entrada_real
    elif metodologia == "multiplicativa":
        razao = barras_doador_restantes[colunas] / close_referencia_doador
        traduzida = razao * preco_entrada_real
    else:
        raise ValueError(f"metodologia desconhecida: {metodologia!r}")
    traduzida["Volume"] = barras_doador_restantes.get("Volume", 0.0)
    return traduzida


def _filtrar_dia_doador(
    df_dia_doador: pd.DataFrame,
    *,
    horario_equivalente: dt_time,
    criterios: CriteriosComparabilidade,
    atr_referencia: float,
    direcao_referencia: int,
    barras_restantes_referencia: int,
    risk_appetite_referencia: str | None,
    alinhado_referencia: bool | None,
    risk_appetite_doador: str | None,
    alinhado_doador: bool | None,
) -> pd.DataFrame | None:
    """Retorna as barras remanescentes do doador (prontas para
    traducao) SE ele passar todos os filtros, ou `None`. TODOS os
    calculos de volatilidade/direcao usam SO
    `_barras_ate_horario_equivalente` (nunca o dia completo)."""
    barras_ate = _barras_ate_horario_equivalente(df_dia_doador, horario_equivalente, criterios.tolerancia_horario_barras)
    if barras_ate is None or len(barras_ate) < criterios.periodo_vol_e_direcao:
        return None

    atr_doador = _atr_simplificado(barras_ate, criterios.periodo_vol_e_direcao)
    if atr_doador is None or atr_referencia <= 0:
        return None
    razao_vol = atr_doador / atr_referencia
    limite_inferior = 1.0 / (1.0 + criterios.tolerancia_volatilidade_razao)
    limite_superior = 1.0 + criterios.tolerancia_volatilidade_razao
    if not (limite_inferior <= razao_vol <= limite_superior):
        return None

    direcao_doador = _direcao_recente(barras_ate, criterios.periodo_vol_e_direcao)
    if direcao_doador != direcao_referencia:
        return None

    barras_restantes_doador = _barras_apos_horario_equivalente(df_dia_doador, barras_ate)
    if abs(len(barras_restantes_doador) - barras_restantes_referencia) > criterios.tolerancia_barras_restantes:
        return None
    if barras_restantes_doador.empty:
        return None

    if criterios.exigir_mesmo_regime and risk_appetite_doador != risk_appetite_referencia:
        return None
    if criterios.exigir_mesmo_alinhamento_direcional and alinhado_doador != alinhado_referencia:
        return None

    return barras_restantes_doador


def _avaliar_trajetoria(
    barras_traduzidas: pd.DataFrame,
    *,
    direcao: int,
    preco_entrada: float,
    nivel_stop: float,
    preco_alvo: float | None,
    max_barras_holding: int,
    tamanho_fracao_capital: float,
    capital_referencia: float,
    custo_pontos: float,
    slippage_pontos: float,
) -> dict:
    """Roda a MESMA logica de saida do motor real
    (`avaliar_saida_com_correcoes`) contra a trajetoria contrafactual
    -- nunca uma 2a implementacao de stop/holding/custo."""
    posicao_simulada = PosicaoAberta(
        data_entrada="contrafactual", preco_entrada=preco_entrada, direcao=direcao, nivel_stop=nivel_stop,
    )
    for idx in range(len(barras_traduzidas)):
        barra = barras_traduzidas.iloc[idx]
        ultima_barra = idx == len(barras_traduzidas) - 1
        resultado_saida, _ambiguo = avaliar_saida_com_correcoes(
            posicao_simulada, barra, max_barras_holding=max_barras_holding,
            preco_alvo_atual=preco_alvo, ultima_barra_do_dia=ultima_barra,
        )
        if resultado_saida is not None:
            fechamento = simular_fechamento(
                preco_entrada=preco_entrada, preco_saida=resultado_saida["preco_saida"], direcao=direcao,
                custo_pontos=custo_pontos, slippage_pontos=slippage_pontos,
                capital=capital_referencia, tamanho_fracao=tamanho_fracao_capital,
            )
            return {"motivo_saida": resultado_saida["motivo"], "resultado_capital": fechamento["resultado_capital"]}
    return {"motivo_saida": "incompleto_dados_doador_insuficientes", "resultado_capital": None}


def executar_montecarlo_bar_a_barra(
    df_win: pd.DataFrame,
    *,
    dia_entrada: pd.Timestamp,
    horario_entrada: dt_time,
    preco_entrada: float,
    direcao: int,
    nivel_stop: float,
    tamanho_fracao_capital: float,
    resultado_capital_real: float,
    motivo_saida_real: str,
    contexto_por_dia: dict,
    preco_alvo: float | None = None,
    max_barras_holding: int = 12,
    custo_pontos: float = 5.0,
    slippage_pontos: float = 2.0,
    capital_referencia: float = 10_000.0,
    criterios: CriteriosComparabilidade | None = None,
    confianca: float = 0.95,
    metodologia: str = "aditiva",
) -> ResultadoMonteCarloIntraday:
    """Ponto de entrada principal. `contexto_por_dia`: mesmo dict
    produzido por `engine.backtest_intraday._calcular_contexto_por_dia`
    (reuso exato do ContextAgent, 1x/dia, seguro por construcao).

    Executa a metodologia ADITIVA (principal) e retorna o resultado
    multiplicativo (sensibilidade) ANINHADO em `avisos`-like campo
    separado -- ver `executar_montecarlo_bar_a_barra_com_sensibilidade`
    para o par completo (aditiva + multiplicativa) sempre junto."""
    if criterios is None:
        criterios = CriteriosComparabilidade()

    dias_disponiveis = sorted({ts.normalize() for ts in df_win.index})
    dia_entrada_norm = dia_entrada.normalize()
    dias_candidatos = [d for d in dias_disponiveis if d < dia_entrada_norm]

    contexto_referencia = contexto_por_dia.get(dia_entrada_norm)
    risk_appetite_referencia = contexto_referencia.risk_appetite if contexto_referencia else None
    alinhado_referencia = None
    if contexto_referencia is not None:
        sinal_direcao_str = "compra" if direcao == 1 else "venda"
        confirma = (sinal_direcao_str == "compra" and contexto_referencia.risk_appetite == "risk-on") or (
            sinal_direcao_str == "venda" and contexto_referencia.risk_appetite == "risk-off"
        )
        alinhado_referencia = confirma

    df_dia_entrada = df_win[df_win.index.normalize() == dia_entrada_norm]
    barras_ate_entrada = _barras_ate_horario_equivalente(df_dia_entrada, horario_entrada, criterios.tolerancia_horario_barras)
    if barras_ate_entrada is None or len(barras_ate_entrada) < criterios.periodo_vol_e_direcao:
        return ResultadoMonteCarloIntraday(
            metodologia=metodologia, classificacao_amostra=NAO_AVALIAVEL, n_dias_comparaveis=0,
            probabilidade_resultado_positivo=None, intervalo_confianca_clopper_pearson=None,
            ressalva_intervalo_confianca=None,
            resultado_real_observado={"motivo_saida": motivo_saida_real, "resultado_capital": resultado_capital_real},
            percentil_representatividade=None, distribuicao_motivo_saida={},
            avisos=["Historico do proprio dia avaliado insuficiente para calcular ATR/direcao de referencia -- NAO_AVALIAVEL."],
        )

    atr_referencia = _atr_simplificado(barras_ate_entrada, criterios.periodo_vol_e_direcao)
    direcao_referencia = _direcao_recente(barras_ate_entrada, criterios.periodo_vol_e_direcao)
    barras_restantes_referencia = len(_barras_apos_horario_equivalente(df_dia_entrada, barras_ate_entrada))

    resultados_aditivos: list[dict] = []
    dias_usados: list[DiaDoadorUsado] = []

    for dia_doador in dias_candidatos:
        df_dia_doador = df_win[df_win.index.normalize() == dia_doador]
        contexto_doador_obj = contexto_por_dia.get(dia_doador)
        risk_appetite_doador = contexto_doador_obj.risk_appetite if contexto_doador_obj else None
        alinhado_doador = None
        if contexto_doador_obj is not None:
            sinal_direcao_str = "compra" if direcao == 1 else "venda"
            alinhado_doador = (sinal_direcao_str == "compra" and contexto_doador_obj.risk_appetite == "risk-on") or (
                sinal_direcao_str == "venda" and contexto_doador_obj.risk_appetite == "risk-off"
            )

        barras_restantes_doador = _filtrar_dia_doador(
            df_dia_doador, horario_equivalente=horario_entrada, criterios=criterios,
            atr_referencia=atr_referencia, direcao_referencia=direcao_referencia,
            barras_restantes_referencia=barras_restantes_referencia,
            risk_appetite_referencia=risk_appetite_referencia, alinhado_referencia=alinhado_referencia,
            risk_appetite_doador=risk_appetite_doador, alinhado_doador=alinhado_doador,
        )
        if barras_restantes_doador is None:
            continue

        barras_ate_doador = _barras_ate_horario_equivalente(df_dia_doador, horario_entrada, criterios.tolerancia_horario_barras)
        close_referencia_doador = float(barras_ate_doador["Close"].iloc[-1])

        traduzida = _traduzir_trajetoria(
            barras_restantes_doador, close_referencia_doador, preco_entrada, metodologia=metodologia,
        )
        resultado = _avaliar_trajetoria(
            traduzida, direcao=direcao, preco_entrada=preco_entrada, nivel_stop=nivel_stop,
            preco_alvo=preco_alvo, max_barras_holding=max_barras_holding,
            tamanho_fracao_capital=tamanho_fracao_capital, capital_referencia=capital_referencia,
            custo_pontos=custo_pontos, slippage_pontos=slippage_pontos,
        )
        if resultado["resultado_capital"] is None:
            continue

        resultados_aditivos.append(resultado)
        dias_usados.append(
            DiaDoadorUsado(
                data=dia_doador.isoformat(), distancia_dias_calendario=int((dia_entrada_norm - dia_doador).days),
                risk_appetite=risk_appetite_doador or "desconhecido", alinhado_ao_contexto=bool(alinhado_doador),
                motivo_saida_contrafactual=resultado["motivo_saida"],
                resultado_capital_contrafactual=resultado["resultado_capital"],
            )
        )

    n = len(resultados_aditivos)
    classificacao = classificar_n(n)

    avisos: list[str] = []
    if classificacao == NAO_AVALIAVEL:
        avisos.append(f"N={n} dias comparaveis -- abaixo do minimo exploratorio ({LIMIAR_NAO_AVALIAVEL}). NAO_AVALIAVEL.")
        return ResultadoMonteCarloIntraday(
            metodologia=metodologia, classificacao_amostra=classificacao, n_dias_comparaveis=n,
            probabilidade_resultado_positivo=None, intervalo_confianca_clopper_pearson=None,
            ressalva_intervalo_confianca=None,
            resultado_real_observado={"motivo_saida": motivo_saida_real, "resultado_capital": resultado_capital_real},
            percentil_representatividade=None, distribuicao_motivo_saida={}, dias_doadores_utilizados=dias_usados,
            avisos=avisos,
        )

    if classificacao == EXPLORATORIO:
        avisos.append(
            f"N={n} dias comparaveis -- MINIMO EXPLORATORIO, NAO e amostra estatisticamente robusta. "
            "Tratar como indicio direcional, nunca como evidencia conclusiva."
        )
    else:
        avisos.append(f"N={n} dias comparaveis -- leitura mais consistente, mas AINDA NAO e prova estatistica.")

    k = sum(1 for r in resultados_aditivos if r["resultado_capital"] > 0)
    probabilidade = k / n
    ic = intervalo_confianca_clopper_pearson(k, n, confianca=confianca)

    resultados_capital = [r["resultado_capital"] for r in resultados_aditivos]
    percentil = percentil_mid_rank(resultado_capital_real, resultados_capital, maior_e_melhor=True)

    distribuicao_motivo: dict[str, int] = {}
    for r in resultados_aditivos:
        distribuicao_motivo[r["motivo_saida"]] = distribuicao_motivo.get(r["motivo_saida"], 0) + 1

    distancias = [d.distancia_dias_calendario for d in dias_usados]
    concentracao = {
        "distancia_min_dias": min(distancias) if distancias else None,
        "distancia_max_dias": max(distancias) if distancias else None,
        "distancia_media_dias": float(np.mean(distancias)) if distancias else None,
        "fracao_dentro_de_10_dias": (sum(1 for d in distancias if d <= 10) / n) if n else None,
    }
    if concentracao["fracao_dentro_de_10_dias"] is not None and concentracao["fracao_dentro_de_10_dias"] > 0.7:
        avisos.append(
            f"{concentracao['fracao_dentro_de_10_dias']:.0%} dos dias doadores estao concentrados nos ultimos "
            "10 dias de calendario -- baixa diversidade de regime, NAO tratar como independencia real entre "
            "observacoes mesmo com N nominal maior."
        )

    return ResultadoMonteCarloIntraday(
        metodologia=metodologia, classificacao_amostra=classificacao, n_dias_comparaveis=n,
        probabilidade_resultado_positivo=probabilidade, intervalo_confianca_clopper_pearson=ic,
        ressalva_intervalo_confianca=RESSALVA_IC_OBRIGATORIA,
        resultado_real_observado={"motivo_saida": motivo_saida_real, "resultado_capital": resultado_capital_real},
        percentil_representatividade=percentil, distribuicao_motivo_saida=distribuicao_motivo,
        dias_doadores_utilizados=dias_usados, concentracao_temporal=concentracao, avisos=avisos,
    )


@dataclass
class ResultadoMonteCarloComSensibilidade:
    """Par aditiva+multiplicativa SEMPRE junto, mas SEMPRE separado --
    nunca combinar os 2 números num resumo único (especificacao v3,
    secao 1 e 9: "nunca combinar os resultados com a metodologia
    aditiva... nao utilizar o resultado multiplicativo como numero
    principal")."""

    principal_aditiva: ResultadoMonteCarloIntraday
    sensibilidade_multiplicativa: ResultadoMonteCarloIntraday


def executar_montecarlo_bar_a_barra_com_sensibilidade(
    df_win: pd.DataFrame, **kwargs
) -> ResultadoMonteCarloComSensibilidade:
    """Roda `executar_montecarlo_bar_a_barra` 2x -- 1x com a
    metodologia aditiva (PRINCIPAL) e 1x com a multiplicativa
    (SENSIBILIDADE SECUNDARIA) -- sobre o MESMO conjunto de doadores
    comparaveis (a selecao de doadores nao depende de qual metodo de
    traducao de preco sera usado depois, so dos filtros de
    comparabilidade). `**kwargs` -- mesmos parametros de
    `executar_montecarlo_bar_a_barra`, exceto `metodologia` (fixado
    aqui para garantir que as 2 chamadas sejam o par correto)."""
    kwargs.pop("metodologia", None)
    principal = executar_montecarlo_bar_a_barra(df_win, metodologia="aditiva", **kwargs)
    sensibilidade = executar_montecarlo_bar_a_barra(df_win, metodologia="multiplicativa", **kwargs)
    return ResultadoMonteCarloComSensibilidade(principal_aditiva=principal, sensibilidade_multiplicativa=sensibilidade)
