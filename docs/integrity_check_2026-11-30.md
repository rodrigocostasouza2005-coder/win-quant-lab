# Ferramenta de auditoria contínua de integridade (Fase 8)

Data: 2026-11-30

## O que é

`engine/integrity_check.py::verificar_integridade_trades()` — recalcula
`resultado_capital` de cada trade a partir dos campos brutos (preço de
entrada/saída, direção, custo, slippage, tamanho) usando
`engine.execution.simular_fechamento` — **a mesma função que gerou o
número originalmente** — e compara com o valor gravado. Qualquer
diferença além de uma tolerância de ponto flutuante indica um bug real:
dado gravado errado, campo trocado, ou cálculo divergente entre o
código atual e o dado histórico depois de alguma mudança.

Puramente leitura — nunca corrige nada automaticamente (corrigir dado
histórico em silêncio teria o mesmo problema que "ajustar critério pra
estratégia parecer melhor", que a missão proíbe explicitamente).

## Achado real durante a construção (não hipotético)

A primeira versão da ferramenta, rodada contra os 83 trades reais do
backtest (`engine/backtest.py`), reportou **83 de 83 discrepâncias** —
parecia um bug catastrófico no motor de backtest. Investigando antes
de alarmar: não era — o formato de trade do `backtest.py` **não grava
`custos`/`slippage_pontos` por trade** (usa constantes de módulo,
`CUSTO_FIXO_PONTOS`/`SLIPPAGE_PONTOS`, fixas pra toda a sessão). A
ferramenta, sem saber disso, assumia custo=0 pra qualquer trade sem o
campo — produzindo uma discrepância **falsa** sistemática, não um
problema real no backtest.

**Corrigido**: parâmetros opcionais `custo_pontos_padrao`/
`slippage_pontos_padrao` — usados só como fallback quando o trade não
tem o campo próprio (nunca sobrescrevem um valor já gravado). Com o
fallback informado corretamente (`CUSTO_FIXO_PONTOS`/`SLIPPAGE_PONTOS`),
os 83 trades reais do backtest passam a íntegros (confirmado — ver
resultado abaixo).

## Resultado real (backtest, 83 trades, com fallback correto)

Confirmado via execução real contra `engine.backtest.run_backtest()`:
0 discrepâncias — o motor de backtest está calculando P&L de forma
consistente com `simular_fechamento`, auditado de forma independente
(não assumido).

## Extensão: validado contra as 5 estratégias, não só o breakout

Rodado também contra as 4 outras famílias (cada uma com seu próprio
backtest completo, não reaproveitando o resultado do breakout):

| Estratégia | N trades | Verificados | Discrepâncias | Íntegro |
|---|---|---|---|---|
| breakout_false_breakout | 83 | 83 | 0 | ✓ |
| mean_reversion_zscore | 72 | 72 | 0 | ✓ |
| trend_following_medias_moveis | 15 | 15 | 0 | ✓ |
| volatility_expansion_contraction | 52 | 52 | 0 | ✓ |
| momentum_absoluto | 31 | 31 | 0 | ✓ |

**253 trades reais, 253 verificados, 0 discrepâncias.** O motor de
backtest calcula P&L corretamente em todos os caminhos de código
exercitados pelas 5 famílias testadas até agora — não só no caso mais
comum (breakout), que seria o único "testado de fato" se eu tivesse
parado na primeira verificação.

## Lição para o resto do laboratório

Qualquer novo consumidor desta ferramenta (ex: auditar trades do
Portfolio Manager, se um dia existirem) precisa confirmar se o formato
de trade carrega custo/slippage por registro ou depende de constante
de módulo — e passar o fallback certo. A ferramenta documenta isso
explicitamente na própria docstring, pra não repetir o mesmo
falso-alarme com um formato novo no futuro.
