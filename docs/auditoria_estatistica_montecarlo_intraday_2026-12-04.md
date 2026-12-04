# Auditoria estatística adicional — Monte Carlo Intraday v3 (Etapa 4)

Missão "Integração do Monte Carlo Intraday v3 ao Research Dashboard", 2026-12-04. **Não altera o IC aprovado** (Clopper-Pearson permanece exatamente como implementado em `engine/montecarlo_intraday.py`) — isto é só investigação e documentação das limitações, conforme pedido explicitamente.

---

## 1. Dependência entre dias doadores — achado quantificado com dado real

Medido diretamente nos ~60 dias de histórico intraday disponíveis (`^BVSP` via yfinance), usando a mesma leitura de `ContextAgent` que o Monte Carlo já reusa:

```
Total de dias no histórico: 60
Número de episódios de regime distintos (runs consecutivos de risk_appetite): 7
Tamanho médio de cada episódio: 8,6 dias
Episódios reais: risk-on(15) → neutro(3) → risk-on(1) → neutro(2) → risk-on(15) → neutro(6) → risk-off(18)
```

**Implicação direta**: o filtro `exigir_mesmo_regime` (já existente na v3) restringe a piscina de doadores a dias dentro do(s) mesmo(s) episódio(s) de regime do trade avaliado. Isso significa que, mesmo quando N (dias comparáveis) parece "razoável" (ex: 13 a 29 nos testes realizados), esses dias **não são 13-29 observações independentes do mercado** — eles vêm de, no máximo, 1-3 episódios de regime reais. Dentro de um único episódio, dias consecutivos compartilham o mesmo ambiente macro subjacente (mesma política monetária, mesmo cluster de volatilidade) — correlacionados entre si por construção, não por acaso.

## 2. Sobreposição de janelas

**Dentro de 1 avaliação**: não há sobreposição — cada dia doador contribui exatamente 1 janela (do horário equivalente até o fim daquele pregão), e dias diferentes nunca se misturam numa mesma trajetória (já garantido estruturalmente e testado em `tests/test_montecarlo_intraday.py::TestIntegridadeTemporal`).

**Entre avaliações diferentes** (ex: avaliar 2 trades reais de datas próximas): **o mesmo dia calendário pode — e provavelmente vai — ser reaproveitado como doador em ambas as avaliações.** Isso não é um bug, mas é uma fonte real de dependência que se manifesta quando alguém olha para *várias* avaliações do painel como se fossem evidências separadas e cumulativas.

## 3. Independência entre observações

Confirmado: a independência exigida pelo Clopper-Pearson (cada "sucesso/falha" como um ensaio Bernoulli i.i.d.) **não é garantida, só aproximada** — exatamente a ressalva já obrigatória no relatório. O achado do item 1 dá a isso um número concreto: com só 7 episódios de regime em 60 dias, o "N real de episódios independentes" disponível no histórico inteiro é muito menor que o N de dias que qualquer avaliação reporta.

## 4. Efeito de múltiplas avaliações da mesma estratégia

**Risco real identificado**: se alguém rodar o painel para vários trades reais da mesma família (ex: todos os 10 trades do breakout) e tratar os resultados individuais como "10 confirmações independentes" de uma conclusão agregada (ex: "a probabilidade histórica ficou perto de 50% em quase todas as avaliações, então a estratégia não tem vantagem"), isso seria um **erro de pseudo-replicação**: as avaliações compartilham (a) piscinas de doadores sobrepostas (item 2) e (b) o mesmo processo gerador de sinal (a estratégia breakout tende a disparar em condições de mercado parecidas, correlacionando as próprias ENTRADAS avaliadas entre si, não só os doadores).

**Recomendação**: o painel deve ser usado para investigar **1 trade por vez**, nunca para "somar confiança" simplesmente empilhando várias avaliações do mesmo tipo. Isso já é consistente com o desenho atual (cada avaliação é isolada, sem agregação automática entre trades) — o risco está em como um humano *interpretaria* múltiplas telas abertas em sequência, não no código.

## 5. Limitações do IC Clopper-Pearson sob dependência — formalização

O Clopper-Pearson é **exato** sob a hipótese de ensaios i.i.d. Quando há correlação serial positiva entre os "ensaios" (dias doadores dentro do mesmo episódio de regime), a variância real da proporção observada é **maior** do que a variância binomial que o Clopper-Pearson assume — ou seja, o intervalo verdadeiro é **mais largo** do que o reportado. Isso é exatamente por que a ressalva obrigatória diz "trate como limite inferior da incerteza real."

**Quantificação formal possível (análise complementar, não implementada agora — ver conclusão)**: a literatura de amostragem por *cluster* (ex: Donner & Klar) usa o "efeito de desenho" (*design effect*):

```
N_efetivo ≈ N / (1 + (m̄ - 1) × ρ)
```

onde `m̄` é o tamanho médio do cluster (aqui, ~8,6 dias por episódio de regime) e `ρ` é a correlação intra-cluster. Mesmo com `ρ` modesto (ex: 0,3), `N_efetivo` cairia substancialmente abaixo do N nominal reportado pelo painel hoje — reforçando numericamente por que `EXPLORATÓRIO` (15-29) nunca deveria ser lido como robusto, e por que até `MAIS_CONSISTENTE` (≥30) continua exigindo a mesma cautela.

## Conclusão desta auditoria

Nenhuma mudança no código ou no IC aprovado. 2 achados concretos, quantificados com dado real, que reforçam (não contradizem) as ressalvas já obrigatórias da v3:

1. Só 7 episódios de regime existem em 60 dias de histórico — o N nominal de qualquer avaliação superestima substancialmente a independência real.
2. Múltiplas avaliações da mesma estratégia **não devem ser somadas/agregadas informalmente** como evidência cumulativa — compartilham doadores e processo gerador de sinal.

## Análise complementar proposta (separada, não implementada agora)

Se o Rodrigo quiser, uma função nova e **separada** (nunca substituindo o Clopper-Pearson aprovado) poderia reportar, lado a lado: (a) N nominal de dias, (b) número de episódios de regime distintos representados na piscina de doadores, e (c) um IC ajustado por *design effect* usando uma estimativa conservadora de `ρ`. Isso ficaria como item de pesquisa futura, não uma correção da v3 — a v3 continua exatamente como aprovada e implementada.
