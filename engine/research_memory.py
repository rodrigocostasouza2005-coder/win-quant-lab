"""
Memoria persistente e consultavel de experimentos de pesquisa.

Fase 1 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 6, itens
3-4): armazenamento estruturado minimo, aditivo -- nao toca em nenhuma
logica de agentes/backtest/risco existente. Hoje so existe markdown solto
(`docs/research_log.md`, `research/*/hypothesis.md`); este modulo e o
primeiro passo para um futuro Strategy Research Agent conseguir consultar
"o que ja foi tentado" programaticamente, em vez de ler markdown.

Escolha de design: JSON simples (`data/processed/research_memory.json`,
uma lista de registros) em vez de SQLite. Motivo: nenhuma das duas opcoes
adiciona dependencia nova (sqlite3 e stdlib), mas JSON e mais simples de
inspecionar manualmente (abrir o arquivo e ler) e suficiente para o volume
de registros desta fase (1 experimento migrado, crescimento lento e
manual por ora -- nenhum Strategy Research Agent autonomo existe ainda).
Se o volume crescer muito no futuro (fase 4+), migrar para SQLite e uma
mudanca isolada a este modulo (a interface `registrar_experimento`/
`consultar_experimentos` nao precisa mudar).

Schema minimo por registro (ver roadmap secao 6, item 3):
  id, hipotese, familia, parametros, dataset_periodo, versao_codigo,
  resultado_resumo, estado, motivo_decisao, data_registro.

`estado` e, deliberadamente, so um campo de texto livre nesta fase (ex:
"producao_nao_formalizada") -- o ciclo formal
RESEARCH->BACKTEST->VALIDATION->PAPER TRADING->APPROVED/REJECTED/
QUARANTINED e da Fase 3 do roadmap, fora de escopo aqui.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

_PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
_MEMORY_PATH = _PROCESSED_DIR / "research_memory.json"


def _carregar_registros() -> list[dict]:
    if not _MEMORY_PATH.exists():
        return []
    with open(_MEMORY_PATH, "r", encoding="utf-8") as f:
        conteudo = json.load(f)
    return conteudo.get("registros", []) if isinstance(conteudo, dict) else list(conteudo)


def _salvar_registros(registros: list[dict]) -> None:
    _PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with open(_MEMORY_PATH, "w", encoding="utf-8") as f:
        json.dump({"registros": registros}, f, ensure_ascii=False, indent=2)


def _proximo_id(registros: list[dict]) -> int:
    if not registros:
        return 1
    return max(int(r.get("id", 0)) for r in registros) + 1


def registrar_experimento(
    hipotese: str,
    familia: str,
    parametros: dict,
    dataset_periodo: str,
    versao_codigo: str,
    resultado_resumo: dict,
    estado: str,
    motivo_decisao: str,
) -> int:
    """Grava um novo registro de experimento na memoria de pesquisa.

    `data_registro` e gerado automaticamente (UTC, ISO 8601) no momento da
    chamada -- o chamador nao o informa.

    Retorna o `id` (inteiro, autoincremental) do registro recem-criado.
    """
    registros = _carregar_registros()
    novo_id = _proximo_id(registros)

    registro = {
        "id": novo_id,
        "hipotese": hipotese,
        "familia": familia,
        "parametros": parametros,
        "dataset_periodo": dataset_periodo,
        "versao_codigo": versao_codigo,
        "resultado_resumo": resultado_resumo,
        "estado": estado,
        "motivo_decisao": motivo_decisao,
        "data_registro": datetime.now(timezone.utc).isoformat(),
    }
    registros.append(registro)
    _salvar_registros(registros)
    return novo_id


def consultar_experimentos(familia: str | None = None, estado: str | None = None) -> list[dict]:
    """Le os registros existentes, opcionalmente filtrados por `familia`
    e/ou `estado` (igualdade exata). Sem filtros, devolve todos os
    registros, na ordem em que foram gravados."""
    registros = _carregar_registros()
    if familia is not None:
        registros = [r for r in registros if r.get("familia") == familia]
    if estado is not None:
        registros = [r for r in registros if r.get("estado") == estado]
    return registros


if __name__ == "__main__":
    for r in consultar_experimentos():
        print(f"#{r['id']} [{r['familia']}] {r['hipotese'][:60]!r} -- estado={r['estado']}")
