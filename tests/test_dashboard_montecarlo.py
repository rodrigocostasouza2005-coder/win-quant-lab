"""Teste de integracao do dashboard -- aba "MONTE CARLO INTRADAY"
(missao 2026-12-03, "Integracao do Monte Carlo Intraday v3 ao Research
Dashboard"). Primeiro teste formal de Streamlit do projeto via
`AppTest` (antes disso, validacao era so manual -- ver
`docs/paper_trading_intraday_resumo_2026-11-30.md`).

Requer rede (yfinance, via `engine.intraday_data_source`) -- pula com
`pytest.skip` se a rede/fonte estiver indisponivel, nunca falha por
causa de uma dependencia externa fora do controle deste teste."""

from __future__ import annotations

from pathlib import Path

import pytest

_APP_PATH = Path(__file__).resolve().parent.parent / "dashboard" / "app.py"


def _app_test_carregado():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(_APP_PATH))
    at.run(timeout=120)
    return at


@pytest.fixture(scope="module")
def at():
    try:
        resultado = _app_test_carregado()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Nao foi possivel carregar o dashboard (provavel falta de rede/dado): {exc}")
    if resultado.exception:
        pytest.fail(f"Dashboard lancou excecao ao carregar: {resultado.exception}")
    return resultado


class TestAbaMonteCarloIntraday:
    def test_dashboard_carrega_sem_excecao(self, at):
        assert not at.exception

    def test_widgets_da_aba_monte_carlo_presentes(self, at):
        labels_selectbox = [sb.label for sb in at.selectbox]
        assert "Familia / estrategia" in labels_selectbox
        assert "Trade real" in labels_selectbox

    def test_filtros_de_comparabilidade_presentes(self, at):
        labels_slider = [s.label for s in at.slider]
        assert "Tolerancia horario (barras de 5min)" in labels_slider
        assert "Tolerancia de volatilidade (razao)" in labels_slider
        assert "Tolerancia barras restantes" in labels_slider

        labels_checkbox = [c.label for c in at.checkbox]
        assert "Exigir mesmo regime (risk-on/off)" in labels_checkbox
        assert "Exigir mesmo alinhamento direcional" in labels_checkbox

    def test_nao_ha_duplicacao_de_calculo_montecarlo(self):
        """Confirma estruturalmente (nao so por inspecao manual) que
        `dashboard/app.py` NUNCA reimplementa a logica do Monte Carlo
        -- so importa e chama a funcao publica do modulo."""
        import ast
        from pathlib import Path

        codigo = Path("dashboard/app.py").read_text(encoding="utf-8")
        arvore = ast.parse(codigo)

        chamou_funcao_oficial = False
        for node in ast.walk(arvore):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id == "executar_montecarlo_bar_a_barra_com_sensibilidade":
                    chamou_funcao_oficial = True
        assert chamou_funcao_oficial, "dashboard/app.py precisa chamar a funcao oficial do modulo, nunca reimplementa-la"

        # Garantia negativa: nenhuma funcao de nome parecido definida DENTRO do dashboard.
        nomes_funcoes_definidas = {
            node.name for node in ast.walk(arvore) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        proibidos = {"executar_montecarlo_bar_a_barra", "_traduzir_trajetoria", "intervalo_confianca_clopper_pearson"}
        assert not (nomes_funcoes_definidas & proibidos), (
            f"dashboard/app.py define funcao(oes) que deveriam existir SO em engine/montecarlo_intraday.py: "
            f"{nomes_funcoes_definidas & proibidos}"
        )
