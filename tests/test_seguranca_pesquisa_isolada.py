"""Garantia estrutural (missao 'WIN QUANT LAB -- STRUCTURAL EVOLUTION',
2026-12-01, regra inegociavel do Rodrigo): o Research Agent
(`agents/research_agent.py`) e o novo orquestrador de pesquisa
(`research/orquestrador.py`) podem LER/GRAVAR coisas de
pesquisa/backtest (`engine/research_memory.py`, `docs/research_log.md`,
dados historicos via `engine/data_source.py`), mas NUNCA podem tocar o
sistema ATIVO de paper trading -- nem o motor
(`engine/paper_trading_engine.py`), nem os arquivos de estado ao vivo
(`data/processed/paper_trading_state.json`,
`paper_trading_trades.jsonl`, `paper_trading_events.jsonl`).

Mesmo padrao AST/grep de `tests/test_seguranca_execucao.py`: so parseia
o codigo-fonte (nao precisa importar os modulos), e checa tanto imports
(AST, pega `import`/`from ... import`) quanto os caminhos literais dos
arquivos de estado (substring no texto-fonte, pega tambem
`importlib.import_module("engine.paper_trading_engine")` dinamico ou
qualquer outra referencia textual que o AST de imports nao pegaria)."""

from __future__ import annotations

import ast
from pathlib import Path

PROJETO_RAIZ = Path(__file__).resolve().parent.parent

ARQUIVOS_RESTRITOS = [
    PROJETO_RAIZ / "agents" / "research_agent.py",
    PROJETO_RAIZ / "research" / "orquestrador.py",
]

MODULO_PROIBIDO = "paper_trading_engine"

CAMINHOS_ESTADO_PROIBIDOS = [
    "paper_trading_state.json",
    "paper_trading_trades.jsonl",
    "paper_trading_events.jsonl",
]


def _nomes_importados(caminho: Path) -> set[str]:
    arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
    nomes: set[str] = set()
    for node in ast.walk(arvore):
        if isinstance(node, ast.Import):
            for alias in node.names:
                nomes.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                nomes.add(node.module)
    return nomes


def test_arquivos_restritos_existem():
    # Trava contra "lista de arquivos errada passa sempre sem checar nada".
    for caminho in ARQUIVOS_RESTRITOS:
        assert caminho.exists(), f"{caminho} nao existe -- ajuste ARQUIVOS_RESTRITOS"


def test_research_agent_e_orquestrador_nunca_importam_paper_trading_engine():
    violacoes = []
    for caminho in ARQUIVOS_RESTRITOS:
        importados = _nomes_importados(caminho)
        encontrados = {n for n in importados if MODULO_PROIBIDO in n}
        if encontrados:
            violacoes.append(f"{caminho.relative_to(PROJETO_RAIZ)}: import de {sorted(encontrados)}")

    assert not violacoes, (
        "Research Agent / orquestrador de pesquisa importando engine/paper_trading_engine.py -- "
        "proibido por regra absoluta do Rodrigo (pesquisa nunca toca o sistema ativo de paper "
        "trading):\n" + "\n".join(violacoes)
    )


def test_research_agent_e_orquestrador_nunca_referenciam_modulo_paper_trading_engine_textualmente():
    # Pega tambem referencia dinamica (importlib.import_module(...)) que o
    # AST de import nao capturaria.
    violacoes = []
    for caminho in ARQUIVOS_RESTRITOS:
        texto = caminho.read_text(encoding="utf-8")
        if MODULO_PROIBIDO in texto:
            violacoes.append(str(caminho.relative_to(PROJETO_RAIZ)))

    assert not violacoes, (
        "Referencia textual a 'paper_trading_engine' encontrada fora de import estatico (possivel "
        "import dinamico/string) em:\n" + "\n".join(violacoes)
    )


def test_research_agent_e_orquestrador_nunca_referenciam_arquivos_de_estado_live():
    violacoes = []
    for caminho in ARQUIVOS_RESTRITOS:
        texto = caminho.read_text(encoding="utf-8")
        for nome_arquivo in CAMINHOS_ESTADO_PROIBIDOS:
            if nome_arquivo in texto:
                violacoes.append(f"{caminho.relative_to(PROJETO_RAIZ)}: referencia a '{nome_arquivo}'")

    assert not violacoes, (
        "Research Agent / orquestrador de pesquisa referenciando arquivo de estado ATIVO do paper "
        "trading (proibido -- pesquisa so pode tocar research_memory/research_log/dados historicos):\n"
        + "\n".join(violacoes)
    )


def test_deteccao_funciona_de_fato_contra_arquivo_sintetico_com_violacao(tmp_path):
    # Prova que o detector REALMENTE pega uma violacao (nao e um teste que
    # so verifica os arquivos reais, que ja sabemos estarem limpos).
    arquivo = tmp_path / "modulo_sintetico_de_teste.py"
    arquivo.write_text(
        "import engine.paper_trading_engine\n"
        "CAMINHO = 'data/processed/paper_trading_trades.jsonl'\n",
        encoding="utf-8",
    )
    importados = _nomes_importados(arquivo)
    assert any(MODULO_PROIBIDO in n for n in importados)
    texto = arquivo.read_text(encoding="utf-8")
    assert MODULO_PROIBIDO in texto
    assert "paper_trading_trades.jsonl" in texto


def test_lista_de_caminhos_proibidos_nao_esta_vazia():
    # Trava contra "esvaziar a lista para o teste passar sempre sem checar nada".
    assert len(CAMINHOS_ESTADO_PROIBIDOS) == 3
    assert MODULO_PROIBIDO == "paper_trading_engine"
