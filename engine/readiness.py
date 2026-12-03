"""
Painel de PRONTIDAO OPERACIONAL (missao 2026-12-03 -- "PREPARACAO PARA
OPERACAO REAL COM CAPITAL PEQUENO"): classifica cada familia do
catalogo (`agents.research_agent.CATALOGO_FAMILIAS`) numa das 4
classificacoes objetivas pedidas pelo Rodrigo, a partir SOMENTE de
dados reais ja registrados em `engine.research_memory` -- nunca uma
nota ou percentual de confianca inventado.

## Regra central (dele, nao minha)

"Nao quero notas artificiais ou um percentual de confianca inventado.
A classificacao deve ser objetiva." E: "Mesmo uma estrategia
classificada como validada em simulacao NAO estara automaticamente
autorizada para operar dinheiro real" -- este modulo SO classifica o
estado de evidencia em SIMULACAO/BACKTEST, nunca decide liberacao de
dinheiro real (isso sao os 10 criterios da secao 6 do pedido dele,
fora do escopo deste modulo).

## As 4 classificacoes e como cada uma e derivada (nunca adivinhada)

- `BLOQUEADA_POR_QUALIDADE_DE_DADOS`: a familia e `bloqueada=True` no
  catalogo (`FamiliaCandidata.bloqueada`) -- hoje so `orb_opening_range_breakout`,
  por falta de historico intraday suficiente (ver justificativa real no
  catalogo). Usa a mesma flag que `agents.research_agent.sugerir_proxima_pesquisa`
  ja usa para nunca sugerir essa familia como principal -- nao duplica
  logica, so reaproveita.
- `NAO_VALIDADA`: nenhum experimento registrado AINDA, OU o experimento
  mais recente tem `estado_formal` REJECTED (reprovacao decisiva) ou
  RESEARCH/"RESEARCH_amostra_insuficiente" (amostra < `N_MINIMO_BACKTEST`
  ou look-ahead nao confirmado ausente) OU um estado LEGADO anterior ao
  sistema formal de estados (ex: "producao_nao_formalizada", usado nos
  2 primeiros registros de breakout antes da Fase 3 do roadmap) --
  nestes 2 ultimos casos, o label inclui o motivo real, nunca escondido.
- `EM_VALIDACAO`: `estado_formal` VALIDATION/"VALIDATION_nao_promovida"
  E pelo menos 1 dos 6 criterios formais de promocao de
  `engine.strategy_state.avaliar_estado` (Gate 3) NAO pode ser
  confirmado como passando a partir dos campos REALMENTE presentes no
  registro (campo ausente = nao verificavel = tratado como falha, NUNCA
  como sucesso presumido -- mesma filosofia defensiva documentada em
  `CriteriosEstrategia.look_ahead_confirmado_ausente`: "default inseguro
  e False").
- `VALIDADA_EM_SIMULACAO`: `estado_formal` VALIDATION E os 6 criterios
  de promocao do Gate 3 estao TODOS explicitamente presentes E
  TODOS verdadeiros nos dados do proprio registro (nunca reconstruido
  por suposicao) **E a fonte de dados do WIN usada hoje nao e PROXY**
  (ver regra inegociavel abaixo). Nos dados reais deste projeto em
  2026-12-03, NENHUMA familia atinge isto ainda -- e o esperado dado o
  criterio rigoroso (confirmado: nenhum registro tem os 6 campos
  simultaneamente favoraveis), nao e um bug deste modulo.

## REGRA INEGOCIAVEL (missao 2026-12-03, "CONSTRUIR O MOTOR DE
BACKTESTING INTRADAY", secao 5): dados PROXY NUNCA validam o WIN

Mesmo que uma familia algum dia passe os 6 criterios do Gate 3, ela
NUNCA pode ser classificada `VALIDADA_EM_SIMULACAO` enquanto
`engine.data_provenance.classificar_fonte_win_atual().status` nao for
`REAL` ou `DELAYED`. Esta e uma verificacao GLOBAL (nao por registro
individual) porque TODO dado do WIN usado neste projeto hoje -- diario
OU intraday -- vem da MESMA fonte proxy (`^BVSP`, ver
`engine/data_source.py` e `engine/backtest_intraday.py`); nao ha
registro antigo com uma fonte "melhor" que outro. Quando isso disparar,
a familia fica travada em `EM_VALIDACAO` (nunca `NAO_VALIDADA` --
os criterios estatisticos SAO verdadeiros, so a origem do dado impede a
classificacao plena), com a pendencia explicita documentada.

## O que este modulo NAO faz

- Nao promove nada a PAPER_TRADING/APPROVED -- isso exigiria
  infraestrutura de execucao continua que `engine.strategy_state`
  documenta como inexistente, e nao e decisao deste modulo de
  observabilidade.
- Nao decide liberacao de dinheiro real -- essa e uma lista separada de
  10 condicoes (secao 6 da missao, fora de codigo, decisao humana
  explicita do Rodrigo).
- Nao roda backtest nem grava nada -- 100% read-only sobre
  `engine.research_memory.consultar_experimentos()`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from agents.research_agent import CATALOGO_FAMILIAS, FamiliaCandidata
from engine.data_provenance import DataStatus, QuoteProvenance, classificar_fonte_win_atual
from engine.strategy_state import (
    MAX_DRAWDOWN_LIMIAR_VALIDACAO,
    N_MINIMO_VALIDACAO,
    PROFIT_FACTOR_MINIMO_VALIDACAO,
)


class ClassificacaoProntidao(str, Enum):
    NAO_VALIDADA = "NAO_VALIDADA"
    EM_VALIDACAO = "EM_VALIDACAO"
    VALIDADA_EM_SIMULACAO = "VALIDADA_EM_SIMULACAO"
    BLOQUEADA_POR_QUALIDADE_DE_DADOS = "BLOQUEADA_POR_QUALIDADE_DE_DADOS"


_ESTADOS_NAO_VALIDADA = frozenset({"RESEARCH", "RESEARCH_amostra_insuficiente", "REJECTED"})
_ESTADOS_EM_VALIDACAO_OU_MELHOR = frozenset({"VALIDATION", "VALIDATION_nao_promovida", "PAPER_TRADING", "APPROVED"})

_CHAVES_GATE3 = (
    "n_minimo_validacao",
    "profit_factor_com_margem",
    "montecarlo_p5_positivo",
    "max_drawdown_dentro_limite",
    "oos_nao_degradou",
    "parametro_robusto",
)


@dataclass
class ProntidaoFamilia:
    """Snapshot de prontidao de 1 familia -- cada campo tem origem
    rastreavel (docstring do modulo). `pendencias` lista, em texto
    real (nunca generico), o que falta para avancar de classificacao."""

    familia: str
    descricao: str
    classificacao: ClassificacaoProntidao
    estado_formal_motor: str | None
    """Valor literal armazenado em `resultado_resumo.estado_formal` (ou
    `registro.estado` para registros legados) -- nunca traduzido/
    escondido, mesmo quando mapeado para uma das 4 classificacoes
    acima."""
    id_experimento: int | None
    n_trades: int | None
    win_rate: float | None
    win_rate_ic95: tuple[float, float] | None
    profit_factor: float | None
    expectancy_capital: float | None
    max_drawdown: float | None
    out_of_sample_degradou: bool | None
    parametro_robusto: bool | None
    criterios_gate3_confirmados: dict[str, bool | None] = field(default_factory=dict)
    """Cada um dos 6 criterios formais de `engine.strategy_state`,
    'True' SO quando o campo correspondente existe no registro E e
    favoravel; 'None' quando o campo simplesmente nao existe no
    registro (nao verificavel, nunca presumido)."""
    pendencias: list[str] = field(default_factory=list)
    fonte_dados: str = "PROXY (^BVSP) -- ver engine/data_provenance.py"
    """Nota fixa, sempre presente: todo backtest/experimento deste
    projeto roda sobre o proxy, nunca sobre o contrato WIN real --
    relevante para a secao 6 (criterios de liberacao de dinheiro real),
    nao para a validacao em SIMULACAO em si (que aceita proxy, desde
    que identificado -- ver docs/decisao_fonte_dados_win_2026-11-30.md)."""


def _extrair_gate3_do_registro(resumo: dict) -> dict[str, bool | None]:
    """Tenta reconstruir os 6 criterios formais do Gate 3
    (`engine.strategy_state.avaliar_estado`) a partir dos campos
    REALMENTE presentes no registro -- suporta tanto o schema legado
    (campos soltos: `out_of_sample.degradou`, `parametro_robusto`,
    `montecarlo_retorno_p5`, etc, usado pelos experimentos manuais de
    2026-11-29/30) quanto o schema novo de `research/orquestrador.py`
    (`criterios_promocao`, dict ja pronto). Campo ausente -> None
    (nao verificavel), nunca inferido como favoravel."""
    # Schema novo: ja vem como dict pronto.
    cp = resumo.get("criterios_promocao")
    if isinstance(cp, dict) and any(k in cp for k in _CHAVES_GATE3):
        return {chave: cp.get(chave) for chave in _CHAVES_GATE3}

    # Schema legado: reconstroi campo a campo, so quando o dado-fonte existe.
    n_trades = resumo.get("n_trades")
    profit_factor = resumo.get("profit_factor")
    montecarlo_p5 = resumo.get("montecarlo_retorno_p5")
    max_dd = resumo.get("max_drawdown")
    oos = (resumo.get("out_of_sample") or {}).get("degradou")
    param_robusto = resumo.get("parametro_robusto")

    return {
        "n_minimo_validacao": (n_trades >= N_MINIMO_VALIDACAO) if n_trades is not None else None,
        "profit_factor_com_margem": (profit_factor > PROFIT_FACTOR_MINIMO_VALIDACAO) if profit_factor is not None else None,
        "montecarlo_p5_positivo": (montecarlo_p5 > 0) if montecarlo_p5 is not None else None,
        "max_drawdown_dentro_limite": (max_dd >= MAX_DRAWDOWN_LIMIAR_VALIDACAO) if max_dd is not None else None,
        "oos_nao_degradou": (oos is False) if oos is not None else None,
        "parametro_robusto": param_robusto if param_robusto is not None else None,
    }


def _classificar_experimento(
    familia: FamiliaCandidata, registro: dict | None, *, proxy_bloqueia_validacao_plena: bool
) -> ProntidaoFamilia:
    if familia.bloqueada:
        return ProntidaoFamilia(
            familia=familia.nome,
            descricao=familia.descricao,
            classificacao=ClassificacaoProntidao.BLOQUEADA_POR_QUALIDADE_DE_DADOS,
            estado_formal_motor=None,
            id_experimento=None,
            n_trades=None,
            win_rate=None,
            win_rate_ic95=None,
            profit_factor=None,
            expectancy_capital=None,
            max_drawdown=None,
            out_of_sample_degradou=None,
            parametro_robusto=None,
            pendencias=[familia.justificativa],
        )

    if registro is None:
        return ProntidaoFamilia(
            familia=familia.nome,
            descricao=familia.descricao,
            classificacao=ClassificacaoProntidao.NAO_VALIDADA,
            estado_formal_motor=None,
            id_experimento=None,
            n_trades=None,
            win_rate=None,
            win_rate_ic95=None,
            profit_factor=None,
            expectancy_capital=None,
            max_drawdown=None,
            out_of_sample_degradou=None,
            parametro_robusto=None,
            pendencias=["Nenhum experimento registrado ainda em engine.research_memory."],
        )

    resumo = registro.get("resultado_resumo", {}) or {}
    estado_formal = resumo.get("estado_formal") or registro.get("estado")
    ic95 = resumo.get("win_rate_ic95_wilson")
    gate3 = _extrair_gate3_do_registro(resumo)

    comuns = dict(
        familia=familia.nome,
        descricao=familia.descricao,
        estado_formal_motor=estado_formal,
        id_experimento=registro.get("id"),
        n_trades=resumo.get("n_trades"),
        win_rate=resumo.get("win_rate"),
        win_rate_ic95=tuple(ic95) if ic95 else None,
        profit_factor=resumo.get("profit_factor"),
        expectancy_capital=resumo.get("expectancy_capital"),
        max_drawdown=resumo.get("max_drawdown"),
        out_of_sample_degradou=(resumo.get("out_of_sample") or {}).get("degradou"),
        parametro_robusto=resumo.get("parametro_robusto"),
        criterios_gate3_confirmados=gate3,
    )

    if estado_formal not in _ESTADOS_NAO_VALIDADA and estado_formal not in _ESTADOS_EM_VALIDACAO_OU_MELHOR:
        return ProntidaoFamilia(
            classificacao=ClassificacaoProntidao.NAO_VALIDADA,
            pendencias=[
                f"estado_formal='{estado_formal}' e um valor LEGADO, anterior ao sistema formal de "
                "estados (Fase 3 do roadmap) -- nao reavaliado retroativamente, tratado como nao "
                "validado ate que um novo experimento formal exista para esta familia."
            ],
            **comuns,
        )

    if estado_formal in _ESTADOS_NAO_VALIDADA:
        motivo = {
            "REJECTED": "Reprovacao decisiva (look-ahead nao confirmado ausente, profit factor/expectancy "
            "nao-positivos, ou degradacao severa fora da amostra) -- ver motivo_decisao do registro.",
            "RESEARCH": f"Amostra insuficiente ({resumo.get('n_trades')} trades) para qualquer leitura confiavel.",
            "RESEARCH_amostra_insuficiente": f"Amostra insuficiente ({resumo.get('n_trades')} trades) para qualquer leitura confiavel.",
        }[estado_formal]
        return ProntidaoFamilia(
            classificacao=ClassificacaoProntidao.NAO_VALIDADA,
            pendencias=[motivo],
            **comuns,
        )

    valores_gate3 = [gate3.get(chave) for chave in _CHAVES_GATE3]
    todos_confirmados_true = all(v is True for v in valores_gate3)

    if todos_confirmados_true and proxy_bloqueia_validacao_plena:
        return ProntidaoFamilia(
            classificacao=ClassificacaoProntidao.EM_VALIDACAO,
            pendencias=[
                "Todos os 6 criterios estatisticos do Gate 3 passam, MAS a fonte de dados do WIN "
                "usada hoje e PROXY (^BVSP, nao o contrato futuro real) -- dados PROXY NUNCA "
                "classificam uma familia como VALIDADA_EM_SIMULACAO para o WIN (regra inegociavel, "
                "missao 2026-12-03). Travada em EM_VALIDACAO mesmo com evidencia estatistica completa."
            ],
            **comuns,
        )

    if todos_confirmados_true:
        return ProntidaoFamilia(
            classificacao=ClassificacaoProntidao.VALIDADA_EM_SIMULACAO,
            pendencias=[],
            **comuns,
        )

    pendencias = []
    for chave, valor in zip(_CHAVES_GATE3, valores_gate3):
        if valor is not True:
            estado_txt = "NAO CONFIRMADO (campo ausente no registro)" if valor is None else "FALHA"
            pendencias.append(f"Criterio Gate3 '{chave}': {estado_txt}")
    return ProntidaoFamilia(
        classificacao=ClassificacaoProntidao.EM_VALIDACAO,
        pendencias=pendencias,
        **comuns,
    )


def avaliar_prontidao_todas_familias(
    catalogo: list[FamiliaCandidata] | None = None,
    experimentos: list[dict] | None = None,
    *,
    provenancia_win: QuoteProvenance | None = None,
) -> list[ProntidaoFamilia]:
    """Classifica TODAS as familias do catalogo (`agents.research_agent.CATALOGO_FAMILIAS`
    por default) nas 4 classificacoes de prontidao, deduplicando
    experimentos por familia pelo MAIOR id (mesma logica de
    `agents.research_agent.diagnosticar_catalogo`, documentada ali --
    nao duplicada aqui, so espelhada porque este modulo nao importa
    funcao privada de outro modulo).

    `provenancia_win`: injetavel para teste; default `None` chama
    `engine.data_provenance.classificar_fonte_win_atual()` (hoje sempre
    PROXY) -- usado para aplicar a REGRA INEGOCIAVEL (ver docstring do
    modulo): PROXY nunca produz VALIDADA_EM_SIMULACAO, mesmo passando
    todos os criterios estatisticos."""
    if catalogo is None:
        catalogo = CATALOGO_FAMILIAS
    if experimentos is None:
        from engine.research_memory import consultar_experimentos

        experimentos = consultar_experimentos()
    if provenancia_win is None:
        provenancia_win = classificar_fonte_win_atual()

    proxy_bloqueia = provenancia_win.status not in (DataStatus.REAL, DataStatus.DELAYED)

    mais_recente_por_familia: dict[str, dict] = {}
    for exp in experimentos:
        nome_familia = exp.get("familia")
        if not nome_familia:
            continue
        atual = mais_recente_por_familia.get(nome_familia)
        if atual is None or exp.get("id", 0) > atual.get("id", 0):
            mais_recente_por_familia[nome_familia] = exp

    return [
        _classificar_experimento(
            familia, mais_recente_por_familia.get(familia.nome), proxy_bloqueia_validacao_plena=proxy_bloqueia
        )
        for familia in catalogo
    ]
