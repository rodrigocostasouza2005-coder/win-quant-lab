"""
Portfolio Manager + Risk Engine agregado (Fase 5 do roadmap,
`docs/roadmap_autonomia_2026-11-29.md`, secao 5): distribui capital entre
"bots" (1 bot = 1 estrategia/familia rodando), evita concentracao,
identifica correlacao entre estrategias, controla exposicao agregada,
decide caixa vs. operar.

## Escopo ajustado honestamente (ver docs/fase4b_trend_following_2026-11-29.md)

A premissa original da Fase 5 ("2+ estrategias em estados diferentes,
uma possivelmente em PAPER_TRADING") NAO se confirmou depois de 3
tentativas reais de familia de estrategia (breakout=VALIDATION,
mean_reversion=REJECTED, trend_following=RESEARCH) -- nenhuma chegou a
PAPER_TRADING. Este modulo e construido e TESTADO com estrategias
SINTETICAS (prova que a LOGICA de alocacao/risco agregado funciona),
e integrado com a UNICA estrategia real viva hoje (breakout) -- que,
corretamente, recebe ZERO alocacao de capital real porque ainda nao
atingiu um estado elegivel. Isto NAO e um bug nem uma limitacao do
Portfolio Manager -- e a prova de que o gate de seguranca funciona: o
sistema se RECUSA a alocar capital (mesmo ficticio) para uma estrategia
que ainda nao passou pelos criterios de promocao da Fase 3.

## Responsabilidade

Dado um conjunto de "bots" (1 por estrategia/familia) com seu
`EstadoEstrategia` (Fase 3) e, opcionalmente, series de retorno por
trade, decidir: (a) quais bots sao ELEGIVEIS para receber capital real
(simulado), (b) como distribuir o capital entre os elegiveis sem
concentrar demais em 1 so e sem superexpor a 2 bots fortemente
correlacionados, (c) quanto fica em caixa.

## Limites (o que este modulo NUNCA faz)

- Nao decide o `EstadoEstrategia` de nenhum bot (isso e
  `engine/strategy_state.py`, Fase 3).
- Nao executa trade nenhum -- so retorna uma decisao de alocacao
  (fracao de capital por bot + caixa), com justificativa.
- Nao promove nem reduz o `EstadoEstrategia` de um bot que degrada --
  isso fica para uma extensao futura (ver secao de limitacoes do doc
  da Fase 5) que reavaliaria o estado via `engine/strategy_state.py` e
  so DEPOIS re-chamaria este modulo com o estado atualizado.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from engine.strategy_state import EstadoEstrategia

ESTADOS_ELEGIVEIS_ALOCACAO = frozenset({EstadoEstrategia.PAPER_TRADING, EstadoEstrategia.APPROVED})
"""So bots nesses 2 estados recebem capital real (simulado) -- VALIDATION,
BACKTEST, RESEARCH, REJECTED e QUARANTINED NUNCA recebem capital, por
design (nao e uma lista ajustavel por conveniencia)."""

FRACAO_MAXIMA_POR_BOT_PADRAO = 0.5
"""Limite de concentracao: nenhum bot individual pode receber mais que
50% do capital total alocavel, mesmo se for o unico elegivel com folga
de capital -- evita concentracao extrema (item explicito do roadmap:
"evita concentracao")."""

LIMIAR_CORRELACAO_ALTA_PADRAO = 0.7
"""Correlacao (Pearson) de retorno por trade acima deste limiar entre 2
bots e tratada como "alta" -- a exposicao COMBINADA dos 2 e reduzida
(ver `_fator_penalidade_correlacao`), porque 2 estrategias altamente
correlacionadas nao diversificam risco de verdade, mesmo sendo 2 "bots"
nominalmente diferentes."""

EXPOSICAO_AGREGADA_MAXIMA_PADRAO = 0.8
"""Fracao MAXIMA do capital total que pode estar alocada a bots
simultaneamente (o resto fica em caixa por construcao) -- mantem um
buffer de caixa minimo mesmo com todos os bots elegiveis operando no
maximo permitido (item do roadmap: "controla exposicao agregada",
"decide caixa vs. operar")."""


@dataclass
class Bot:
    id: str
    familia: str
    estado: EstadoEstrategia
    retornos_por_trade: pd.Series | None = None
    """Serie de `resultado_capital` por trade (ou fracao de retorno) --
    usada so para calcular correlacao entre bots elegiveis. Opcional --
    sem ela, a correlacao simplesmente nao e avaliada para aquele bot."""

    @property
    def elegivel(self) -> bool:
        return self.estado in ESTADOS_ELEGIVEIS_ALOCACAO


@dataclass
class DecisaoAlocacao:
    fracao_por_bot: dict[str, float] = field(default_factory=dict)
    fracao_caixa: float = 1.0
    justificativa: list[str] = field(default_factory=list)
    correlacoes_altas_detectadas: list[tuple[str, str, float]] = field(default_factory=list)


def calcular_correlacoes(bots: list[Bot]) -> pd.DataFrame:
    """Correlacao (Pearson) par-a-par dos retornos por trade entre bots
    que tem `retornos_por_trade` preenchido -- usa `.corr()` sobre as
    series alinhadas por POSICAO (nao por data -- bots podem ter numero
    de trades diferente e em datas diferentes; correlacionar por posicao
    e uma simplificacao documentada, nao um alinhamento temporal real).
    Bots sem retorno preenchido ficam de fora da matriz."""
    series = {b.id: b.retornos_por_trade for b in bots if b.retornos_por_trade is not None and len(b.retornos_por_trade) > 1}
    if len(series) < 2:
        return pd.DataFrame()
    n_min = min(len(s) for s in series.values())
    df = pd.DataFrame({bot_id: s.iloc[:n_min].reset_index(drop=True) for bot_id, s in series.items()})
    return df.corr()


def _fator_penalidade_correlacao(bot_id: str, correlacoes: pd.DataFrame, limiar: float) -> float:
    """Retorna um fator de 0 a 1 para multiplicar a fracao alocada a
    `bot_id` -- 1.0 (sem penalidade) se nenhuma correlacao com outro bot
    elegivel supera `limiar`; cai proporcionalmente conforme a maior
    correlacao encontrada (ex: correlacao 1.0 com outro bot -> fator 0.5,
    ou seja, a exposicao combinada dos 2 fica equivalente a 1 bot so)."""
    if correlacoes.empty or bot_id not in correlacoes.columns:
        return 1.0
    outras = correlacoes[bot_id].drop(labels=[bot_id], errors="ignore")
    if outras.empty:
        return 1.0
    maior_correlacao = outras.abs().max()
    if maior_correlacao <= limiar:
        return 1.0
    # interpolacao linear simples: no limiar, fator=1.0; em correlacao=1.0, fator=0.5
    excesso = (maior_correlacao - limiar) / (1.0 - limiar) if limiar < 1.0 else 0.0
    return float(1.0 - 0.5 * excesso)


def alocar_capital(
    bots: list[Bot],
    fracao_maxima_por_bot: float = FRACAO_MAXIMA_POR_BOT_PADRAO,
    limiar_correlacao_alta: float = LIMIAR_CORRELACAO_ALTA_PADRAO,
    exposicao_agregada_maxima: float = EXPOSICAO_AGREGADA_MAXIMA_PADRAO,
) -> DecisaoAlocacao:
    """Decide a fracao de capital (0-1) alocada a cada bot ELEGIVEL +
    fracao em caixa. Baseline deliberadamente SIMPLES (equal-weight entre
    elegiveis, com os 2 limites de seguranca acima) -- um alocador mais
    sofisticado (ex: por volatilidade/Sharpe de cada bot) e uma extensao
    futura, nao desta fase (ver limitacoes do doc da Fase 5)."""
    justificativa: list[str] = []
    elegiveis = [b for b in bots if b.elegivel]
    nao_elegiveis = [b for b in bots if not b.elegivel]

    for b in nao_elegiveis:
        justificativa.append(f"Bot '{b.id}' ({b.familia}): estado {b.estado.value} -- NAO elegivel, 0% alocado.")

    if not elegiveis:
        justificativa.append(
            "Nenhum bot elegivel (nenhum em PAPER_TRADING ou APPROVED) -- 100% do capital em caixa. "
            "Isto e o comportamento CORRETO quando nenhuma estrategia passou pelos criterios de promocao "
            "da Fase 3 (engine/strategy_state.py), nao uma falha do Portfolio Manager."
        )
        return DecisaoAlocacao(fracao_por_bot={}, fracao_caixa=1.0, justificativa=justificativa)

    correlacoes = calcular_correlacoes(elegiveis)
    correlacoes_altas: list[tuple[str, str, float]] = []
    if not correlacoes.empty:
        for i, id_a in enumerate(correlacoes.columns):
            for id_b in correlacoes.columns[i + 1 :]:
                valor = correlacoes.loc[id_a, id_b]
                if abs(valor) > limiar_correlacao_alta:
                    correlacoes_altas.append((id_a, id_b, float(valor)))
                    justificativa.append(
                        f"Correlacao ALTA detectada entre '{id_a}' e '{id_b}' ({valor:.2f} > {limiar_correlacao_alta}) "
                        "-- exposicao combinada dos 2 reduzida para evitar concentracao de risco disfarcada."
                    )

    fracao_base = exposicao_agregada_maxima / len(elegiveis)
    fracao_base = min(fracao_base, fracao_maxima_por_bot)

    fracao_por_bot: dict[str, float] = {}
    for b in elegiveis:
        fator = _fator_penalidade_correlacao(b.id, correlacoes, limiar_correlacao_alta)
        fracao_final = fracao_base * fator
        fracao_por_bot[b.id] = fracao_final
        justificativa.append(
            f"Bot '{b.id}' ({b.familia}): estado {b.estado.value} -- elegivel, alocado {fracao_final:.1%} "
            f"(base {fracao_base:.1%}{', penalizado por correlacao' if fator < 1.0 else ''})."
        )

    fracao_total = sum(fracao_por_bot.values())
    fracao_caixa = max(0.0, 1.0 - fracao_total)
    justificativa.append(
        f"Exposicao agregada total: {fracao_total:.1%} (limite {exposicao_agregada_maxima:.1%}) -- "
        f"{fracao_caixa:.1%} em caixa."
    )

    return DecisaoAlocacao(
        fracao_por_bot=fracao_por_bot,
        fracao_caixa=fracao_caixa,
        justificativa=justificativa,
        correlacoes_altas_detectadas=correlacoes_altas,
    )
