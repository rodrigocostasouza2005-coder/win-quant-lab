"""Testes de `engine/readiness.py` -- painel de PRONTIDAO OPERACIONAL
(missao 2026-12-03, "PREPARACAO PARA OPERACAO REAL COM CAPITAL PEQUENO").
Regra central testada: nunca classificar como VALIDADA_EM_SIMULACAO sem
TODOS os 6 criterios de Gate 3 explicitamente confirmados como True no
proprio registro -- campo ausente deve sempre contar como "nao
verificavel", nunca como sucesso presumido."""

from __future__ import annotations

from agents.research_agent import FamiliaCandidata
from engine.readiness import ClassificacaoProntidao, avaliar_prontidao_todas_familias


def _familia(nome: str = "teste", bloqueada: bool = False) -> FamiliaCandidata:
    return FamiliaCandidata(
        nome=nome, descricao="desc", justificativa="justificativa real de bloqueio" if bloqueada else "just",
        prioridade=1, bloqueada=bloqueada,
    )


def _registro(id_: int, familia: str, resultado_resumo: dict, estado: str = "") -> dict:
    return {"id": id_, "familia": familia, "estado": estado, "resultado_resumo": resultado_resumo}


class TestBloqueadaPorQualidadeDeDados:
    def test_familia_bloqueada_no_catalogo_classifica_bloqueada(self):
        catalogo = [_familia("orb", bloqueada=True)]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=[])
        assert resultado[0].classificacao == ClassificacaoProntidao.BLOQUEADA_POR_QUALIDADE_DE_DADOS
        assert "justificativa real de bloqueio" in resultado[0].pendencias[0]


class TestNaoValidada:
    def test_sem_experimento_registrado(self):
        catalogo = [_familia("nova")]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=[])
        assert resultado[0].classificacao == ClassificacaoProntidao.NAO_VALIDADA
        assert "Nenhum experimento registrado" in resultado[0].pendencias[0]

    def test_rejected_classifica_nao_validada_com_motivo_real(self):
        catalogo = [_familia("rejeitada")]
        experimentos = [_registro(1, "rejeitada", {"estado_formal": "REJECTED", "n_trades": 50, "profit_factor": 0.8})]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].classificacao == ClassificacaoProntidao.NAO_VALIDADA
        assert resultado[0].estado_formal_motor == "REJECTED"

    def test_research_amostra_insuficiente_classifica_nao_validada(self):
        catalogo = [_familia("pequena")]
        experimentos = [_registro(1, "pequena", {"estado_formal": "RESEARCH_amostra_insuficiente", "n_trades": 10})]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].classificacao == ClassificacaoProntidao.NAO_VALIDADA

    def test_estado_legado_nao_reconhecido_classifica_nao_validada(self):
        catalogo = [_familia("legado")]
        experimentos = [_registro(1, "legado", {"n_trades": 120}, estado="producao_nao_formalizada")]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].classificacao == ClassificacaoProntidao.NAO_VALIDADA
        assert "LEGADO" in resultado[0].pendencias[0]


class TestEmValidacao:
    def test_validation_com_um_criterio_faltando_fica_em_validacao_nao_validada_em_simulacao(self):
        catalogo = [_familia("quase")]
        resumo = {
            "estado_formal": "VALIDATION_nao_promovida",
            "n_trades": 83,
            "profit_factor": 1.527,
            "montecarlo_retorno_p5": -0.001,  # <= 0 -- FALHA explicita
            "max_drawdown": -0.0023,
            "out_of_sample": {"degradou": False},
            # parametro_robusto ausente de proposito -- nao deve ser presumido True
        }
        experimentos = [_registro(1, "quase", resumo)]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].classificacao == ClassificacaoProntidao.EM_VALIDACAO
        pendencias_texto = " ".join(resultado[0].pendencias)
        assert "montecarlo_p5_positivo" in pendencias_texto
        assert "parametro_robusto" in pendencias_texto

    def test_campo_ausente_nunca_conta_como_sucesso(self):
        """Regressao direta da regra central: resultado_resumo SEM
        nenhum campo de gate3 (so estado_formal) nao pode, de forma
        alguma, produzir VALIDADA_EM_SIMULACAO."""
        catalogo = [_familia("vazio")]
        experimentos = [_registro(1, "vazio", {"estado_formal": "VALIDATION", "n_trades": 999})]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].classificacao == ClassificacaoProntidao.EM_VALIDACAO
        assert all(v is not True or k == "n_minimo_validacao" for k, v in resultado[0].criterios_gate3_confirmados.items())


def _provenancia(status):
    from datetime import datetime, timezone

    from engine.data_provenance import QuoteProvenance

    return QuoteProvenance(
        ativo="WIN", bolsa="B3", tipo="futuro", contrato=None, vencimento=None, fonte="teste",
        timestamp_cotacao=datetime.now(timezone.utc), timestamp_ingestao=datetime.now(timezone.utc),
        timeframe="5m", status=status,
    )


class TestValidadaEmSimulacao:
    def test_todos_os_6_criterios_confirmados_true_classifica_validada_com_fonte_real(self):
        """So classifica VALIDADA_EM_SIMULACAO quando a fonte NAO e
        PROXY (regra inegociavel da missao 2026-12-03) -- injeta
        provenancia REAL explicitamente para isolar este teste da
        regra nova (testada separadamente em TestRegraProxyNuncaValida)."""
        from engine.data_provenance import DataStatus

        catalogo = [_familia("completa")]
        resumo = {
            "estado_formal": "VALIDATION",
            "n_trades": 120,
            "profit_factor": 1.8,
            "montecarlo_retorno_p5": 0.01,
            "max_drawdown": -0.01,
            "out_of_sample": {"degradou": False},
            "parametro_robusto": True,
        }
        experimentos = [_registro(1, "completa", resumo)]
        resultado = avaliar_prontidao_todas_familias(
            catalogo=catalogo, experimentos=experimentos, provenancia_win=_provenancia(DataStatus.REAL)
        )
        assert resultado[0].classificacao == ClassificacaoProntidao.VALIDADA_EM_SIMULACAO
        assert resultado[0].pendencias == []

    def test_schema_novo_do_orquestrador_criterios_promocao_dict(self):
        from engine.data_provenance import DataStatus

        catalogo = [_familia("orquestrador")]
        resumo = {
            "estado_formal": "VALIDATION",
            "n_trades": 60,
            "criterios_promocao": {
                "n_minimo_validacao": True,
                "profit_factor_com_margem": True,
                "montecarlo_p5_positivo": True,
                "max_drawdown_dentro_limite": True,
                "oos_nao_degradou": True,
                "parametro_robusto": True,
            },
        }
        experimentos = [_registro(1, "orquestrador", resumo)]
        resultado = avaliar_prontidao_todas_familias(
            catalogo=catalogo, experimentos=experimentos, provenancia_win=_provenancia(DataStatus.DELAYED)
        )
        assert resultado[0].classificacao == ClassificacaoProntidao.VALIDADA_EM_SIMULACAO


class TestRegraProxyNuncaValida:
    """Regra inegociavel da missao 2026-12-03 (CONSTRUIR O MOTOR DE
    BACKTESTING INTRADAY, secao 5): dados PROXY nunca produzem
    VALIDADA_EM_SIMULACAO, mesmo que os 6 criterios do Gate 3 passem."""

    def test_todos_os_6_criterios_passam_mas_fonte_e_proxy_fica_em_validacao(self):
        from engine.data_provenance import DataStatus

        catalogo = [_familia("completa_mas_proxy")]
        resumo = {
            "estado_formal": "VALIDATION",
            "n_trades": 120,
            "profit_factor": 1.8,
            "montecarlo_retorno_p5": 0.01,
            "max_drawdown": -0.01,
            "out_of_sample": {"degradou": False},
            "parametro_robusto": True,
        }
        experimentos = [_registro(1, "completa_mas_proxy", resumo)]
        resultado = avaliar_prontidao_todas_familias(
            catalogo=catalogo, experimentos=experimentos, provenancia_win=_provenancia(DataStatus.PROXY)
        )
        assert resultado[0].classificacao == ClassificacaoProntidao.EM_VALIDACAO
        assert any("PROXY" in p for p in resultado[0].pendencias)

    def test_default_sem_provenancia_injetada_usa_fonte_real_do_projeto_hoje(self):
        """Sem injetar nada, o default deve chamar classificar_fonte_win_atual()
        (sempre PROXY hoje) -- contrato de nao-regressao."""
        catalogo = [_familia("completa_default")]
        resumo = {
            "estado_formal": "VALIDATION",
            "n_trades": 120,
            "profit_factor": 1.8,
            "montecarlo_retorno_p5": 0.01,
            "max_drawdown": -0.01,
            "out_of_sample": {"degradou": False},
            "parametro_robusto": True,
        }
        experimentos = [_registro(1, "completa_default", resumo)]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].classificacao == ClassificacaoProntidao.EM_VALIDACAO


class TestDedupPorFamilia:
    def test_usa_sempre_o_experimento_de_maior_id(self):
        catalogo = [_familia("dup")]
        experimentos = [
            _registro(1, "dup", {"estado_formal": "REJECTED", "n_trades": 10}),
            _registro(5, "dup", {"estado_formal": "VALIDATION", "n_trades": 80, "profit_factor": 1.5}),
            _registro(3, "dup", {"estado_formal": "RESEARCH", "n_trades": 5}),
        ]
        resultado = avaliar_prontidao_todas_familias(catalogo=catalogo, experimentos=experimentos)
        assert resultado[0].id_experimento == 5
        assert resultado[0].estado_formal_motor == "VALIDATION"


class TestDadosReaisDoProjeto:
    def test_catalogo_real_hoje_nenhuma_familia_validada_em_simulacao(self):
        """Contrato de nao-regressao com o estado real do projeto em
        2026-12-03: nenhuma familia deveria aparecer como
        VALIDADA_EM_SIMULACAO (nenhuma passou todos os 6 criterios
        ainda) -- se este teste falhar, significa que o catalogo real
        mudou (bom sinal de pesquisa) OU que a logica de classificacao
        regrediu (precisa investigar qual dos dois antes de alterar
        este teste)."""
        resultado = avaliar_prontidao_todas_familias()
        validadas = [r.familia for r in resultado if r.classificacao == ClassificacaoProntidao.VALIDADA_EM_SIMULACAO]
        assert validadas == [], f"Familias inesperadamente VALIDADA_EM_SIMULACAO: {validadas}"

    def test_catalogo_real_orb_sempre_bloqueada(self):
        resultado = avaliar_prontidao_todas_familias()
        orb = next(r for r in resultado if r.familia == "orb_opening_range_breakout")
        assert orb.classificacao == ClassificacaoProntidao.BLOQUEADA_POR_QUALIDADE_DE_DADOS
