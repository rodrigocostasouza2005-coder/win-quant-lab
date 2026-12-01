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
            "ATUALIZADO 2026-12-01 (missao 'Structural Evolution'): a justificativa original "
            "('dados atuais sao diarios via yfinance') ficou DESATUALIZADA -- desde a missao Paper "
            "Trading Intraday (2026-11-30) existe `engine/intraday_data_source.py`, granularidade "
            "5min via yfinance. Mantida bloqueada mesmo assim, por 2 razoes novas e REAIS (nao a "
            "razao antiga): (1) esse dado intraday e classificado como DataStatus.PROXY "
            "(`engine/data_provenance.py`, substituto ^BVSP do contrato WIN real) -- aceitavel para "
            "BACKTEST/pesquisa historica offline no mesmo padrao ja usado pelo resto do projeto "
            "(todo o catalogo diario tambem e proxy ^BVSP), mas (2) o historico de 5min disponivel "
            "via yfinance e de so ~60 dias (`PERIODO_PADRAO` em intraday_data_source.py) -- curto "
            "demais para gerar com conforto uma amostra >= N_MINIMO_BACKTEST=30 trades (ORB gera no "
            "maximo 1 sinal/dia, antes de qualquer filtro de confirmacao). Desbloquear esta familia "
            "para pesquisa (aceitar PROXY + amostra curta como base) e uma decisao de design que "
            "cabe ao Rodrigo tomar explicitamente, nao a este agente sozinho -- fica registrada "
            "aqui para ele decidir, nao escondida. Mesmo se desbloqueada, falta a classe "
            "`EstrategiaORB` em agents/strategy.py (nao implementada -- fora do escopo da missao "
            "que atualizou esta entrada)."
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


@dataclass
class DiagnosticoCatalogo:
    """Resumo de LACUNAS no catalogo + historico de experimentos (Fase 7
    da missao autonoma 2026-11-30: "identificar lacunas nas estrategias
    atuais... identificar regimes pouco estudados... priorizar
    pesquisas com maior valor cientifico"). PURAMENTE DIAGNOSTICO -- nao
    aprova, nao promove, nao decide estado de nada (mesmos limites de
    `sugerir_proxima_pesquisa`)."""

    contagem_por_estado_formal: dict[str, int] = field(default_factory=dict)
    familias_sem_avaliacao_formal: list[str] = field(default_factory=list)
    familias_nao_tentadas_acionaveis: list[str] = field(default_factory=list)
    familias_bloqueadas: list[str] = field(default_factory=list)
    taxa_degradacao_out_of_sample: float | None = None
    """Fracao das familias com `out_of_sample.degradou` explicitamente
    registrado que degradaram -- None se nenhuma familia tem esse campo
    preenchido ainda (nao inventa uma taxa sobre amostra vazia)."""
    nenhuma_familia_chegou_a_execucao_continua: bool = True
    """True se nenhuma familia testada alcancou PAPER_TRADING/APPROVED
    -- repetido explicitamente aqui (nao so inferido) porque e a lacuna
    estrutural mais importante do laboratorio hoje."""
    observacoes: list[str] = field(default_factory=list)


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


ESTADOS_EXECUCAO_CONTINUA = frozenset({"PAPER_TRADING", "APPROVED"})


def diagnosticar_catalogo(catalogo: list[FamiliaCandidata] | None = None) -> DiagnosticoCatalogo:
    """Produz um diagnostico de lacunas sobre o catalogo + memoria real
    de experimentos -- NAO sugere 1 proxima familia (isso e
    `sugerir_proxima_pesquisa`), da uma visao agregada de "onde o
    laboratorio esta" para apoiar julgamento humano sobre prioridade.

    Deduplica por familia (usa so o experimento de MAIOR id por
    familia -- a avaliacao mais recente), porque algumas familias tem
    mais de 1 registro historico (ex: breakout tem 3: migracao inicial,
    Fase 2, avaliacao formal da Fase 3)."""
    if catalogo is None:
        catalogo = CATALOGO_FAMILIAS

    experimentos = consultar_experimentos()
    mais_recente_por_familia: dict[str, dict] = {}
    for exp in experimentos:
        familia = exp.get("familia")
        if not familia:
            continue
        atual = mais_recente_por_familia.get(familia)
        if atual is None or exp.get("id", 0) > atual.get("id", 0):
            mais_recente_por_familia[familia] = exp

    contagem: dict[str, int] = {}
    sem_avaliacao_formal: list[str] = []
    graus_oos: list[bool] = []
    alguma_execucao_continua = False

    for familia, exp in mais_recente_por_familia.items():
        resumo = exp.get("resultado_resumo", {}) or {}
        estado_formal = resumo.get("estado_formal")
        if estado_formal is None:
            sem_avaliacao_formal.append(familia)
            estado_formal = "sem_avaliacao_formal"
        contagem[estado_formal] = contagem.get(estado_formal, 0) + 1
        if estado_formal in ESTADOS_EXECUCAO_CONTINUA:
            alguma_execucao_continua = True

        oos = (resumo.get("out_of_sample") or {}).get("degradou")
        if oos is not None:
            graus_oos.append(bool(oos))

    familias_tentadas = set(mais_recente_por_familia.keys())
    nao_tentadas_acionaveis = sorted(f.nome for f in catalogo if f.nome not in familias_tentadas and not f.bloqueada)
    bloqueadas = sorted(f.nome for f in catalogo if f.bloqueada)

    taxa_degradacao = (sum(graus_oos) / len(graus_oos)) if graus_oos else None

    observacoes: list[str] = []
    observacoes.append(
        f"{len(mais_recente_por_familia)} familia(s) com avaliacao registrada, "
        f"{len(nao_tentadas_acionaveis)} acionavel(is) ainda nao tentada(s), "
        f"{len(bloqueadas)} bloqueada(s) por falta de dado."
    )
    if not alguma_execucao_continua and mais_recente_por_familia:
        observacoes.append(
            "LACUNA ESTRUTURAL: nenhuma familia testada chegou a PAPER_TRADING/APPROVED -- "
            "o laboratorio tem familias VALIDATION/REJECTED/RESEARCH, mas nenhuma com evidencia "
            "suficiente pra execucao continua formal ainda."
        )
    if taxa_degradacao is not None and taxa_degradacao >= 0.5:
        observacoes.append(
            f"{taxa_degradacao:.0%} das familias com out-of-sample avaliado degradaram fora da "
            "amostra -- taxa alta, sugere que o catalogo atual favorece hipoteses sensiveis a regime "
            "especifico mais do que padroes estaveis."
        )
    if not nao_tentadas_acionaveis:
        observacoes.append(
            "Catalogo de candidatas ACIONAVEIS esgotado -- novas hipoteses exigem decisao humana "
            "(ampliar o catalogo) ou resolver o bloqueio de dado das candidatas bloqueadas."
        )

    return DiagnosticoCatalogo(
        contagem_por_estado_formal=contagem,
        familias_sem_avaliacao_formal=sorted(sem_avaliacao_formal),
        familias_nao_tentadas_acionaveis=nao_tentadas_acionaveis,
        familias_bloqueadas=bloqueadas,
        taxa_degradacao_out_of_sample=taxa_degradacao,
        nenhuma_familia_chegou_a_execucao_continua=not alguma_execucao_continua,
        observacoes=observacoes,
    )
