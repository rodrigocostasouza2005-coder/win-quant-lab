# Linha de pesquisa 004 — Expansão após Contração de Volatilidade (WIN, barras diárias)

## Por que esta família

Quarta tentativa de família de estratégia, sugerida pelo
`agents/research_agent.py` (prioridade 4 do catálogo, depois de
breakout/VALIDATION, mean reversion/REJECTED, trend following/RESEARCH).
Diferente das 3 anteriores — que usam nível de preço (breakout),
distância da média (reversão) ou cruzamento de médias (trend following)
— esta aposta no **regime de volatilidade em si**: "momentum ignition"
depois de um squeeze (volatilidade anormalmente baixa).

## Pergunta de pesquisa

Quando a volatilidade recente do WIN está historicamente comprimida
(percentil baixo em relação aos últimos 100 dias) e, nesse contexto, o
preço tem um movimento de 1 dia muito maior que o usual, esse movimento
tende a continuar na mesma direção (a energia acumulada da contração se
libera em tendência) ou é só ruído?

## Hipóteses

- **H1**: um movimento de 1 dia >= 2× a volatilidade recente (desvio
  padrão de 20 dias), ocorrendo logo após um período de volatilidade no
  percentil <= 20% dos últimos 100 dias, tende a continuar na mesma
  direção nos dias seguintes.
- **H2**: esta família deveria ter correlação baixa com as 3 anteriores
  (dispara em evento de REGIME, não de preço/média) — a confirmar
  empiricamente se algum dia mais de 1 família estiver viva
  simultaneamente.

## Critério objetivo usado no código

`agents/strategy.py::EstrategiaVolatilityExpansion.detectar`: volatilidade
= desvio padrão rolante de 20 dias dos retornos diários; squeeze =
volatilidade de ontem no percentil <= 20% dos últimos 100 dias;
expansão = |retorno de hoje| >= 2× a volatilidade de ontem. Direção =
sinal do retorno de hoje. Parâmetros (`janela_vol=20`,
`janela_percentil=100`, `percentil_squeeze_maximo=0.20`,
`multiplicador_expansao=2.0`) escolhidos **antes** de rodar o backtest.

## Resultado (ver `docs/fase4c_volatility_expansion_2026-11-29.md`)

**REJECTED** — profit factor 0,818 (< 1,0) e expectancy negativa
(-R$0,19) na amostra completa (52 trades). Reprovação decisiva pelo
próprio gate do sistema de estados, sem precisar de out-of-sample ou
sensibilidade para confirmar. Nenhuma tentativa de ajustar parâmetro
para "salvar" o resultado.
