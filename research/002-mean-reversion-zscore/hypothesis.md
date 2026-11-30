# Linha de pesquisa 002 — Reversao a Media via Z-Score (WIN, barras diarias)

## Por que esta familia (e nao outra)

Fase 4 do roadmap (`docs/roadmap_autonomia_2026-11-29.md`, secao 5):
"ter pelo menos uma segunda estrategia/familia de hipotese rodando ao
lado da V1" -- precondicao para testar Portfolio Manager e Risk Engine
agregado (Fase 5) com mais de 1 estrategia real. A escolha de QUAL
familia nova foi uma decisao tecnica autonoma (nao fui instruido sobre
qual escolher): reversao a media e a familia CONCEITUALMENTE OPOSTA ao
breakout/false breakout ([[research/001-breakout-false-breakout]]) --
breakout aposta em CONTINUACAO depois de um rompimento, reversao a media
aposta no RETORNO a media depois de um desvio extremo. Essa oposicao
conceitual e deliberada: maximiza a chance de as duas familias serem
POUCO correlacionadas entre si (util para o Portfolio Manager da Fase 5
avaliar diversificacao real, nao 2 variacoes da mesma ideia).

## Pergunta de pesquisa

Quando o preco de fechamento se desvia MUITO da sua media movel recente
(medido em desvios-padrao, nao em pontos -- adaptativo ao regime de
volatilidade de cada periodo), esse desvio tende a REVERTER de volta a
media, ou a persistir/acelerar (nesse caso, nao seria "reversao", seria
o INICIO de uma mudanca de regime real)? E se sim, o volume do dia do
desvio ajuda a distinguir os dois casos?

Esta e uma hipotese de PONTO DE PARTIDA (mesmo espirito da pesquisa 001)
-- objetivo e ter uma segunda familia completa (deteccao -> position
manager -> backtest -> Monte Carlo -> sistema de estados) para o
Portfolio Manager da Fase 5 ter 2 estrategias reais pra alocar entre,
nao uma conclusao definitiva sobre reversao a media.

## Hipoteses

- **H1 (volume baixo confirma reversao)**: desvios extremos (|z| >= 2)
  acompanhados de volume NAO elevado (< 1.2x media de 20 dias) tendem a
  reverter de volta a media com mais frequencia do que desvios
  acompanhados de volume alto -- a logica e OPOSTA a H1 da pesquisa 001
  (la, volume alto confirmava continuacao; aqui, volume alto e um alerta
  de que pode ser mudanca de regime real, nao ruido que vai reverter).
- **H2 (correlacao com breakout)**: espera-se que os trades desta
  estrategia tenham correlacao BAIXA ou proxima de zero com os trades da
  estrategia de breakout (001) no mesmo periodo -- setups mutuamente
  quase exclusivos por construcao (reversao dispara em desvio EXTREMO da
  media; breakout dispara em ROMPIMENTO de maxima/minima -- podem
  coincidir em dias de alta volatilidade, mas a direcao apostada tende a
  ser OPOSTA quando coincidem). Esta hipotese fica para validacao
  explicita na Fase 5 (Portfolio Manager), nao e testada nesta fase.
- **H3 (janela e limiar sao parametros de pesquisa futura)**: `janela=20`
  e `z_limiar=2.0` sao valores de PARTIDA, nao otimizados -- analise de
  sensibilidade (mesmo espirito da Fase 3,
  `docs/fase3_sistema_estados_2026-11-29.md` secao 5) deve ser feita
  antes de qualquer promocao de estado, nao so pra breakout.

## Variaveis

- `janela` (periodo da media movel e do desvio-padrao): padrao 20 barras
  diarias (mesmo padrao do breakout, para comparabilidade). Parametrizavel
  em `agents/strategy.py::EstrategiaMeanReversion(janela=...)`.
- `z_limiar`: desvios-padrao de distancia da media para considerar
  "extremo". Padrao: 2.0 (~95% dos desvios normais ficam dentro disso,
  supondo distribuicao aproximadamente normal dos retornos -- premissa
  conhecidamente imperfeita para series financeiras com caudas gordas,
  mas e um ponto de partida razoavel e documentado).
- Filtro de volume: multiplicador MAXIMO sobre a media movel de volume de
  20 dias -- oposto do filtro do breakout (la e MINIMO pra confirmar
  continuacao, aqui e MAXIMO pra confirmar ausencia de conviccao real).
  Padrao: 1.2x (mesmo valor numerico do breakout, por simetria/comparabilidade
  -- nao e uma coincidencia que "deveria" ser diferente, so nao foi testado
  ainda qual multiplicador e ideal para esta familia especificamente).

## Criterio objetivo usado no codigo

**Reversao detectada** (`agents/strategy.py::EstrategiaMeanReversion.detectar`):
`z = (Close - SMA(janela)) / STD(janela)` do dia atual; `z <= -z_limiar`
-> "reversao_alta" (sobrevendido, aposta em compra); `z >= +z_limiar` ->
"reversao_baixa" (sobrecomprado, aposta em venda).

**Reversao confirmada** (gera sinal com `confirmado=True`): reversao
detectada E volume do dia atual < `filtro_volume_multiplicador_maximo` x
media movel de 20 dias de volume.

**Sem confirmacao de volume**: tratado como sinal descartado (nenhuma
direcao) -- simplificacao deliberada, mesmo espirito da pesquisa 001 (nao
gera sinal fraco com confianca reduzida por falta de confirmacao de
volume, so descarta).

## Integracao com o resto do pipeline (reaproveitamento, nao duplicacao)

- `agents/base.py::WinSignal`, a logica de confianca por
  alinhamento/divergencia de `ContextRead`, `agents/risk_agent.py`,
  `agents/committee_agent.py`, `engine/position_manager.py` (stop
  ATR/tempo maximo), `engine/execution.py` -- **nenhum destes muda**.
  Toda a infraestrutura construida nas Fases 0-3 e reusada identica,
  trocando so a deteccao de setup (`agents/strategy.py::EstrategiaSinal`,
  extraido nesta mesma fase especificamente para permitir isso).
- Resultado completo (backtest, out-of-sample, benchmark, sensibilidade,
  estado formal via `engine/strategy_state.py`) em
  `docs/fase4_segunda_familia_estrategia_2026-11-29.md`.
