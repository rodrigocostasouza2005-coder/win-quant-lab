"""Testes de `agents/research_agent.py` -- usa `monkeypatch` para
redirecionar a memoria de pesquisa pra `tmp_path` (mesmo padrao de
`tests/test_research_memory.py`), nunca toca no arquivo real."""

from __future__ import annotations

import engine.research_memory as rm
from agents.research_agent import FamiliaCandidata, sugerir_proxima_pesquisa


def _isolar_memoria(tmp_path, monkeypatch):
    caminho = tmp_path / "research_memory.json"
    monkeypatch.setattr(rm, "_MEMORY_PATH", caminho)


def _catalogo_teste() -> list[FamiliaCandidata]:
    return [
        FamiliaCandidata("familia_a", "desc a", "just a", prioridade=2),
        FamiliaCandidata("familia_b", "desc b", "just b", prioridade=1),
        FamiliaCandidata("familia_c", "desc c", "just c", prioridade=3),
    ]


def test_sugere_familia_de_maior_prioridade_quando_memoria_vazia(tmp_path, monkeypatch):
    _isolar_memoria(tmp_path, monkeypatch)
    sugestao = sugerir_proxima_pesquisa(catalogo=_catalogo_teste())
    assert sugestao.familia_sugerida == "familia_b"  # prioridade 1
    assert sugestao.requer_aprovacao_humana is True
    assert sugestao.familias_ja_tentadas == []


def test_nao_sugere_familia_ja_tentada(tmp_path, monkeypatch):
    _isolar_memoria(tmp_path, monkeypatch)
    rm.registrar_experimento(
        hipotese="h", familia="familia_b", parametros={}, dataset_periodo="x",
        versao_codigo="x", resultado_resumo={}, estado="x", motivo_decisao="x",
    )
    sugestao = sugerir_proxima_pesquisa(catalogo=_catalogo_teste())
    assert sugestao.familia_sugerida == "familia_a"  # proxima prioridade, pulando familia_b
    assert "familia_b" in sugestao.familias_ja_tentadas


def test_sem_candidatas_restantes_nao_inventa_familia(tmp_path, monkeypatch):
    _isolar_memoria(tmp_path, monkeypatch)
    for nome in ("familia_a", "familia_b", "familia_c"):
        rm.registrar_experimento(
            hipotese="h", familia=nome, parametros={}, dataset_periodo="x",
            versao_codigo="x", resultado_resumo={}, estado="x", motivo_decisao="x",
        )
    sugestao = sugerir_proxima_pesquisa(catalogo=_catalogo_teste())
    assert sugestao.familia_sugerida is None
    assert any("nao ha sugestao nova" in linha for linha in sugestao.justificativa)


def test_catalogo_real_sugere_trend_following_depois_de_breakout_e_mean_reversion(tmp_path, monkeypatch):
    # Reflete o estado real do projeto apos a Fase 4: breakout e mean
    # reversion ja tentados -- proxima sugestao (catalogo de producao)
    # deveria ser trend_following (prioridade 3, menor entre as restantes).
    _isolar_memoria(tmp_path, monkeypatch)
    for nome in ("breakout_false_breakout", "mean_reversion_zscore"):
        rm.registrar_experimento(
            hipotese="h", familia=nome, parametros={}, dataset_periodo="x",
            versao_codigo="x", resultado_resumo={}, estado="x", motivo_decisao="x",
        )
    sugestao = sugerir_proxima_pesquisa()  # catalogo default (CATALOGO_FAMILIAS real)
    assert sugestao.familia_sugerida == "trend_following_medias_moveis"


def test_nunca_sugere_mais_de_1_familia_por_chamada(tmp_path, monkeypatch):
    _isolar_memoria(tmp_path, monkeypatch)
    sugestao = sugerir_proxima_pesquisa(catalogo=_catalogo_teste())
    assert isinstance(sugestao.familia_sugerida, str)
