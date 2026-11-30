"""Garantia estrutural (missao 2026-11-30, ver
docs/decisao_fonte_dados_win_2026-11-30.md): NENHUM modulo do projeto
importa biblioteca de execucao de ordens real / corretora / MT5.

Isto e SEPARADO da limitacao de dado PROXY (`engine/data_provenance.py`)
-- mesmo que o dado vire real algum dia, ORDEM REAL continua proibida
por regra absoluta do usuario ("nenhuma conexao com corretora, nenhuma
conexao com MT5, zero ordem enviada"). Este teste falha no CI/pytest tao
rapido quanto possivel (so parseia o codigo-fonte via AST, nao precisa
nem importar os modulos) se algum dia alguem adicionar uma dessas
dependencias -- intencionalmente, por engano, ou via uma lib transitiva
puxada para dentro do codigo do projeto."""

from __future__ import annotations

import ast
from pathlib import Path

PROJETO_RAIZ = Path(__file__).resolve().parent.parent

BIBLIOTECAS_PROIBIDAS = {
    "MetaTrader5",
    "ccxt",
    "ib_insync",
    "ibapi",
    "alpaca",
    "alpaca_trade_api",
    "alpaca-py",
    "oandapyV20",
    "tda-api",
    "tdameritrade",
}

DIRETORIOS_VARRIDOS = ["agents", "engine", "dashboard", "scripts", "research", "tests"]


def _nomes_importados(caminho: Path) -> set[str]:
    try:
        arvore = ast.parse(caminho.read_text(encoding="utf-8"), filename=str(caminho))
    except SyntaxError:
        return set()
    nomes: set[str] = set()
    for node in ast.walk(arvore):
        if isinstance(node, ast.Import):
            for alias in node.names:
                nomes.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                nomes.add(node.module.split(".")[0])
    return nomes


def _todos_arquivos_py() -> list[Path]:
    arquivos: list[Path] = []
    for diretorio in DIRETORIOS_VARRIDOS:
        base = PROJETO_RAIZ / diretorio
        if base.exists():
            arquivos.extend(base.rglob("*.py"))
    return arquivos


def test_nenhum_modulo_importa_biblioteca_de_corretora_ou_execucao_real():
    arquivos = _todos_arquivos_py()
    assert len(arquivos) > 10  # trava contra "varredura vazia passa sempre"

    violacoes = []
    for arquivo in arquivos:
        importados = _nomes_importados(arquivo)
        encontrados = importados & BIBLIOTECAS_PROIBIDAS
        if encontrados:
            violacoes.append(f"{arquivo.relative_to(PROJETO_RAIZ)}: {sorted(encontrados)}")

    assert not violacoes, (
        "Dependencia de execucao real/corretora/MT5 encontrada -- proibido por "
        "regra absoluta do usuario, nao e negociavel:\n" + "\n".join(violacoes)
    )


def test_requirements_txt_nao_lista_biblioteca_de_corretora_ou_execucao_real():
    caminho = PROJETO_RAIZ / "requirements.txt"
    if not caminho.exists():
        return
    conteudo = caminho.read_text(encoding="utf-8").lower()
    for lib in BIBLIOTECAS_PROIBIDAS:
        assert lib.lower() not in conteudo, f"{lib} encontrada em requirements.txt"


def test_lista_de_bibliotecas_proibidas_nao_esta_vazia():
    # Trava contra "esvaziar a lista para o teste passar sempre sem checar nada".
    assert len(BIBLIOTECAS_PROIBIDAS) >= 5
    assert "MetaTrader5" in BIBLIOTECAS_PROIBIDAS
    assert "ccxt" in BIBLIOTECAS_PROIBIDAS
    assert "ib_insync" in BIBLIOTECAS_PROIBIDAS
    assert "alpaca" in BIBLIOTECAS_PROIBIDAS


def test_deteccao_funciona_de_fato_contra_arquivo_com_import_proibido(tmp_path):
    # Prova que o detector REALMENTE pega um import proibido (nao e um
    # teste que so verifica a lista estatica) -- escreve um .py sintetico
    # com `import MetaTrader5` e confirma que `_nomes_importados` o encontra.
    arquivo = tmp_path / "modulo_sintetico_de_teste.py"
    arquivo.write_text("import MetaTrader5\nfrom ccxt import Exchange\n", encoding="utf-8")
    encontrados = _nomes_importados(arquivo) & BIBLIOTECAS_PROIBIDAS
    assert encontrados == {"MetaTrader5", "ccxt"}
