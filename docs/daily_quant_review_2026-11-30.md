# DAILY QUANT REVIEW — 2026-11-30

Sessão de paper trading intraday real (`sessao_id: 253e0cdc-ad0f-4ee6-ba00-3e52bc96fe68`), capital fictício inicial R$10.000,00. Estratégia ativa: `breakout_false_breakout_intraday`, modo intraday (filtro de volume **desativado** deliberadamente — `agents/strategy.py`, `exigir_volume=False` em `engine/paper_trading_engine.py:665`).

Todos os horários abaixo em BRT (UTC-3); timestamp UTC original entre parênteses quando relevante.

---

## 1. Reconstrução cronológica da sessão

| Horário BRT | Evento | Detalhe |
|---|---|---|
| 10:22 | Contexto consolidado | `risk_appetite=risk-off`, `confidence=1.00` (5/5 mercados: SP500, Nasdaq, Bitcoin, Ouro, Petróleo — todos `trend=baixa`, `momentum=forte_baixa`, `vol_regime=alta`) |
| 10:22–10:57 | 6 ciclos | `analise_agente_win` = "sem rompimento válido", `setup=nenhum` |
| 10:55:46 | **Anomalia** | `gap_de_candles_detectado`: "2 candles novos desde o último tick — provável atraso do agendador" |
| 11:00:11 | Sinal #1 | `breakout_alta` — "filtro de volume DESATIVADO...; direção (compra) DIVERGE do contexto global (risk-off) — confiança reduzida, sinal mantido" |
| 11:00:11 | Risco | Aprovado — "risco fixo de 1,0% do capital" |
| 11:00:11 | Comitê | `acao=comprar`, confiança consolidada **0,35** |
| 11:00:11 | **Entrada — Trade 1** | Compra @ 177.942,30, stop 177.126,00 |
| 11:40:09 | **Anomalia** | 2º `gap_de_candles_detectado` |
| 11:45:57 | **Saída — Trade 1** | "fechada por stop": -0,46% (do notional da operação) |
| 11:51:35 | Pausa manual | `novas_entradas_pausadas` (gestão de posição aberta continua normal) |
| 12:45:09 | Sinal #2 | `breakout_alta`, mesmo padrão: confiança 0,35, Risco aprovado, Comitê decide `comprar` |
| 12:45:09 | **Bloqueio** | `entrada_bloqueada` — motivo: "novas entradas pausadas" (bloqueio operacional, não é veto do RiskAgent) |
| 14:04:21 | Retomada | `novas_entradas_retomadas` |
| 15:00:02 | **Anomalia** | `lock_obsoleto_sobrescrito` — "lock com 300s de idade — assumido como processo morto". Este evento **não tem campo `sessao_id`**, diferente dos outros 122 eventos do dia. |
| 15:25:12 | Contexto atualizado | Mesma leitura: risk-off, confidence 1.00, sem divergências entre classes |
| 15:35:06 | Sinal #3 | `breakout_alta`, mesmo padrão: confiança 0,35 |
| 15:35:06 | **Entrada — Trade 2 (aberta)** | Compra @ 178.121,16, stop 177.874,94 (preço/timestamp usados = candle das 15:20, não o instante de processamento às 15:35 — defasagem de ~15min, consistente com o atraso estrutural do yfinance já documentado no projeto) |
| 15:40:05 | Última atualização registrada | `atualizacao_mercado`, candle 15:25. Arquivo de eventos termina aqui no momento da leitura. |

**Alterações de stop:** nenhuma em nenhum dos 2 trades (`historico_modificacoes` só registra a abertura — não há lógica de trailing stop no código).

**Falhas/inconsistências do dia:** 2 gaps de candle, 1 lock sobrescrito sem `sessao_id`, 1 bloqueio operacional de ~2h13 sobre um sinal já aprovado pelo comitê, defasagem de ~15min entre candle-usado e instante-processado na 2ª entrada. Nenhuma gerou dado corrompido ou trade fantasma — tratadas em detalhe na seção 8.

---

## 2. Análise individual dos trades

### Trade 1 — breakout_alta, compra, 11:00→11:45

- **Tese:** rompimento do topo das últimas 20 barras de 5min → aposta em continuação de alta.
- **Alinhamento com contexto:** **não** — contexto consolidado era risk-off (confiança 1,00), sinal era de compra. Divergência reconhecida e logada explicitamente pelo próprio sistema antes de operar.
- **Confiança atribuída:** 0,35. Coerente com a fórmula do código (`WinAgent`: base 0,6, −0,25 fixo se não confirma contexto = 0,35), mas **não varia com a intensidade da divergência** — ver achado na seção 5/8.
- **Entrada:** tecnicamente conforme a regra (rompimento de 20 barras), mas sem confirmação de volume (filtro desligado por configuração do modo intraday, não é falha).
- **Stop:** 2×ATR(14, barras de 5min) abaixo da entrada — aplicado corretamente, distância ≈ 816 pontos.
- **Risco assumido:** nominal "1% do capital" no texto do evento, mas na prática o tamanho é 1% do capital como **notional** da operação (R$100), não 1% de capital em risco até o stop — ver achado de calibração na seção 8.
- **Execução:** sem erro de registro; dado de saída consistente com o stop declarado (saída 177.126,43 vs. stop 177.126,00).
- **Saída:** por stop, dentro do tempo máximo de holding (60min) — fechou em ~46min.

### Sinal #2 (12:45) — não virou trade

Aprovado pela cadeia completa (WinAgent → Risco → Comitê, mesma confiança 0,35), mas **bloqueado na camada de execução** por uma pausa operacional ativa desde 11:51 (investigação dos bugs do dia). Não é um veto de risco nem uma rejeição de tese — é um bloqueio externo ao pipeline de decisão dos agentes.

### Trade 2 — breakout_alta, compra, 15:35→aberto

- Mesma tese e mesma divergência de contexto do Trade 1, mesma confiança 0,35.
- Stop a 2×ATR, distância ≈ 246 pontos — **ATR de referência aqui (≈123 pts) é ~3,3x menor que o estimado para o Trade 1 (≈408 pts)**. Dado indisponível para confirmar se é queda real de volatilidade intradiária ou variação no cálculo — ver hipótese de pesquisa.
- Execução sem erro de registro, mas com a defasagem de ~15min já mencionada entre candle-base e instante de processamento.

---

## 3. Análise do trade perdedor (Trade 1)

Classificação: **perda normal dentro da estratégia**, do ponto de vista mecânico — o stop foi calculado corretamente, disparou no nível certo, custos e slippage foram aplicados como configurado, e o resultado (≈ -1,0R) é exatamente o que se espera de um stop-out limpo. Não há evidência de erro de execução, atraso de dados determinante, ou falha de lógica na saída.

Ressalva que não é "bug" mas é uma **qualidade de entrada questionável**: a operação combinou três fatores de risco simultâneos e já conhecidos pelo próprio sistema *antes* de operar — (1) filtro de volume desligado, (2) sinal divergente do contexto macro classificado com confiança máxima (1,00), e (3) nenhuma verificação da leitura de volatilidade própria do WIN (que estava em percentil extremamente baixo, 0,028 — ver seção 7). O sistema decidiu operar mesmo assim, dentro das regras programadas. Isso não torna a perda "errada", mas levanta a pergunta de calibração tratada na seção 8/9.

---

## 4. Análise da posição aberta (Trade 2)

- **Tese original:** ainda vigente tecnicamente (nenhum evento de invalidação registrado).
- **Contexto de mercado:** inalterado desde a entrada — ainda risk-off, confiança 1,00, sem divergências internas entre os 5 mercados.
- **Stop:** nunca modificado, permanece em 177.874,94.
- **Deterioração do sinal:** na última marcação disponível (15:40), o preço já percorreu **~70% da distância até o stop** (173 de 246 pontos), embora o P&L não realizado em R$ pareça quase neutro (-R$0,10) por causa do tamanho nominal pequeno (1% do capital como notional). Ou seja, em termos de pontos a posição está mais perto de ser stopada do que o número em reais sugere à primeira vista.
- **Motivo técnico para encerramento antecipado:** nenhum encontrado nos dados — não há lógica de trailing stop nem de saída por reversão de contexto no código revisado.
- **Risco restante:** ≈30% da distância original até o stop, em pontos.
- **Comportamento esperado:** se o preço continuar caindo, deve fechar por stop (mesmo padrão do Trade 1); se reverter e subir, segue até o limite de holding de 60min (12 barras) sem saída antecipada programada.

*(Nenhuma alteração foi feita na posição — apenas registro da avaliação, conforme solicitado.)*

---

## 5. Avaliação dos agentes

| Agente | Contribuiu de fato? |
|---|---|
| **ContextAgent** (macro) | Classificação internamente consistente (5/5 mercados concordando em risk-off) e reproduzida de forma idêntica nas 3 avaliações do dia — não há erro de cálculo. Mas usa dados de SP500/Nasdaq com 2 dias de defasagem (fechamento de 27/11) e **ignora completamente** a leitura própria do WIN (`leitura_win_cache`: vol percentil 0,028, tendência neutra), que diverge fortemente do "alta vol / forte baixa" atribuído aos outros 5 mercados. Essa leitura própria existe no estado mas não entra na fórmula de decisão. |
| **WinAgent** (sinal) | Detectou o rompimento corretamente conforme a regra programada (close > máxima das 20 barras). Mas a redução de confiança por divergência é **binária** (0,6 → 0,35 sempre, independente de o contexto estar 51% ou 100% convicto do lado contrário) — não há granularidade. |
| **CommitteeAgent** | Fórmula literal: `confiança_final = confiança_sinal × (0,5 + 0,5 × confiança_contexto)`. Achado relevante: essa fórmula **não diferencia concordância de discordância** — ela só escala pela "unanimidade" da classificação do contexto, não pelo fato de ser favorável ou contrário ao sinal. Resultado: quando o contexto está 100% convicto (mesmo que contrário), o multiplicador vai para 1,0× em vez de reduzir ainda mais a confiança. Nos 3 sinais de hoje isso produziu `0,35 × 1,0 = 0,35` sempre — o comitê, na prática, não acrescentou nenhuma redução adicional além da que o WinAgent já havia aplicado. Não houve contradição entre agentes (todos concordam internamente), mas há **redundância/circularidade** na cadeia de decisão para este cenário específico. |
| **RiskAgent** | Aplicou corretamente o risco fixo (1% nominal), o limite diário (3%, muito longe de ser atingido: 0,0046%) e o circuit breaker (3 perdas consecutivas, hoje só 1). Mecanicamente correto e consistente. Ponto de atenção: o limiar mínimo de confiança para aprovar (0,30) está a apenas **0,05 do valor fixo (0,35)** que qualquer sinal divergente sempre produz — ou seja, para este cenário recorrente, o veto de confiança oferece margem de segurança muito pequena. |

Nenhum agente produziu análise redundante no sentido de "texto inútil" — cada um tem uma função clara e distinta no pipeline. O ponto fraco não é volume de texto, é a **calibração matemática** entre WinAgent e CommitteeAgent (ver seção 8).

---

## 6. Análise quantitativa

| Métrica | Valor | Classificação |
|---|---|---|
| P&L realizado (dia) | -R$0,4624 (Trade 1) | Calculável |
| P&L não realizado (última marcação) | -R$0,0971 (Trade 2) | Calculável, ponto no tempo |
| Retorno % sobre capital (realizado) | -0,0046% | Calculável |
| Retorno % sobre capital (não realizado) | -0,00097% | Calculável, ponto no tempo |
| Risco planejado — Trade 1 (distância stop/entrada) | 0,459% do preço | Calculável |
| Risco planejado — Trade 2 | 0,138% do preço | Calculável |
| R-múltiplo — Trade 1 | **≈ -1,01R** (perda ≈ risco pleno planejado) | Calculável |
| R-múltiplo — Trade 2 (atual) | **≈ -0,70R** (ainda aberto) | Calculável, ponto no tempo |
| Win rate | 0% (0 de 1 trade fechado) | **Amostra insuficiente** — não tem valor estatístico |
| Profit factor / Expectancy / Drawdown estatístico | — | **Amostra insuficiente** (1 trade fechado) |
| Drawdown simples do dia (fato, não estatística) | R$0,46 (0,0046% do capital) | Calculável como fato pontual |
| Exposição | 1 posição por vez, nunca sobreposta; 1% do capital como notional por posição | Calculável |
| Performance por estratégia/confiança/horário | Todos os sinais hoje tiveram a mesma estratégia e a mesma confiança (0,35) | **Sem variância para comparar** — amostra insuficiente |

**Achado relevante de calibração (não é erro, é um ponto de clareza):** o texto do evento diz "risco fixo de 1,0% do capital", mas a perda real observada no stop-out (0,0046% do capital) é ~100x menor do que "1% do capital" sugere. Isso acontece porque o "1%" se refere ao **notional/tamanho da posição**, não ao valor efetivamente em risco até o stop — o risco real em R$ é `tamanho_notional × distância_stop_%`. O rótulo usado nos logs pode induzir a leitura errada de que o sistema arrisca 1% de capital por trade quando, de fato, arrisca uma fração muito menor (dependente da distância do stop). Ver seção 8, item com proposta de correção.

---

## 7. Avaliação do mercado e do sinal

- **Contexto macro informado à decisão:** risk-off, confiança máxima (1,00), unânime entre 5 mercados — mas 2 desses 5 (SP500, Nasdaq) usam fechamento de 2 dias atrás (27/11), não dado do próprio dia.
- **Leitura própria do WIN (não usada na decisão):** tendência neutra, volatilidade em percentil 0,028 (extremamente baixa) — **diverge fortemente** da classificação "alta volatilidade" usada para o resto do contexto. Esse dado existia no sistema mas não foi incorporado à fórmula de confiança.
- **Qualidade do rompimento:** sem dado de volume (filtro desligado por design) e sem série OHLC bruta persistida em disco para auditoria independente — não é possível avaliar objetivamente "força" do rompimento além do fato de que o preço de fechamento superou a máxima de 20 barras, nas duas ocasiões.
- **Reação do preço após a entrada:** Trade 1 reverteu e bateu o stop em ~46min; Trade 2, na última marcação, já percorreu ~70% da distância até o stop no sentido contrário à tese, 1 barra (5min) após a entrada.
- **Compatibilidade com os demais mercados:** nas duas entradas, o sinal de compra foi mantido mesmo com o contexto global unanimemente contrário — informação disponível e logada no momento da decisão, não uma conclusão retrospectiva.

Comportamento posterior do mercado (separado da informação disponível no momento): em ambas as entradas o preço se moveu contra a posição depois da entrada — não é possível afirmar causalidade com os dados disponíveis (amostra de 2), apenas registrar o fato.

---

## 8. Oportunidades de melhoria (achados reais, não hipotéticos)

### 8.1 — Redução de confiança binária no WinAgent
- **Evidência:** `agents/win_agent.py:81-93` — quando o sinal diverge do contexto, a confiança cai sempre para exatamente 0,35, independente de o contexto estar 51% ou 100% convicto do lado contrário. As 3 ocorrências de hoje confirmam isso literalmente.
- **Impacto potencial:** o sistema não distingue "divergência fraca" de "divergência forte" — trata-as de forma idêntica.
- **Gravidade:** baixa-média (comportamento é consistente e documentado, não é um bug silencioso).
- **Solução proposta:** escalar a penalidade pela própria `contexto.confidence` (ex: `confianca = base - 0,25*contexto.confidence` em vez de valor fixo).
- **Como testar sem comprometer o sistema atual:** simulação offline contra o histórico de eventos já registrado (e futuras sessões), comparando confiança produzida pela fórmula atual vs. a alternativa, sem alterar o motor em produção.

### 8.2 — Fórmula do Comitê não diferencia concordância de discordância
- **Evidência:** `agents/committee_agent.py:56-63` — `confiança_final = confiança_sinal × (0,5 + 0,5×confiança_contexto)`. Essa fórmula escala apenas pela unanimidade da classificação de contexto, não por ela ser favorável ou contrária ao sinal.
- **Impacto potencial:** em cenários de altíssima convicção contrária (como hoje, 1,00), o comitê efetivamente **não adiciona nenhuma redução extra** além da que o WinAgent já aplicou — o "duplo filtro" esperado conceitualmente colapsa em um único filtro na prática.
- **Gravidade:** média (achado de arquitetura, confirmado por leitura literal do código, não apenas suspeita).
- **Solução proposta:** fazer a fórmula considerar explicitamente o sinal de alinhamento (favorável/contrário), não só a magnitude da confiança do contexto.
- **Como testar:** reprocessar os eventos já logados de hoje e de sessões futuras com a fórmula alternativa, comparando confiança final resultante, sem tocar no motor ativo.

### 8.3 — Margem mínima entre confiança padrão de divergência (0,35) e limiar de veto do RiskAgent (0,30)
- **Evidência:** `agents/risk_agent.py:168-173`. As 3 ocorrências de hoje bateram exatamente 0,35 — 0,05 acima do veto.
- **Impacto potencial:** qualquer sinal divergente neste regime de mercado sempre passa pelo filtro de confiança, por uma margem muito pequena e constante — o filtro oferece pouca proteção real contra esse cenário específico.
- **Gravidade:** média.
- **Solução proposta:** revisar se 0,30 é o limiar correto, ou se o "piso" de divergência do WinAgent (0,35) deveria ser mais baixo.
- **Como testar:** simulação paramétrica offline sobre histórico acumulado (ainda insuficiente hoje — precisa de mais sessões antes de qualquer mudança real).

### 8.4 — Leitura própria de volatilidade do WIN não é usada na decisão
- **Evidência:** `leitura_win_cache` existe no estado persistido (percentil de vol 0,028 hoje) mas não aparece em nenhuma fórmula de confiança/contexto/risco revisada.
- **Impacto potencial:** o sistema ignora uma informação que, hoje, divergia fortemente ("baixa vol própria" vs. "alta vol" do contexto global) — pode ser um sinal relevante não aproveitado.
- **Gravidade:** baixa-média (achado de design, não de erro).
- **Solução proposta:** avaliar, com mais sessões, se incorporar essa leitura reduz falsos positivos de "divergência".
- **Como testar:** comparação retrospectiva de PnL com/sem essa variável adicional, sem alterar a execução ao vivo.

### 8.5 — Rótulo "risco fixo de 1,0% do capital" pode confundir
- **Evidência:** já detalhado na seção 6 — o "1%" é notional, não valor em risco até o stop.
- **Impacto potencial:** leitura errada do risco real do sistema por quem acompanha os logs.
- **Gravidade:** baixa (clareza, não segurança — o risco real observado foi menor que o nominal sugerido, não maior).
- **Solução proposta:** ajustar o texto do log/evento para "exposição nominal de 1% do capital" em vez de "risco fixo".
- **Como testar:** mudança de string de log, sem tocar em lógica de decisão — zero risco de regressão funcional.

### 8.6 — Gaps de candle e lock sobrescrito sem `sessao_id`
- **Evidência:** 2 eventos `gap_de_candles_detectado` e 1 `lock_obsoleto_sobrescrito` sem campo `sessao_id` (inconsistente com os outros 122 eventos).
- **Impacto potencial:** possível ciclo de análise perdido (gap) e possível condição de concorrência entre execuções do agendador (lock). Nenhum dano confirmado hoje.
- **Gravidade:** baixa hoje, mas é um sinal de atenção operacional para monitorar.
- **Solução proposta:** logar mais detalhe no evento de lock sobrescrito (quem criou, PID) e contar ciclos esperados vs. executados do agendador.
- **Como testar:** apenas instrumentação/log adicional — não altera lógica de decisão.

### 8.7 — ATR não persistido no registro final do Trade 1
- **Evidência:** campo `atr_referencia` existe no Trade 2 (ainda em memória/estado) mas não foi copiado para o registro final do Trade 1 em `paper_trading_trades.jsonl`.
- **Impacto potencial:** perde-se a rastreabilidade do dimensionamento do stop para trades já fechados.
- **Gravidade:** baixa, mas afeta auditoria futura (já intersecciona com os bugs de registro documentados em `docs/bug_registro_trade_incompleto_2026-11-30.md`).
- **Solução proposta:** incluir `atr_referencia` no payload persistido de todo trade fechado.
- **Como testar:** validar em ambiente de desenvolvimento que o campo aparece no próximo trade fechado, sem alterar trades já registrados.

---

## 9. Comparação com hipóteses alternativas (simulação analítica — nenhuma mudança real)

| Regra hipotética | Efeito hoje (simulado, não executado) |
|---|---|
| Operar normalmente (como ocorreu) | Trade 1: -R$0,46. Trade 2: aberto, -R$0,10 não realizado. |
| Exigir confiança ≥ 0,40 (hoje tudo ficou em 0,35) | Nenhum dos 3 sinais teria sido aprovado — evitaria a perda realizada, mas também qualquer eventual ganho que a mesma regra teria barrado em outros dias. Amostra de 1 dia não permite concluir que isso seria melhor no longo prazo. |
| Exigir alinhamento com contexto macro (vetar divergências) | Mesmo efeito acima — os 3 sinais de hoje eram todos divergentes. |
| Reduzir exposição pela metade em cenário de divergência | Trade 1 teria perdido ≈ -R$0,23 em vez de -R$0,46 (escala linear); Trade 2 teria PnL não realizado pela metade. Não é evidência de estratégia superior, apenas aritmética de redução de tamanho. |
| Não operar quando a leitura própria do WIN diverge do contexto global | Hoje teria bloqueado as mesmas 2 entradas (percentil de vol do WIN era "baixo" contra "alto" do contexto) — mesmo efeito das regras acima para esta amostra específica. |

Nenhuma dessas alternativas foi aplicada ao sistema real. O histórico de 10 anos da família de estratégia breakout (com filtro de volume ativo, timeframe diário — diferente do modo intraday de hoje) em `docs/research_log.md` mostra win rate 55%, profit factor 1,10, IC95% do win rate entre 46,1%–63,6% (inclui 50%) — ou seja, mesmo nesse backtest maior, **não há evidência estatística de edge direcional comprovado**. Isso não valida nem invalida o modo intraday de hoje (granularidade e filtro de volume diferentes), serve apenas como pano de fundo.

---

## 10. Relatório final

### DAILY QUANT REVIEW — resumo

- **Resultado financeiro:** capital R$10.000,00 → R$9.999,54 (-R$0,46 / -0,0046%). Praticamente neutro.
- **Trades:** 1 fechado (perda, por stop), 1 aberto (quase neutro, mas já ~70% do caminho até o stop em pontos), 1 sinal aprovado e bloqueado por pausa operacional.
- **Contexto de mercado:** risk-off, confiança máxima (1,00), unânime entre 5 mercados — mas com dados de 2 mercados defasados em 2 dias, e ignorando a leitura própria (divergente) do WIN.
- **Qualidade das decisões:** mecanicamente corretas e rastreáveis (nenhum agente contradisse outro, nenhuma execução corrompida), mas com calibração questionável na cadeia WinAgent→Comitê (redução de confiança binária + fórmula do comitê que não diferencia concordância/discordância).
- **Principais acertos:** stop, custos e slippage aplicados corretamente; nenhuma violação de regra de risco; circuit breaker e limite diário com ampla margem; rastreabilidade completa via logs/eventos.
- **Principais erros/achados:** nenhum erro de execução que tenha causado a perda — a perda foi um stop-out normal. Os achados reais são de **calibração e clareza** (itens 8.1 a 8.7), não de falha operacional grave.
- **Riscos identificados:** gap de candles, lock sobrescrito sem `sessao_id`, margem mínima entre confiança-padrão-de-divergência e veto de risco, rótulo de risco potencialmente confuso.
- **Melhorias sugeridas:** detalhadas na seção 8 — nenhuma requer alteração de estratégia/parâmetros com base em apenas 1 dia.

### SCORECARD

| Critério | Nota | Justificativa |
|---|---|---|
| Qualidade dos sinais | 5/10 | Regra de rompimento aplicada de forma consistente, mas sem confirmação de volume (desligado por design) e sem evidência estatística de edge no histórico da família de estratégia. Amostra de hoje (2 sinais iguais) não permite avaliar além disso. |
| Timing | 4/10 | Sinal é por natureza reativo (confirma só no close da barra) + atraso estrutural do yfinance (~15-20min) somado, quantificado de novo hoje (~15min de defasagem candle-vs-processamento). |
| Gestão de risco | 6/10 | Mecânica sólida e aplicada corretamente (stop, custos, limite diário, circuit breaker), mas margem de só 0,05 entre confiança-padrão-de-divergência e veto, e rótulo de "risco 1%" que não corresponde ao risco real em R$. |
| Contexto de mercado | 5/10 | Classificação internamente consistente, mas com 2/5 insumos defasados e ignorando a leitura divergente do próprio WIN. |
| Comitê | 5/10 | Matematicamente coerente e reproduzível, mas sua fórmula não diferencia concordância de discordância — na prática não adicionou filtro extra ao que o WinAgent já fez hoje. |
| Execução | 6/10 | Preços e stops registrados corretamente; nenhuma corrupção de dado; mas 3 anomalias operacionais no dia (2 gaps, 1 lock sem `sessao_id`) e 1 bloqueio de ~2h13 sobre um sinal aprovado. |
| Qualidade dos dados | 4/10 | Proxy (^BVSP) em vez do WIN futuro real, atraso estrutural confirmado, sem série OHLC bruta persistida para auditoria independente, 2 insumos macro defasados em 2 dias. |

### RESEARCH LOG

| # | Hipótese | Evidência observada | Teste necessário | Critério de validação | Status |
|---|---|---|---|---|---|
| 1 | Redução de confiança do WinAgent é binária, não escala com a magnitude da divergência | 3 sinais hoje, todos com confiança 0,35 idêntica | Simular fórmula escalada por `contexto.confidence` contra histórico acumulado | Comparar confiança/decisão resultante em mais sessões | Aberta — amostra insuficiente |
| 2 | Fórmula do Comitê não diferencia concordância/discordância, só unanimidade do contexto | Leitura literal do código: `0,35 × (0,5+0,5×1,0) = 0,35` sempre que `contexto.confidence=1,0`, favorável ou não | Nenhum teste de dado adicional necessário — é achado de lógica | Revisão de código/arquitetura | **Confirmada** (achado de design, não estatístico) |
| 3 | Margem de 0,05 entre confiança-padrão-de-divergência (0,35) e veto do RiskAgent (0,30) é pequena demais para filtrar este cenário | 3/3 ocorrências hoje bateram exatamente 0,35 | Simulação paramétrica offline sobre histórico futuro | Nenhuma mudança de parâmetro sem mais sessões | Aberta |
| 4 | Leitura própria de volatilidade do WIN (ignorada na decisão) divergia do contexto global usado | `leitura_win_cache`: vol percentil 0,028 vs. contexto "alta vol" em todos os 5 mercados | Comparar PnL retrospectivo com/sem essa variável | Amostra maior necessária | Aberta |
| 5 | Defasagem ~15min entre candle-base e instante de processamento pode ser relevante para holding máximo de 60min | `data_entrada_ts` (15:20) vs. evento `entrada_executada` (15:35) no Trade 2 | Medir distribuição desse atraso em mais sessões e correlação com resultado | Comparação preço-candle vs. preço-real no instante de processamento | Aberta |
| 6 | 2 gaps de candle indicam ciclos perdidos pelo agendador, possível sinal intermediário não detectado | Eventos `gap_de_candles_detectado` às 10:55 e 11:40 | Instrumentar contagem ciclos esperados vs. executados | Nenhum sinal perdido confirmado até agora | Aberta — sem evidência de impacto real |
| 7 | Evento de lock sobrescrito sem `sessao_id` pode indicar concorrência entre execuções do motor | Evento às 15:00, único sem esse campo entre 123 | Logar mais detalhe (PID/origem) na próxima ocorrência | Nenhuma correção sem mais ocorrências | Aberta |
| 8 | ATR do Trade 2 (~123pts) é ~3,3x menor que o estimado do Trade 1 (~408pts) — queda real de vol intradiária ou instabilidade de cálculo | Campo `atr_referencia` do Trade 2; ATR do Trade 1 inferido (não persistido) | Persistir ATR em todo trade futuro e comparar série intradiária | Comparação direta entre múltiplos trades/dias | Aberta — limitada por dado indisponível no Trade 1 |

---

*Nenhuma estratégia, parâmetro, stop, posição ou dado histórico foi alterado durante esta análise. O sistema permanece no mesmo estado operacional (`RUNNING`, pausa de novas entradas inativa, Trade 2 aberto) em que estava antes desta revisão.*
