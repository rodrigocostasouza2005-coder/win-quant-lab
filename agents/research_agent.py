"""
Strategy Research Agent (Fase 4 do roadmap,
`docs/roadmap_autonomia_2026-11-29.md`, item 3c / Fase 4): primeira
versao, AINDA SUPERVISIONADA -- consulta a memoria de pesquisa
(`engine/research_memory.py`) e SUGERE a proxima familia de hipotese a
testar, com justificativa. NAO implementa nada sozinho, NAO promove
estado de estrategia, NAO decide "a melhor" sem supervisao humana --
isso e deliberado (o roadmap descreve esta fase como "supervisionada",
e o pedido explicito do Rodrigo e "nao quero apenas multiplicacao de
agentes": este agente tem 1 responsabilidade unica e limites claros).

## Responsabilidade (unica, nao se mistura com outra)

Dado (a) o catalogo de familias de hipotese candidatas conhecidas pelo
projeto e (b) o historico real de experimentos ja registrados, produzir
UMA sugestao de proxima familia a testar -- nunca mais de uma por
chamada, para forcar uma decisao, nao uma lista vaga.

## Input estruturado

- `consultar_experimentos()` (ja existente, `engine/research_memory.py`)
  -- fonte da verdade sobre o que JA foi tentado.
- `CATALOGO_FAMILIAS` (abaixo) -- fonte da verdade sobre o que EXISTE
  como candidato, com justificativa de por que cada uma e relevante.

## Output estruturado

`SugestaoPesquisa`: familia sugerida, justificativa (linha a linha, no
mesmo estilo de `agents/committee_agent.py`), lista do que ja foi
tentado (para transparencia/auditoria), e um campo `requer_aprovacao_humana`
que e SEMPRE `True` -- nao existe um modo deste agente que pule a
aprovacao.

## Criterios de decisao

1. Nunca sugerir uma familia que JA tem experimento registrado na
   memoria (evita pesquisa redundante -- item explicito do roadmap,
   secao 7, criterio 6 "sem pesquisa redundante").
2. Entre as familias restantes NAO bloqueadas (`bloqueada=False`),
   priorizar por `prioridade` (int, menor = mais prioritario) definida
   no catalogo -- a ordem reflete julgamento explicito documentado em
   cada entrada (ex: ideias mais simples/estabelecidas na literatura
   antes de ideias mais complexas). Uma familia `bloqueada=True`
   (ex: depende de dado que o projeto ainda nao tem) NUNCA e a sugestao
   principal, mesmo com prioridade numerica menor que outra -- ela e so
   listada separadamente, para nao sugerir algo inacionavel como "o
   proximo passo".
3. Se TODAS as familias do catalogo ja tiverem experimento OU estiverem
   bloqueadas -- o agente
   diz isso explicitamente (`familia_sugerida=None`), nao inventa uma
   nova familia sozinho (criar uma familia nova no catalogo e decisao
   humana, nao deste agente).

## Limites (o que este agente NUNCA faz)

- Nao implementa a estrategia sugerida.
- Nao chama `engine/strategy_state.py` nem decide o estado de nada.
- Nao executa backtest.
- Nao aprova a si mesmo -- toda sugestao e, por construcao,
  `requer_aprovacao_humana=True`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from engine.research_memory import consultar_experimentos


@dataclass
class FamiliaCandidata:
    nome: str
    descricao: str
    justificativa: str
    prioridade: int  # menor = mais prioritario
    bloqueada: bool = False
    """True = candidata conhecida, mas inacionavel hoje (ex: depende de
    dado que o projeto nao tem). Nunca e a sugestao PRINCIPAL -- so
    listada para transparencia (ver `sugerir_proxima_pesquisa`)."""


CATALOGO_FAMILIAS: list[FamiliaCandidata] = [
    FamiliaCandidata(
        nome="breakout_false_breakout",
        descricao="Rompimento de maxima/minima de N barras confirmado por volume (ja implementada).",
        justificativa="Primeira hipotese da V1 -- ponto de partida mais simples e direto.",
        prioridade=1,
    ),
    FamiliaCandidata(
        nome="mean_reversion_zscore",
        descricao="Reversao a media via z-score sobre SMA/STD, confirmada por volume NAO elevado (ja implementada).",
        justificativa="Oposto conceitual do breakout -- maximiza chance de baixa correlacao entre familias.",
        prioridade=2,
    ),
    FamiliaCandidata(
        nome="trend_following_medias_moveis",
        descricao="Cruzamento de medias moveis (ex: SMA curta x SMA longa) como proxy de tendencia de medio prazo.",
        justificativa=(
            "Familia classica, bem documentada na literatura, baixa complexidade de implementacao -- "
            "proximo passo natural depois de breakout (curto prazo) e mean reversion (reversao): "
            "cobre o caso de tendencia persistente de prazo mais longo, nao testado ainda."
        ),
        prioridade=3,
    ),
    FamiliaCandidata(
        nome="orb_opening_range_breakout",
        descricao="Rompimento do range de abertura (primeiros N minutos/barras do pregao).",
        justificativa=(
            "Depende de granularidade INTRADAY real (os dados atuais sao diarios via yfinance, "
            "ver limitacao documentada em docs/roadmap_autonomia_2026-11-29.md secao 1.4) -- so "
            "pode ser testada com qualidade depois de uma fonte de dados intraday real existir. "
            "Prioridade mais baixa enquanto essa limitacao nao for resolvida."
        ),
        prioridade=5,
        bloqueada=True,
    ),
    FamiliaCandidata(
        nome="volatility_expansion_contraction",
        descricao="Entrada apos contracao extrema de volatilidade (squeeze), apostando em expansao subsequente (ja implementada, REJECTED).",
        justificativa=(
            "Complementar as 2 familias existentes (nem continuacao pura, nem reversao pura -- aposta "
            "na MUDANCA DE REGIME de volatilidade em si). Viavel com dados diarios atuais "
            "(MarketAgent ja calcula regime de vol -- reaproveitavel)."
        ),
        prioridade=4,
    ),
    FamiliaCandidata(
        nome="momentum_absoluto",
        descricao="Momentum de time-series (ex: retorno acumulado dos ultimos ~12 meses, fator classico) como sinal direcional.",
        justificativa=(
            "Fator classico e bem documentado (Jegadeesh/Titman), viavel com dados diarios atuais -- "
            "difere do trend following (cruzamento de medias, reage a mudanca RECENTE de inclinacao) "
            "por usar 1 unico lookback de retorno acumulado, sem depender de 2 medias moveis. "
            "Adicionada ao catalogo apos o esgotamento das 4 familias anteriores (Fase 4c) -- ainda "
            "nao implementada, fica para o Rodrigo decidir se quer tentar uma 5a familia."
        ),
        prioridade=6,
    ),
]


@dataclass
class SugestaoPesquisa:
    familia_sugerida: str | None
    justificativa: list[str] = field(default_factory=list)
    familias_ja_tentadas: list[str] = field(default_factory=list)
    requer_aprovacao_humana: bool = True


def sugerir_proxima_pesquisa(catalogo: list[FamiliaCandidata] | None = None) -> SugestaoPesquisa:
    """Consulta a memoria real (`engine/research_memory.py`) e sugere a
    proxima familia do `catalogo` (default: `CATALOGO_FAMILIAS`) ainda
    nao tentada, por ordem de `prioridade`. NUNCA sugere mais de 1 por
    chamada. NUNCA implementa nada -- so sugere, com justificativa."""
    if catalogo is None:
        catalogo = CATALOGO_FAMILIAS

    experimentos = consultar_experimentos()
    familias_tentadas = sorted({e.get("familia") for e in experimentos if e.get("familia")})

    justificativa: list[str] = []
    justificativa.append(
        f"Memoria consultada: {len(experimentos)} experimento(s) registrado(s), "
        f"{len(familias_tentadas)} familia(s) ja tentada(s): {', '.join(familias_tentadas) or '(nenhuma)'}."
    )

    nao_tentadas = [f for f in catalogo if f.nome not in familias_tentadas]
    candidatas_acionaveis = sorted((f for f in nao_tentadas if not f.bloqueada), key=lambda f: f.prioridade)
    candidatas_bloqueadas = sorted((f for f in nao_tentadas if f.bloqueada), key=lambda f: f.prioridade)

    if candidatas_bloqueadas:
        nomes_bloqueadas = ", ".join(f"{f.nome} ({f.justificativa.split('--')[0].strip()})" for f in candidatas_bloqueadas)
        justificativa.append(f"Candidatas BLOQUEADAS (nao acionaveis hoje, nunca sugeridas como principal): {nomes_bloqueadas}.")

    if not candidatas_acionaveis:
        justificativa.append(
            "Nenhuma familia ACIONAVEL restante no catalogo (as nao tentadas estao todas bloqueadas, ou "
            "todas ja tem experimento registrado) -- nao ha sugestao nova a fazer sem um ser humano "
            "ampliar o catalogo ou resolver o bloqueio (este agente nao inventa familias novas sozinho)."
        )
        return SugestaoPesquisa(
            familia_sugerida=None,
            justificativa=justificativa,
            familias_ja_tentadas=familias_tentadas,
        )

    escolhida = candidatas_acionaveis[0]
    justificativa.append(
        f"Sugestao: '{escolhida.nome}' (prioridade {escolhida.prioridade} entre as acionaveis nao tentadas). "
        f"{escolhida.descricao} Justificativa: {escolhida.justificativa}"
    )
    if len(candidatas_acionaveis) > 1:
        outras = ", ".join(f"{f.nome} (prioridade {f.prioridade})" for f in candidatas_acionaveis[1:])
        justificativa.append(f"Outras candidatas acionaveis, mas de prioridade menor: {outras}.")
    justificativa.append(
        "Esta e uma SUGESTAO -- requer aprovacao humana explicita antes de qualquer implementacao. "
        "Este agente nao implementa, nao faz backtest, e nao decide estado de estrategia."
    )

    return SugestaoPesquisa(
        familia_sugerida=escolhida.nome,
        justificativa=justificativa,
        familias_ja_tentadas=familias_tentadas,
    )
