"""Testes de `engine/scheduler.py` -- isola `_PROCESSED_DIR`/caminhos via
monkeypatch (mesmo padrao de `tests/test_research_memory.py`), nunca
toca nos arquivos reais. `funcao_simulate` e sempre injetada (nunca
chama `engine.simulate.run_simulate` de verdade -- sem rede)."""

from __future__ import annotations

import engine.scheduler as sched


def _isolar(tmp_path, monkeypatch):
    monkeypatch.setattr(sched, "KILL_SWITCH_PATH", tmp_path / "kill_switch.flag")
    monkeypatch.setattr(sched, "LOG_PATH", tmp_path / "scheduler_log.jsonl")
    monkeypatch.setattr(sched, "_PROCESSED_DIR", tmp_path)


def test_kill_switch_ativa_e_desativa(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    assert sched.esta_kill_switch_ativo() is False
    sched.ativar_kill_switch("teste")
    assert sched.esta_kill_switch_ativo() is True
    sched.desativar_kill_switch()
    assert sched.esta_kill_switch_ativo() is False


def test_ciclo_pulado_quando_kill_switch_ativo(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    sched.ativar_kill_switch("parada de emergencia")

    chamadas = []
    resultado = sched.rodar_ciclo(funcao_simulate=lambda: chamadas.append(1))
    assert resultado["status"] == "skipped_kill_switch"
    assert chamadas == []  # funcao_simulate NUNCA foi chamada


def test_ciclo_sucesso_na_primeira_tentativa(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    fake_resultado = {"decisao_comite": {"acao": "nenhuma"}, "data_referencia": "2026-11-29"}
    resultado = sched.rodar_ciclo(funcao_simulate=lambda: fake_resultado)
    assert resultado["status"] == "success"
    assert resultado["decisao_comite"] == "nenhuma"
    assert resultado["tentativa"] == 1


def test_ciclo_com_retry_ate_sucesso(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    estado = {"chamadas": 0}

    def funcao_instavel():
        estado["chamadas"] += 1
        if estado["chamadas"] < 3:
            raise RuntimeError("falha simulada de rede")
        return {"decisao_comite": {"acao": "comprar"}, "data_referencia": "2026-11-29"}

    resultado = sched.rodar_ciclo(funcao_simulate=funcao_instavel, max_tentativas=5, espera_entre_tentativas_segundos=0)
    assert resultado["status"] == "success"
    assert resultado["tentativa"] == 3
    assert estado["chamadas"] == 3


def test_ciclo_esgota_tentativas_e_retorna_erro_sem_levantar_excecao(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)

    def sempre_falha():
        raise ValueError("erro permanente")

    resultado = sched.rodar_ciclo(funcao_simulate=sempre_falha, max_tentativas=2, espera_entre_tentativas_segundos=0)
    assert resultado["status"] == "error"
    assert "erro permanente" in resultado["erro"]
    assert resultado["tentativas"] == 2


def test_log_registra_todas_as_entradas_em_ordem(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    sched.rodar_ciclo(funcao_simulate=lambda: {"decisao_comite": {"acao": "nenhuma"}, "data_referencia": "d1"})
    sched.ativar_kill_switch("teste")
    sched.rodar_ciclo(funcao_simulate=lambda: {"decisao_comite": {"acao": "nenhuma"}, "data_referencia": "d2"})

    entradas = sched.ler_log()
    assert len(entradas) == 2
    assert entradas[0]["status"] == "success"
    assert entradas[1]["status"] == "skipped_kill_switch"


def test_health_check_resume_contagem_por_status(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)
    sched.rodar_ciclo(funcao_simulate=lambda: {"decisao_comite": {"acao": "nenhuma"}, "data_referencia": "d1"})
    sched.rodar_ciclo(funcao_simulate=lambda: {"decisao_comite": {"acao": "nenhuma"}, "data_referencia": "d2"})

    def sempre_falha():
        raise ValueError("x")

    sched.rodar_ciclo(funcao_simulate=sempre_falha, max_tentativas=1, espera_entre_tentativas_segundos=0)

    resumo = sched.health_check()
    assert resumo["contagem_por_status"]["success"] == 2
    assert resumo["contagem_por_status"]["error"] == 1
    assert resumo["kill_switch_ativo"] is False
    assert resumo["ultima_entrada"]["status"] == "error"


def test_rodar_ciclo_nunca_levanta_excecao_mesmo_com_falha_total(tmp_path, monkeypatch):
    _isolar(tmp_path, monkeypatch)

    def sempre_falha():
        raise RuntimeError("falha total")

    # Nao deve levantar -- isolamento de falha e o ponto central do scheduler.
    resultado = sched.rodar_ciclo(funcao_simulate=sempre_falha, max_tentativas=1, espera_entre_tentativas_segundos=0)
    assert resultado["status"] == "error"
