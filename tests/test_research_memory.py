"""Testes de engine/research_memory.py (registrar_experimento /
consultar_experimentos).

Fase 1: os testes redirecionam o caminho de armazenamento para um arquivo
temporario (via monkeypatch de `_PROCESSED_DIR`/`_MEMORY_PATH`), para NAO
escrever nem ler `data/processed/research_memory.json` real durante os
testes.
"""

from __future__ import annotations

import engine.research_memory as rm


def test_registrar_e_consultar_round_trip(tmp_path, monkeypatch):
    caminho = tmp_path / "research_memory.json"
    monkeypatch.setattr(rm, "_PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(rm, "_MEMORY_PATH", caminho)

    resultado_resumo = {
        "n_trades": 120,
        "win_rate": 0.55,
        "profit_factor": 1.10,
        "sharpe": 0.089,
    }

    novo_id = rm.registrar_experimento(
        hipotese="rompimentos com volume alto tendem a continuar",
        familia="breakout_false_breakout",
        parametros={"N": 20, "volume_multiplicador": 1.2},
        dataset_periodo="2016-11 a 2026-11, diario, 6 ativos",
        versao_codigo="fase1b",
        resultado_resumo=resultado_resumo,
        estado="producao_nao_formalizada",
        motivo_decisao="primeiro registro migrado da Fase 1b",
    )

    assert novo_id == 1
    assert caminho.exists()

    registros = rm.consultar_experimentos()
    assert len(registros) == 1

    registro = registros[0]
    assert registro["id"] == 1
    assert registro["hipotese"] == "rompimentos com volume alto tendem a continuar"
    assert registro["familia"] == "breakout_false_breakout"
    assert registro["parametros"] == {"N": 20, "volume_multiplicador": 1.2}
    assert registro["dataset_periodo"] == "2016-11 a 2026-11, diario, 6 ativos"
    assert registro["versao_codigo"] == "fase1b"
    assert registro["resultado_resumo"] == resultado_resumo
    assert registro["estado"] == "producao_nao_formalizada"
    assert registro["motivo_decisao"] == "primeiro registro migrado da Fase 1b"
    assert "data_registro" in registro and registro["data_registro"]


def test_consultar_filtra_por_familia_e_estado(tmp_path, monkeypatch):
    caminho = tmp_path / "research_memory.json"
    monkeypatch.setattr(rm, "_PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(rm, "_MEMORY_PATH", caminho)

    rm.registrar_experimento(
        hipotese="H1", familia="breakout", parametros={}, dataset_periodo="x",
        versao_codigo="v1", resultado_resumo={}, estado="rejeitado", motivo_decisao="m1",
    )
    rm.registrar_experimento(
        hipotese="H2", familia="breakout", parametros={}, dataset_periodo="x",
        versao_codigo="v1", resultado_resumo={}, estado="producao_nao_formalizada", motivo_decisao="m2",
    )
    rm.registrar_experimento(
        hipotese="H3", familia="mean_reversion", parametros={}, dataset_periodo="x",
        versao_codigo="v1", resultado_resumo={}, estado="producao_nao_formalizada", motivo_decisao="m3",
    )

    todos = rm.consultar_experimentos()
    assert len(todos) == 3

    so_breakout = rm.consultar_experimentos(familia="breakout")
    assert {r["hipotese"] for r in so_breakout} == {"H1", "H2"}

    so_producao = rm.consultar_experimentos(estado="producao_nao_formalizada")
    assert {r["hipotese"] for r in so_producao} == {"H2", "H3"}

    so_breakout_producao = rm.consultar_experimentos(familia="breakout", estado="producao_nao_formalizada")
    assert {r["hipotese"] for r in so_breakout_producao} == {"H2"}


def test_ids_incrementam_mesmo_apos_releitura(tmp_path, monkeypatch):
    caminho = tmp_path / "research_memory.json"
    monkeypatch.setattr(rm, "_PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(rm, "_MEMORY_PATH", caminho)

    id1 = rm.registrar_experimento(
        hipotese="H1", familia="f", parametros={}, dataset_periodo="x",
        versao_codigo="v1", resultado_resumo={}, estado="e", motivo_decisao="m",
    )
    id2 = rm.registrar_experimento(
        hipotese="H2", familia="f", parametros={}, dataset_periodo="x",
        versao_codigo="v1", resultado_resumo={}, estado="e", motivo_decisao="m",
    )
    assert id1 == 1
    assert id2 == 2


def test_consultar_sem_registros_devolve_lista_vazia(tmp_path, monkeypatch):
    caminho = tmp_path / "nao_existe.json"
    monkeypatch.setattr(rm, "_PROCESSED_DIR", tmp_path)
    monkeypatch.setattr(rm, "_MEMORY_PATH", caminho)

    assert rm.consultar_experimentos() == []
