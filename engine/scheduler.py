"""
Scheduler de modo sombra (Fase 7 do roadmap,
`docs/roadmap_autonomia_2026-11-29.md`, secao 5, "Fase 7": "scheduler,
execucao continua, workers... retry controlado, logs, monitoramento,
alertas... kill switch, health check").

## Escopo desta entrega (deliberadamente limitado)

Este modulo entrega a LOGICA de execucao continua (retry controlado +
log estruturado + kill switch + verificacao de saude) como codigo
testavel, puro Python -- **NAO registra nenhuma tarefa agendada no
sistema operacional** (Windows Task Scheduler/cron). Ativar um processo
que roda sozinho e repetidamente na maquina do usuario e uma mudanca de
natureza diferente de qualquer decisao tecnica reversivel deste projeto
-- fica para o Rodrigo decidir e ativar explicitamente (ver
`docs/fase7_scheduler_2026-11-29.md`, secao "Como ativar").

## Por que modo SOMBRA, nao execucao real

`engine.simulate.run_simulate()` e modo sombra puro: SEM dinheiro real,
SEM conexao a corretora, SEM ordens (ver docstring de
`engine/simulate.py`). Rodar isso continuamente NAO depende de nenhuma
estrategia ter chegado a `PAPER_TRADING` (Fase 3/5) -- shadow mode e
justamente a etapa ANTES disso: observar e logar decisoes/justificativas
reais, sem executar nada, antes de promover qualquer estrategia. Por
isso este scheduler e seguro de construir e ativar mesmo com o breakout
ainda em VALIDATION (nenhum bot elegivel no Portfolio Manager, Fase 5).

## Kill switch

Um arquivo-flag (`data/processed/kill_switch.flag`) -- se existir, o
scheduler PULA o ciclo (nunca executa `run_simulate`) e loga o motivo.
Simples e auditavel (o proprio arquivo e a prova de que foi acionado),
sem dependencia de infraestrutura externa.
"""

from __future__ import annotations

import json
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

_PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
KILL_SWITCH_PATH = _PROCESSED_DIR / "kill_switch.flag"
LOG_PATH = _PROCESSED_DIR / "scheduler_log.jsonl"

MAX_TENTATIVAS_PADRAO = 3
ESPERA_ENTRE_TENTATIVAS_SEGUNDOS_PADRAO = 5.0


def esta_kill_switch_ativo() -> bool:
    return KILL_SWITCH_PATH.exists()


def ativar_kill_switch(motivo: str = "") -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    KILL_SWITCH_PATH.write_text(
        json.dumps({"ativado_em": datetime.now(timezone.utc).isoformat(), "motivo": motivo}),
        encoding="utf-8",
    )


def desativar_kill_switch() -> None:
    KILL_SWITCH_PATH.unlink(missing_ok=True)


def _registrar_log(entrada: dict) -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False, default=str) + "\n")


def ler_log(limite: int | None = None) -> list[dict]:
    """Le `scheduler_log.jsonl` (ordem cronologica). `limite` retorna so
    as ULTIMAS N entradas, se informado."""
    if not LOG_PATH.exists():
        return []
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        linhas = [json.loads(linha) for linha in f if linha.strip()]
    return linhas[-limite:] if limite else linhas


def rodar_ciclo(
    funcao_simulate: Callable[[], dict] | None = None,
    max_tentativas: int = MAX_TENTATIVAS_PADRAO,
    espera_entre_tentativas_segundos: float = ESPERA_ENTRE_TENTATIVAS_SEGUNDOS_PADRAO,
) -> dict:
    """Roda 1 ciclo de modo sombra com retry controlado + log estruturado.

    `funcao_simulate`: por padrao, `engine.simulate.run_simulate` (import
    tardio para nao forcar dependencia de rede/yfinance so para importar
    este modulo) -- parametrizavel para testes (injetar uma funcao falsa).

    Retorna um dict com `status` ("skipped_kill_switch" | "success" |
    "error") e detalhes -- NUNCA levanta excecao (um scheduler externo
    que chame isto em loop nao deve quebrar por uma falha de 1 ciclo)."""
    if esta_kill_switch_ativo():
        entrada = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "skipped_kill_switch",
            "detalhe": f"kill switch ativo em {KILL_SWITCH_PATH}",
        }
        _registrar_log(entrada)
        return entrada

    if funcao_simulate is None:
        from engine.simulate import run_simulate as funcao_simulate  # noqa: PLC0415

    ultimo_erro: str | None = None
    for tentativa in range(1, max_tentativas + 1):
        try:
            resultado = funcao_simulate()
            entrada = {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "status": "success",
                "tentativa": tentativa,
                "decisao_comite": (resultado or {}).get("decisao_comite", {}).get("acao"),
                "data_referencia": (resultado or {}).get("data_referencia"),
            }
            _registrar_log(entrada)
            return entrada
        except Exception as exc:  # noqa: BLE001 -- isolamento deliberado de falha de 1 ciclo
            ultimo_erro = f"{type(exc).__name__}: {exc}"
            _registrar_log(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "status": "retry" if tentativa < max_tentativas else "error",
                    "tentativa": tentativa,
                    "erro": ultimo_erro,
                    "traceback": traceback.format_exc(),
                }
            )
            if tentativa < max_tentativas:
                time.sleep(espera_entre_tentativas_segundos)

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": "error",
        "tentativas": max_tentativas,
        "erro": ultimo_erro,
    }


def health_check() -> dict:
    """Resumo de saude a partir do log: quantos ciclos nas ultimas N
    entradas foram sucesso/erro/pulados, e se o kill switch esta ativo
    agora. Nao calcula "uptime" de verdade (isso exigiria um processo de
    longa duracao real rodando -- fora do escopo desta entrega, ver
    docs/fase7_scheduler_2026-11-29.md)."""
    entradas = ler_log(limite=50)
    status_count: dict[str, int] = {}
    for e in entradas:
        status_count[e.get("status", "?")] = status_count.get(e.get("status", "?"), 0) + 1
    return {
        "kill_switch_ativo": esta_kill_switch_ativo(),
        "ultimas_entradas_analisadas": len(entradas),
        "contagem_por_status": status_count,
        "ultima_entrada": entradas[-1] if entradas else None,
    }


if __name__ == "__main__":
    # Ponto de entrada para ativacao real via agendador do SO (Fase 7,
    # secao 4 de docs/fase7_scheduler_2026-11-29.md). Roda 1 ciclo e
    # imprime o resultado -- nao faz loop sozinho (quem repete e o
    # agendador externo, 1x por dia de pregao).
    print(rodar_ciclo())
