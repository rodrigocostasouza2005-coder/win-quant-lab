"""
Sistema de estados de estrategia: RESEARCH -> BACKTEST -> VALIDATION ->
PAPER_TRADING -> APPROVED / REJECTED / QUARANTINED.

Fase 3 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 5, "Fase
3"): formaliza, como estado explicito e auditavel, o ciclo que uma
estrategia deveria atravessar antes de qualquer decisao de producao --
em vez de "virar codigo de producao e pronto", que e o que aconteceu com
o setup de breakout/false breakout na V1 (nunca passou por este ciclo
formalmente).

## Semantica dos estados (importante: sao estados de ONDE A ESTRATEGIA
ESTA, nao "proxima etapa recomendada")

- RESEARCH: hipotese existe, mas sem amostra minima ou sem auditoria de
  look-ahead confirmada -- ainda nao e seguro nem ler os numeros.
- BACKTEST: passou do minimo (N trades, custos/slippage reais, sem
  look-ahead) -- os numeros existem e sao confiaveis para leitura, mas
  ainda nao foram submetidos ao escrutinio estatistico mais profundo.
- VALIDATION: passou pelo escrutinio (OOS, benchmark, sensibilidade de
  parametro, Monte Carlo) -- pode PERMANECER aqui indefinidamente se nao
  convencer nos criterios de promocao (nao e um estado de transicao
  instantanea, e um estado de repouso legitimo para "ainda nao
  comprovado, mas tambem nao decisivamente invalidado").
- PAPER_TRADING: promovido para execucao continua em modo sombra (Fase 7
  do roadmap -- scheduler/execucao continua). NAO alcancavel so por
  numeros de backtest, por mais bons que sejam -- exige a infraestrutura
  de execucao continua que ainda nao existe neste projeto.
- APPROVED: passou por um periodo de paper trading real com resultado
  satisfatorio (NAO alcancavel hoje -- depende de PAPER_TRADING existir
  primeiro).
- REJECTED: falha decisiva (expectancy <= 0, profit factor <= 1.0, ou
  degradacao severa fora da amostra) -- a estrategia NAO deveria operar.
- QUARANTINED: esteve em PAPER_TRADING/APPROVED e degradou depois --
  tambem nao alcancavel hoje (nada neste projeto chegou a esses estados
  ainda).

## Por que isso NAO e so uma lista de "se/senao" arbitraria

Os limiares abaixo (`N_MINIMO_BACKTEST`, `N_MINIMO_VALIDACAO`,
`PROFIT_FACTOR_MINIMO_VALIDACAO`, etc.) sao escolhas razoaveis e
documentadas (ver docstring de cada constante), NAO valores ajustados a
posteriori para que o breakout atual passe ou falhe de um jeito
especifico -- foram definidos ANTES de decidir qual estado o breakout
atual recebe, e aplicados sem excecao (ver
`docs/fase3_sistema_estados_2026-11-29.md` para a ordem real dos
eventos: criterios definidos primeiro, depois aplicados).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class EstadoEstrategia(str, Enum):
    RESEARCH = "RESEARCH"
    BACKTEST = "BACKTEST"
    VALIDATION = "VALIDATION"
    PAPER_TRADING = "PAPER_TRADING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    QUARANTINED = "QUARANTINED"


# --- Limiares de promocao (documentados individualmente) ---

N_MINIMO_BACKTEST = 30
"""Minimo de trades para qualquer leitura estatistica comecar a ter algum
sentido (regra pratica comum em avaliacao de estrategias quant e no uso
de aproximacoes assintoticas tipo CLT) -- abaixo disso, a estrategia fica
em RESEARCH independente do resultado nominal."""

N_MINIMO_VALIDACAO = 50
"""Limiar MAIS exigente que N_MINIMO_BACKTEST para considerar promocao a
PAPER_TRADING -- decisao de ser conservador: uma amostra de 30-49 trades
pode existir (BACKTEST), mas nao e suficiente para arriscar sequer modo
sombra continuo sem mais evidencia."""

PROFIT_FACTOR_MINIMO_VALIDACAO = 1.2
"""Exige margem relevante sobre o breakeven (1.0), nao so "positivo por
pouco" -- um PF entre 1.0 e 1.2 e estatisticamente indistinguivel de
sorte na maioria das amostras pequenas deste tamanho."""

PROFIT_FACTOR_LIMIAR_REJEICAO = 1.0
"""PF <= 1.0 (breakeven ou pior, depois de custos/slippage reais) e
reprovacao decisiva -- nao ha ambiguidade possivel aqui."""

MAX_DRAWDOWN_LIMIAR_VALIDACAO = -0.05
"""Drawdown maximo (equity marcada a mercado, fracao do capital) nao pode
superar -5% para considerar promocao -- limiar generoso dado que o risco
por operacao hoje e 1% fixo (ver nota de interpretacao na secao 6 do doc
da Fase 3: isto reflete o dimensionamento de risco conservador atual,
NAO prova de robustez da estrategia em si)."""


@dataclass
class CriteriosEstrategia:
    """Metricas de entrada para `avaliar_estado` -- pre-computadas pelo
    chamador (este modulo NAO roda backtest/Monte Carlo sozinho, para
    poder ser testado com numeros sinteticos sem depender de dados reais
    ou tempo de execucao)."""

    n_trades: int
    win_rate: float
    win_rate_ic95: tuple[float, float]
    profit_factor: float
    expectancy: float
    max_drawdown: float
    sharpe: float | None
    sortino: float | None
    montecarlo_retorno_p5: float | None
    oos_degradou: bool | None
    """True = out-of-sample piorou de forma relevante vs. in-sample (sinal
    de overfitting). False = nao degradou (pode ter melhorado ou ficado
    estavel). None = nao avaliado."""
    parametro_robusto: bool | None
    """True = sensibilidade de parametro nao mostrou comportamento
    caotico/descontinuo. False = fragil (resultado bom parece coincidir
    com 1 ponto exato de parametro). None = nao avaliado."""
    look_ahead_confirmado_ausente: bool
    """Deve vir de uma auditoria de codigo real (nao e calculavel so a
    partir de numeros) -- default inseguro é False."""


@dataclass
class AvaliacaoEstado:
    estado: EstadoEstrategia
    criterios: dict[str, bool | None] = field(default_factory=dict)
    justificativa: list[str] = field(default_factory=list)


def avaliar_estado(c: CriteriosEstrategia) -> AvaliacaoEstado:
    """Avalia os criterios objetivos, nesta ordem, e retorna o estado
    resultante com justificativa linha a linha (mesmo estilo de
    `agents/committee_agent.py::CommitteeAgent.decide`)."""
    justificativa: list[str] = []
    criterios: dict[str, bool | None] = {}

    # --- Gate 1: BACKTEST (minimo para numeros serem legiveis) ---
    passa_n_minimo_backtest = c.n_trades >= N_MINIMO_BACKTEST
    criterios["n_minimo_backtest"] = passa_n_minimo_backtest
    criterios["look_ahead_ausente"] = c.look_ahead_confirmado_ausente

    if not c.look_ahead_confirmado_ausente:
        justificativa.append(
            "REJECTED: look-ahead NAO confirmado como ausente -- nenhum numero abaixo e confiavel "
            "enquanto isso nao for auditado e corrigido."
        )
        return AvaliacaoEstado(EstadoEstrategia.REJECTED, criterios, justificativa)

    if not passa_n_minimo_backtest:
        justificativa.append(
            f"RESEARCH: {c.n_trades} trade(s) < minimo de {N_MINIMO_BACKTEST} para qualquer leitura "
            "estatistica ter sentido -- estrategia permanece em pesquisa, nao avaliada alem disso."
        )
        return AvaliacaoEstado(EstadoEstrategia.RESEARCH, criterios, justificativa)

    justificativa.append(
        f"BACKTEST: {c.n_trades} trades >= minimo de {N_MINIMO_BACKTEST}, look-ahead auditado como "
        "ausente -- numeros sao legiveis, segue para avaliacao de VALIDATION."
    )

    # --- Gate 2: reprovacao decisiva (REJECTED), antes de considerar promocao ---
    if c.profit_factor <= PROFIT_FACTOR_LIMIAR_REJEICAO or c.expectancy <= 0:
        justificativa.append(
            f"REJECTED: profit factor {c.profit_factor:.3f} <= {PROFIT_FACTOR_LIMIAR_REJEICAO:.2f} "
            f"ou expectancy {c.expectancy:+.4f} <= 0 -- reprovacao decisiva, nao e ambiguo."
        )
        return AvaliacaoEstado(EstadoEstrategia.REJECTED, criterios, justificativa)

    if c.oos_degradou is True:
        justificativa.append(
            "REJECTED: desempenho fora da amostra degradou de forma relevante em relacao ao "
            "in-sample -- sinal de overfitting, nao de estrategia robusta."
        )
        return AvaliacaoEstado(EstadoEstrategia.REJECTED, criterios, justificativa)

    justificativa.append(
        f"Profit factor {c.profit_factor:.3f} > {PROFIT_FACTOR_LIMIAR_REJEICAO:.2f} e expectancy "
        f"{c.expectancy:+.4f} > 0 -- sem reprovacao decisiva. Segue para criterios de promocao."
    )

    # --- Gate 3: criterios de promocao a PAPER_TRADING (todos obrigatorios) ---
    c1 = c.n_trades >= N_MINIMO_VALIDACAO
    c2 = c.profit_factor > PROFIT_FACTOR_MINIMO_VALIDACAO
    c3 = c.montecarlo_retorno_p5 is not None and c.montecarlo_retorno_p5 > 0
    c4 = c.max_drawdown >= MAX_DRAWDOWN_LIMIAR_VALIDACAO
    c5 = c.oos_degradou is False
    c6 = c.parametro_robusto is True

    criterios.update(
        {
            "n_minimo_validacao": c1,
            "profit_factor_com_margem": c2,
            "montecarlo_p5_positivo": c3,
            "max_drawdown_dentro_limite": c4,
            "oos_nao_degradou": c5,
            "parametro_robusto": c6,
        }
    )

    ic_lo, ic_hi = c.win_rate_ic95
    ic_exclui_50 = ic_hi < 0.5 or ic_lo > 0.5
    criterios["win_rate_ic95_exclui_50pct"] = ic_exclui_50
    justificativa.append(
        f"Win rate {c.win_rate:.2%}, IC95% Wilson [{ic_lo:.2%}, {ic_hi:.2%}] -- "
        + ("exclui 50%." if ic_exclui_50 else "INCLUI 50% (nao decisivo isoladamente, mas e um alerta "
           "de que a taxa de acerto por si so nao distingue a estrategia de uma moeda honesta).")
    )
    if c.sharpe is not None:
        justificativa.append(f"Sharpe anualizado (serie diaria): {c.sharpe:.3f}")
    if c.sortino is not None:
        justificativa.append(f"Sortino anualizado (serie diaria): {c.sortino:.3f}")

    criterios_promocao = [c1, c2, c3, c4, c5, c6]
    nomes_criterios = [
        f"n_trades >= {N_MINIMO_VALIDACAO} ({c.n_trades})",
        f"profit_factor > {PROFIT_FACTOR_MINIMO_VALIDACAO} ({c.profit_factor:.3f})",
        f"Monte Carlo retorno p5 > 0 ({c.montecarlo_retorno_p5!r})",
        f"max_drawdown >= {MAX_DRAWDOWN_LIMIAR_VALIDACAO:.2%} ({c.max_drawdown:.4%})",
        f"out-of-sample nao degradou ({c.oos_degradou!r})",
        f"parametro robusto na sensibilidade ({c.parametro_robusto!r})",
    ]
    for passou, nome in zip(criterios_promocao, nomes_criterios):
        justificativa.append(f"Criterio promocao VALIDATION->PAPER_TRADING: {nome} -> {'PASSA' if passou else 'FALHA'}")

    if all(criterios_promocao):
        justificativa.append(
            "Todos os criterios de promocao passam -- estrategia seria elegivel para PAPER_TRADING, "
            "mas a infraestrutura de execucao continua (Fase 7 do roadmap) NAO existe ainda neste "
            "projeto. Estado permanece VALIDATION (elegivel, nao promovida por falta de infraestrutura, "
            "nao por falha de criterio)."
        )
    else:
        falhas = [nome for passou, nome in zip(criterios_promocao, nomes_criterios) if not passou]
        justificativa.append(
            "Pelo menos 1 criterio de promocao falhou (" + "; ".join(falhas) + ") -- estrategia "
            "permanece em VALIDATION, NAO promovida a PAPER_TRADING. Isto NAO e REJECTED: nao houve "
            "reprovacao decisiva (profit factor e expectancy positivos, sem degradacao severa fora da "
            "amostra), so evidencia estatistica insuficiente para confiar em execucao continua ainda."
        )

    return AvaliacaoEstado(EstadoEstrategia.VALIDATION, criterios, justificativa)
