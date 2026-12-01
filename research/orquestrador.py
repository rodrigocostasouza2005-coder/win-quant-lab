"""
Orquestrador de pesquisa ponta-a-ponta (missao "WIN QUANT LAB --
STRUCTURAL EVOLUTION", 2026-12-01): fecha o loop que faltava no
`agents/research_agent.py` -- aquele agente SUGERE a proxima familia
(com justificativa), mas deliberadamente nunca roda o backtest, nunca
avalia o estado formal, nunca grava o resultado (ver docstring de
`agents/research_agent.py`, secao "Limites"). Este modulo e o unico
lugar do projeto que faz essa ponte, de forma explicita e auditavel --
nao foi colocado dentro do proprio `research_agent.py` para preservar
a responsabilidade unica documentada daquele modulo (sugestao
supervisionada) separada da execucao real de backtest.

## O que este modulo FAZ

`executar_proxima_pesquisa()`:
  1. Chama `agents.research_agent.sugerir_proxima_pesquisa()`.
  2. Se nao houver familia acionavel, retorna isso explicitamente --
     NUNCA inventa uma pesquisa so para ter o que fazer.
  3. Se houver, roda o backtest REAL da familia sugerida, reusando
     EXATAMENTE o mesmo motor generico que todas as 5 familias ja
     tentadas usaram (`engine.backtest.run_backtest(estrategia_win=...)`,
     o mesmo parametro ja usado manualmente em cada Fase 4/4b/4c/4d) --
     nao existe um caminho de codigo paralelo/novo para "rodar
     backtest", so a reutilizacao do que ja era produzido a mao.
  4. Monta `engine.strategy_state.CriteriosEstrategia` a partir do
     resultado REAL (nunca de numero inventado -- ver secao "Criterios
     nao computaveis hoje" abaixo para o que fica `None` e por que).
  5. Chama `engine.strategy_state.avaliar_estado`.
  6. Grava um novo registro em `engine.research_memory`, no MESMO
     schema dos registros existentes (`data/processed/research_memory.json`).
  7. Retorna um `ResultadoPesquisa` estruturado (familia, estado
     resultante, metricas, justificativa linha a linha).

## Criterios nao computaveis hoje (ficam `None`, nunca inventados)

- `oos_degradou`: todos os splits in-sample/out-of-sample registrados
  na memoria real (ver `data/processed/research_memory.json`, ex.
  experimentos #3/#4/#7) usam um PONTO DE CORTE escolhido caso a caso
  (nao uma razao fixa tipo "ultimos 30%") e um julgamento qualitativo
  sobre "degradou de forma relevante" -- isso foi feito a mao em cada
  Fase anterior, nunca existiu como funcao reutilizavel e revisada.
  Automatizar esse julgamento agora, sem revisao humana do metodo,
  seria inventar uma metodologia nova por conta propria -- exatamente
  o tipo de numero fabricado que a missao pede para evitar. Fica
  `None` explicitamente.
- `parametro_robusto`: mesma razao -- a analise de sensibilidade
  registrada em cada experimento (variar 1 parametro por vez e julgar
  "suave" vs. "caotico") tambem foi feita a mao, sem funcao
  reutilizavel. Fica `None`.

Consequencia pratica (por design, nao por limitacao escondida):
com `oos_degradou=None` e `parametro_robusto=None`, os criterios `c5`
e `c6` do Gate 3 de `avaliar_estado` NUNCA passam automaticamente --
ou seja, este orquestrador, por construcao, NUNCA pode produzir uma
promocao a PAPER_TRADING sozinho. Isso e intencional e desejado (ver
regra do Rodrigo: "nao promover estado manualmente, so avaliar_estado
sobre criterios reais").

## O que este modulo NUNCA faz (mesmas garantias de `agents/research_agent.py`)

- Nao implementa estrategia nova (so instancia classes que JA existem
  em `agents/strategy.py`).
- Nao toca o motor de execucao continua do paper trading (modulo de
  "engine" responsavel por isso, fora deste arquivo) nem nenhum
  arquivo de estado ao vivo (`data/processed/paper_trading_*`) -- ver
  `tests/test_seguranca_pesquisa_isolada.py` (checa isso por
  AST/grep, inclusive contra o nome literal do modulo proibido).
- Nao altera limiares de `engine/strategy_state.py`.
- Nao promove estado manualmente -- o estado vem SEMPRE de
  `avaliar_estado` rodando sobre numeros reais.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from agents.research_agent import CATALOGO_FAMILIAS, FamiliaCandidata, sugerir_proxima_pesquisa
from agents.strategy import (
    EstrategiaBreakoutFalseBreakout,
    EstrategiaMeanReversion,
    EstrategiaMomentumAbsoluto,
    EstrategiaSinal,
    EstrategiaTrendFollowingMediasMoveis,
    EstrategiaVolatilityExpansion,
)
from engine.backtest import CUSTO_FIXO_PONTOS, SLIPPAGE_PONTOS, ResultadoBacktest, run_backtest
from engine.metrics import (
    expectancy,
    max_drawdown,
    profit_factor,
    sharpe_ratio,
    sortino_ratio,
    win_rate,
    win_rate_ic95_wilson,
)
from engine.montecarlo import run_montecarlo
from engine.position_manager import MAX_BARRAS_HOLDING, MULTIPLICADOR_ATR_STOP
from engine.research_memory import registrar_experimento
from engine.strategy_state import AvaliacaoEstado, CriteriosEstrategia, EstadoEstrategia, avaliar_estado

_PROJETO_RAIZ = Path(__file__).resolve().parent.parent

try:
    from agents.risk_agent import RISCO_POR_OPERACAO
except ImportError:  # pragma: no cover -- defensivo, nao esperado
    RISCO_POR_OPERACAO = 0.01


# --- Fabricas de estrategia: SO instanciam classes que JA EXISTEM em
# agents/strategy.py, com os parametros de PRODUCAO (defaults do
# construtor) -- nenhum parametro novo e inventado aqui. `orb_opening_range_breakout`
# deliberadamente NAO tem fabrica (ver `agents/research_agent.py`,
# entrada bloqueada do catalogo): nao existe `EstrategiaORB` implementada
# e este orquestrador nao implementa estrategia nova.
FABRICAS_ESTRATEGIA: dict[str, type[EstrategiaSinal]] = {
    "breakout_false_breakout": EstrategiaBreakoutFalseBreakout,
    "mean_reversion_zscore": EstrategiaMeanReversion,
    "trend_following_medias_moveis": EstrategiaTrendFollowingMediasMoveis,
    "volatility_expansion_contraction": EstrategiaVolatilityExpansion,
    "momentum_absoluto": EstrategiaMomentumAbsoluto,
}


@dataclass
class ResultadoPesquisa:
    """Saida estruturada de `executar_proxima_pesquisa` -- esta e a
    "fonte de verdade" sobre o que aconteceu; texto narrativo (ex. uma
    secao nova em `docs/research_log.md`) pode ser gerado A PARTIR
    disto depois, nunca o contrario."""

    familia: str | None
    executou_backtest: bool
    estado_formal: EstadoEstrategia | None = None
    criterios: CriteriosEstrategia | None = None
    avaliacao: AvaliacaoEstado | None = None
    id_registro: int | None = None
    metricas: dict | None = None
    justificativa: list[str] = field(default_factory=list)


def _buscar_familia_candidata(nome: str, catalogo: list[FamiliaCandidata]) -> FamiliaCandidata | None:
    for f in catalogo:
        if f.nome == nome:
            return f
    return None


def _versao_codigo_atual() -> str:
    """Hash curto do commit HEAD do worktree -- mesma convencao dos
    registros existentes (`versao_codigo` em `data/processed/research_memory.json`).
    Se o git nao estiver disponivel por algum motivo, registra isso
    explicitamente em vez de inventar um hash."""
    try:
        saida = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=_PROJETO_RAIZ,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        hash_curto = saida.stdout.strip()
        sujo = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=_PROJETO_RAIZ,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        sufixo = "+alteracoes_nao_commitadas" if sujo else ""
        return f"{hash_curto}{sufixo}" if hash_curto else "git_indisponivel"
    except Exception:
        return "git_indisponivel (nao foi possivel resolver HEAD)"


def _descrever_periodo(trades: pd.DataFrame) -> str:
    if trades.empty:
        return "sem trades gerados no periodo historico disponivel (ver resultado_resumo.motivo)"
    data_min = trades["data_entrada"].min()
    data_max = trades["data_saida"].max()
    return f"{data_min} a {data_max} (periodo real coberto pelos {len(trades)} trades), diario, 6 ativos"


def _extrair_parametros(estrategia: EstrategiaSinal) -> dict:
    """Parametros especificos da estrategia (atributos do construtor) +
    parametros GENERICOS de execucao do backtest (stop/holding/risco),
    para o registro ficar no mesmo formato dos experimentos anteriores
    (que sempre incluiam ambos -- ver experimentos #4-#7 em
    data/processed/research_memory.json)."""
    parametros_estrategia = {k: v for k, v in vars(estrategia).items()}
    parametros_execucao = {
        "multiplicador_atr_stop": MULTIPLICADOR_ATR_STOP,
        "max_barras_holding": MAX_BARRAS_HOLDING,
        "risco_por_operacao": RISCO_POR_OPERACAO,
        "custo_fixo_pontos": CUSTO_FIXO_PONTOS,
        "slippage_pontos": SLIPPAGE_PONTOS,
    }
    return {**parametros_estrategia, **parametros_execucao}


def _montar_criterios(resultado_bt: ResultadoBacktest) -> CriteriosEstrategia:
    trades = resultado_bt.trades
    capital_inicial = resultado_bt.capital_inicial
    equity_curve = resultado_bt.equity_curve

    n_trades = int(len(trades))
    wr = win_rate(trades)
    acertos = int((trades["resultado_capital"] > 0).sum()) if not trades.empty else 0
    ic95 = win_rate_ic95_wilson(acertos, n_trades)

    montecarlo_p5 = None
    if not trades.empty:
        mc = run_montecarlo(trades, capital_inicial)
        montecarlo_p5 = mc.percentis_retorno()[5]

    return CriteriosEstrategia(
        n_trades=n_trades,
        win_rate=wr,
        win_rate_ic95=ic95,
        profit_factor=profit_factor(trades),
        expectancy=expectancy(trades),
        max_drawdown=max_drawdown(equity_curve),
        sharpe=sharpe_ratio(trades, capital_inicial, equity_curve),
        sortino=sortino_ratio(trades, capital_inicial, equity_curve),
        montecarlo_retorno_p5=montecarlo_p5,
        # Nao computaveis hoje sem inventar metodologia nova -- ver
        # docstring do modulo, secao "Criterios nao computaveis hoje".
        oos_degradou=None,
        parametro_robusto=None,
        # Pipeline generico (engine.backtest.run_backtest + WinAgent) e
        # IDENTICO ao ja auditado para as 5 familias anteriores -- so a
        # EstrategiaSinal injetada muda, o resto do fluxo de deteccao/
        # entrada/saida e o mesmo codigo ja revisado para look-ahead.
        look_ahead_confirmado_ausente=True,
    )


_NOME_ESTADO_REGISTRO = {
    EstadoEstrategia.RESEARCH: "RESEARCH_amostra_insuficiente",
    EstadoEstrategia.BACKTEST: "BACKTEST",
    EstadoEstrategia.VALIDATION: "VALIDATION_nao_promovida",
    EstadoEstrategia.REJECTED: "REJECTED",
    EstadoEstrategia.PAPER_TRADING: "PAPER_TRADING",
    EstadoEstrategia.APPROVED: "APPROVED",
    EstadoEstrategia.QUARANTINED: "QUARANTINED",
}


def _montar_resultado_resumo(criterios: CriteriosEstrategia, avaliacao: AvaliacaoEstado, trades: pd.DataFrame) -> dict:
    resumo: dict = {
        "estado_formal": avaliacao.estado.value,
        "n_trades": criterios.n_trades,
        "win_rate": criterios.win_rate,
        "win_rate_ic95_wilson": list(criterios.win_rate_ic95),
        "profit_factor": criterios.profit_factor,
        "expectancy_capital": criterios.expectancy,
        "max_drawdown": criterios.max_drawdown,
        "sharpe_ratio_anualizado": criterios.sharpe,
        "sortino_ratio_anualizado": criterios.sortino,
        "montecarlo_retorno_p5": criterios.montecarlo_retorno_p5,
        "out_of_sample": None,
        "sensibilidade_parametro": None,
        "nota_criterios_nao_avaliados": (
            "oos_degradou e parametro_robusto NAO foram avaliados nesta execucao automatizada "
            "(research/orquestrador.py) -- requerem metodologia de split/sensibilidade que so "
            "existe hoje como trabalho manual caso a caso (ver experimentos anteriores), nao como "
            "funcao reutilizavel revisada. Consequencia: esta avaliacao nunca promove a PAPER_TRADING "
            "por construcao (Gate 3 de engine.strategy_state.avaliar_estado exige ambos)."
        ),
        "criterios_promocao": avaliacao.criterios,
    }
    if not trades.empty:
        resumo["distribuicao_motivo_saida"] = trades["motivo_saida"].value_counts().to_dict()
    resumo["justificativa_avaliar_estado"] = list(avaliacao.justificativa)
    return resumo


def executar_proxima_pesquisa(
    dados: dict[str, pd.DataFrame] | None = None,
    catalogo: list[FamiliaCandidata] | None = None,
) -> ResultadoPesquisa:
    """Ponto de entrada unico deste modulo -- roda a proxima pesquisa
    sugerida, de ponta a ponta, OU retorna honestamente que nao ha
    familia acionavel. `dados`/`catalogo` existem so para testes
    (injetar historico sintetico / catalogo isolado), mesma convencao
    de `engine.backtest.run_backtest` e `agents.research_agent.sugerir_proxima_pesquisa`."""
    sugestao = sugerir_proxima_pesquisa(catalogo=catalogo)

    if sugestao.familia_sugerida is None:
        return ResultadoPesquisa(
            familia=None,
            executou_backtest=False,
            justificativa=list(sugestao.justificativa),
        )

    familia = sugestao.familia_sugerida
    fabrica = FABRICAS_ESTRATEGIA.get(familia)

    if fabrica is None:
        justificativa = list(sugestao.justificativa) + [
            f"Familia '{familia}' foi sugerida pelo catalogo, mas nao ha classe EstrategiaSinal "
            "correspondente implementada em agents/strategy.py (ou nao ha fabrica registrada em "
            "research/orquestrador.py.FABRICAS_ESTRATEGIA) -- nao e possivel rodar backtest. "
            "Implementar uma estrategia nova e decisao/trabalho humano, fora do escopo deste "
            "orquestrador (que so executa backtests de estrategias JA existentes)."
        ]
        return ResultadoPesquisa(familia=familia, executou_backtest=False, justificativa=justificativa)

    estrategia = fabrica()
    resultado_bt = run_backtest(dados=dados, estrategia_win=estrategia)

    criterios = _montar_criterios(resultado_bt)
    avaliacao = avaliar_estado(criterios)
    resultado_resumo = _montar_resultado_resumo(criterios, avaliacao, resultado_bt.trades)

    familia_candidata = _buscar_familia_candidata(familia, catalogo if catalogo is not None else CATALOGO_FAMILIAS)
    descricao = familia_candidata.descricao if familia_candidata else familia
    justificativa_catalogo = familia_candidata.justificativa if familia_candidata else ""

    hipotese = (
        f"[Execucao automatizada via research/orquestrador.py] {descricao} Justificativa de catalogo: "
        f"{justificativa_catalogo} Parametros de producao (defaults do construtor em agents/strategy.py), "
        "sem ajuste pos-hoc com base no resultado."
    )

    id_registro = registrar_experimento(
        hipotese=hipotese,
        familia=familia,
        parametros=_extrair_parametros(estrategia),
        dataset_periodo=_descrever_periodo(resultado_bt.trades),
        versao_codigo=_versao_codigo_atual(),
        resultado_resumo=resultado_resumo,
        estado=_NOME_ESTADO_REGISTRO.get(avaliacao.estado, avaliacao.estado.value),
        motivo_decisao="\n".join(avaliacao.justificativa),
    )

    justificativa = list(sugestao.justificativa) + list(avaliacao.justificativa) + [
        f"Registrado em engine.research_memory como experimento #{id_registro}."
    ]

    return ResultadoPesquisa(
        familia=familia,
        executou_backtest=True,
        estado_formal=avaliacao.estado,
        criterios=criterios,
        avaliacao=avaliacao,
        id_registro=id_registro,
        metricas=resultado_resumo,
        justificativa=justificativa,
    )


if __name__ == "__main__":
    resultado = executar_proxima_pesquisa()
    print(f"Familia: {resultado.familia}")
    print(f"Executou backtest: {resultado.executou_backtest}")
    if resultado.estado_formal is not None:
        print(f"Estado formal: {resultado.estado_formal.value}")
        print(f"Registro: #{resultado.id_registro}")
    print()
    for linha in resultado.justificativa:
        print(f"- {linha}")
