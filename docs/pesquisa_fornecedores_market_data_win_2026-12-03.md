# PESQUISA — Fornecedores de Market Data real do WIN (B3)

Resposta à missão "MISSÃO PRIORITÁRIA — ENCONTRAR E VIABILIZAR MARKET DATA REAL DO MINI ÍNDICE WIN" (2026-12-03). Decisão de contratar um fornecedor pago já foi tomada pelo Rodrigo nesta missão — isto é pesquisa comercial, **nenhuma contratação, pagamento ou alteração de código foi feita**. Pesquisa via busca web em fontes públicas (sites oficiais dos fornecedores, documentação pública, PDFs oficiais da B3), nada inventado.

---

## 1. Fornecedores identificados

| Fornecedor | O que é | Evidência |
|---|---|---|
| **Cedro Technologies** | Redistribuidor oficial licenciado de market data da B3. REST API + Socket API + WebSocket API. | [cedrotech.com](https://cedrotech.com/solucoes-cedro/dados-do-mercado-financeiro/), [docs.cedrotech.com](https://docs.cedrotech.com/) |
| **Nelogica (ProfitDLL / Data Solution)** | Biblioteca nativa Windows que conecta à mesma infraestrutura de market data do Profit. Cotação tick-a-tick, book de ofertas, histórico. | [blog.nelogica.com.br/api-de-dados-da-b3](https://blog.nelogica.com.br/api-de-dados-da-b3/), [GitHub: profitdll-wrapper](https://github.com/diogojrdev/profitdll-wrapper) |
| **B3 direta (UP2DATA / Market Data B3)** | Acesso direto à bolsa, sem intermediário — exige link dedicado homologado. | [Política Comercial Market Data B3 v3.0.3.0 (PDF oficial)](https://www.b3.com.br/data/files/FF/A6/59/9B/9F3529106EEC8429AC094EA8/Politica%20Comercial%20de%20Market%20Data%20v3.0.3.0.pdf), [UP2DATA Política Comercial 2.4.1 (PDF)](https://www.b3.com.br/data/files/AB/61/39/95/436C7910C2881879AC094EA8/UP2DATA_Politica%20Comercial%202.4.1.pdf) |
| **Corretoras com Profit/RLP gratuito** (Ativa, Nova Futura, Toro) | Acesso gratuito ao Profit Pro (dado tempo real) em troca de operar volume mínimo real de WIN/WDO periodicamente. | [modalmais.com.br/guia-de-plataformas/profit-pro-gratis](https://www.modalmais.com.br/guia-de-plataformas/profit-pro-gratis/), [ativainvestimentos.com.br/trader](https://ativainvestimentos.com.br/trader) |
| **Quantavis** | **Não encontrado.** Pesquisei especificamente — nenhuma evidência de que existe um provedor de market data B3 com esse nome. Não incluído na matriz por falta de evidência real (regra do Rodrigo: não inventar cobertura). |
| Bloomberg / Refinitiv / outros provedores institucionais globais | Existem, mas são tipicamente contratos corporativos de alto custo (ordem de milhares de USD/mês), fora do porte deste laboratório. Não pesquisados em profundidade — citados só por completude, descartados por desproporção óbvia de custo vs. escala do projeto. |

---

## 2. Requisitos técnicos — confirmado por fornecedor

| Requisito | Cedro Technologies | Nelogica (ProfitDLL) | B3 direta | Corretora c/ Profit grátis |
|---|---|---|---|---|
| Contrato WIN vigente | **Confirmado** — artigo dedicado confirma cobertura WIN/WDO ([cedrotech.com/blog/mini-indice-e-mini-dolar](https://cedrotech.com/blog/mini-indice-e-mini-dolar/): *"contratos futuros de mini-índice (WIN) e mini dólar (WDO)"*) | **Confirmado** — é a mesma infraestrutura do Profit, plataforma usada para operar WIN/WDO diretamente | **Confirmado** (fonte primária — é a própria bolsa) | **Confirmado** (mesma infra Nelogica) |
| Tempo real (não delay) | **Confirmado, mas com ressalva** — *"dados podem ser obtidos em tempo real ou em delay"* — tempo real é um TIER separado, não o padrão | **Confirmado** — ProfitDLL é "tick a tick" | **Confirmado** (fonte primária) | **Confirmado** (mesma infra) |
| WebSocket/streaming | **Confirmado** — API WebSocket dedicada, JSON streaming | **Não confirmado via WebSocket** — ProfitDLL usa callback de thread C nativa (stdcall), não é WebSocket, mas é push/streaming de fato | Depende do canal contratado (UMDF tem opção streaming) | Mesma infra Nelogica |
| OHLCV intraday | **Confirmado** | **Confirmado** | **Confirmado** | **Confirmado** |
| Times & trades | **Confirmado** — *"Histórico de negociações"* listado explicitamente | **Confirmado** — livro de ofertas + negócios | **Confirmado** | **Confirmado** |
| Histórico intraday p/ backtest | **Confirmado** (API End-of-Day + API de cotação histórica) | **Confirmado** (Data Solution inclui histórico) | **Confirmado** | **Não confirmado** (não pesquisado em detalhe — provável mesma infra) |
| Identificação de contrato/vencimento | **Não confirmado** — nenhuma página encontrada documenta o formato de símbolo (ex: WINZ26) explicitamente | **Não confirmado** — mesma lacuna, documentação pública não detalha isso | **Não disponível para verificação** (não é público) | Idem Nelogica |
| Timestamp de origem | **Não confirmado explicitamente**, mas implícito em qualquer feed tick-a-tick | **Não confirmado explicitamente**, mesma situação | **Confirmado** (regulatório, B3 é obrigada a registrar) | Idem Nelogica |
| Documentação técnica pública | **Confirmado** — `docs.cedrotech.com`, portal de desenvolvedor público | **Parcial** — existe (blog.nelogica.com.br tem vários artigos), mas página de "como obter acesso" bloqueou acesso automatizado (HTTP 403) nesta pesquisa | Documentos oficiais (PDFs de política comercial) são públicos, mas não é documentação de API | Documentação é a mesma da Nelogica |
| Autenticação automatizável | **Confirmado** — token via endpoint `/external-token` | **Confirmado** — biblioteca nativa, autenticação programática faz parte do uso normal | Depende do canal | Idem Nelogica |
| Reconexão após interrupção | **Não confirmado/não documentado publicamente** nesta pesquisa | **Não confirmado/não documentado publicamente** nesta pesquisa | Não aplicável a este nível de pesquisa | Idem |
| Restrição de uso p/ paper trading / automação | **Não encontrada nenhuma restrição explícita** contra uso para paper trading/pesquisa | **Não encontrada restrição** — ProfitDLL é desenhada justamente para "quants e empresas que integram dados a sistemas próprios" | Regulado pela Política Comercial de Market Data (uso comercial tem regras de distribuição, mas uso próprio não-redistribuído é o caso comum) | **Restrição real relevante**: para manter o acesso GRATUITO, é necessário operar volume mínimo real periodicamente — ver seção 5 |

---

## 3. Análise comercial

### Cedro Technologies
- **Preço mensal**: **não publicado**. Todas as páginas direcionam para contato comercial (`contato@cedrotech.com`, formulário "fale com especialista").
- **Trial gratuito confirmado**: **7 dias**, com documentação liberada durante o teste (achado concreto via busca: *"Market Data Cedro can be tested for free for 7 days"*).
- **Taxa de instalação / custo de acesso ao mercado futuro B3 separado**: não encontrado publicamente — pergunta pendente para o fornecedor.
- **Necessidade de conta em corretora**: não encontrada exigência disso — Cedro se posiciona como revendedor de dados, independente de corretora.
- **Necessidade de licença profissional/empresarial**: não esclarecido publicamente — provável que exista diferenciação pessoa física vs. empresa, mas não confirmado.

### Nelogica (ProfitDLL / Data Solution)
- **Preço mensal**: **não publicado**. Página de contratação direciona para e-mail comercial (`corporativo@nelogica.com.br`) para quem ainda não tem o produto.
- **Trial gratuito**: não confirmado explicitamente para o Data Solution "puro" (há trial do Profit via corretora, que é outro produto/modelo — ver seção corretoras abaixo).
- **Necessidade de conta em corretora**: **esta é a parte mais incerta da pesquisa** — a via "gratuita" (Profit via corretora) claramente exige conta e operação real; não ficou claro se o Data Solution/ProfitDLL "puro" (contratado direto com a Nelogica, sem vínculo de corretora) também exige isso ou é um produto comercial independente. **Pergunta pendente obrigatória para o fornecedor.**
- **Integração Python**: **confirmado concretamente** — existe wrapper Python publicado no PyPI (`profitdll-wrapper`, Python ≥3.10, Windows), e um segundo wrapper community (`DataFeed-ProfitDLL` no GitHub). Isso é uma vantagem prática real para o win-quant-lab, que já roda em Windows.

### Corretoras com Profit/RLP gratuito (Ativa, Nova Futura, Toro)
- **Custo nominal**: R$0 — mas **com uma condição que precisa ficar muito clara**: para manter o acesso gratuito, é necessário **operar um volume mínimo real de WIN/WDO periodicamente** (ex: Nova Futura — "1 minicontrato de WIN ou WDO com RLP ativa"; Ativa — "6 pregões com RLP ativo"; Toro — "operar ao menos 1 minicontrato... no intervalo de 30 dias"). **Isso entra em conflito direto com o princípio inegociável desta missão ("não enviar ordens reais")** — a menos que o Rodrigo decida separar isso em duas contas/atividades distintas: uma pessoa física operando manualmente um volume mínimo irrelevante por conta própria (fora do sistema automatizado) só para manter o feed de dados grátis, e o laboratório automatizado consumindo esse feed separadamente, nunca enviando ordem ele mesmo. É uma linha tênue que precisa de decisão explícita do Rodrigo, não leve por padrão.

### B3 direta (UP2DATA)
- **Confirmado por documento oficial**: taxa de acesso direto **R$ 1.547/mês**, acesso indireto **R$ 774/mês** ([Política Comercial UP2DATA 2.4.1, PDF oficial](https://www.b3.com.br/data/files/AB/61/39/95/436C7910C2881879AC094EA8/UP2DATA_Politica%20Comercial%202.4.1.pdf)) — **mais** taxas adicionais por usuário/canal, **mais** a necessidade de contratar um link técnico dedicado homologado com uma operadora de telecom. **Claramente desproporcional para o porte deste laboratório** — essa é a via que os distribuidores (Cedro) existem justamente para evitar, absorvendo esse custo de infraestrutura e revendendo em escala menor.

**Resumo honesto**: **nenhum preço de assinatura mensal de Cedro ou Nelogica foi encontrado publicamente** — isso não é falha de busca, é política comercial deliberada de ambos (modelo "fale com vendas"). As únicas 2 cifras REAIS e confirmadas nesta pesquisa são as taxas da B3 direta (R$1.547/R$774) e o custo R$0 condicional das corretoras.

---

## 4. Matriz comparativa

| Critério | Cedro Technologies | Nelogica/ProfitDLL | B3 direta | Corretora c/ Profit grátis |
|---|---|---|---|---|
| 1. WIN em tempo real | Confirmado | Confirmado | Confirmado | Confirmado |
| 2. Qualidade/frequência dos dados | Confirmado (tick-a-tick, book L1/L2) | Confirmado (tick-a-tick) | Confirmado (fonte primária) | Confirmado |
| 3. WebSocket/streaming | Confirmado | Não confirmado (é callback nativo, não WebSocket, mas é push real) | Não disponível (depende do canal contratado) | Não confirmado |
| 4. Histórico intraday | Confirmado | Confirmado | Confirmado | Não confirmado |
| 5. Facilidade integração Python | Não confirmado (API REST/WebSocket é linguagem-agnóstica, deveria funcionar, mas nenhum SDK Python oficial encontrado) | **Confirmado** (wrapper PyPI publicado, Windows nativo) | Não disponível | Mesma base Nelogica |
| 6. Confiabilidade | Confirmado (redistribuidor oficial B3 há anos, usado amplamente) | Confirmado (infraestrutura do Profit, plataforma madura) | Confirmado (é a própria bolsa) | Confirmado (mesma infra) |
| 7. Licenciamento | Confirmado como redistribuidor oficial licenciado | Não confirmado publicamente o status de licença formal (mas é distribuidor estabelecido) | Confirmado (regulador) | Depende da licença da corretora |
| 8. Custo mensal | Não disponível (sob consulta) | Não disponível (sob consulta) | Confirmado: R$774-1.547+/mês | Confirmado: R$0, condicional a operação real |
| 9. Período de teste | **Confirmado: 7 dias grátis** | Não confirmado | Não disponível | Não aplicável (é permanente, condicional) |
| 10. Adequação ao win-quant-lab | **Alta** (API moderna, trial disponível, sem exigir corretora) | **Alta**, com ressalva de incerteza sobre corretora (pendente) | **Baixa** (custo/complexidade desproporcional) | **Baixa** (conflita com "sem ordem real") |

---

## 5. Recomendação (3 cenários)

### Melhor custo-benefício: **Cedro Technologies**
Trial de 7 dias confirmado e gratuito, API REST+WebSocket moderna e documentada publicamente, nenhuma exigência de conta em corretora encontrada, redistribuidor oficial estabelecido. A ausência de preço público não é um problema maior que o da Nelogica (mesma situação) — mas o trial gratuito dá a chance de validar tecnicamente ANTES de qualquer custo, o que nenhum outro candidato oferece com a mesma clareza.

### Melhor qualidade técnica: **Nelogica (ProfitDLL/Data Solution)**
É a infraestrutura usada pela própria plataforma de trading mais estabelecida do mercado brasileiro de day trade, com wrapper Python já publicado e testado pela comunidade (reduz risco de integração). A incerteza real é só comercial (preço, e se exige corretora) — tecnicamente é o candidato mais robusto para tick-a-tick de WIN/WDO especificamente.

### Melhor para começar rápido: **Cedro Technologies (trial de 7 dias)**
É o único caminho desta pesquisa com um processo de início claro e sem custo imediato: contatar, começar o trial, testar tecnicamente o protocolo de aceitação (seção 7) dentro da própria janela de 7 dias, e só então decidir se vale pagar.

**Recomendação prática**: comece a conversa comercial com a Cedro (trial de 7 dias sem risco) e, em paralelo, mande a pergunta de preço/corretora para a Nelogica — com as duas respostas em mãos, a decisão final fica muito mais informada do que está hoje. **Evite** a via "corretora com Profit grátis" para este projeto especificamente, a menos que o Rodrigo decida explicitamente aceitar operar volume mínimo real por fora do sistema automatizado — isso é uma decisão de risco/compliance pessoal dele, não uma recomendação técnica.

---

## 6. Plano de integração com o projeto (design, não implementado)

A arquitetura atual já foi desenhada para isto desde 2026-11-30 — a troca de fonte é, por design, uma mudança de ADAPTER, não uma reescrita:

```
Novo: CedroSource / ProfitDLLSource (implementa IntradayDataInterface,
      mesmo contrato de engine/intraday_data_source.py::YFinanceIntradaySource)
  -> engine/price_sanity.py::normalizar_ordem_e_duplicatas()  [REAPROVEITADO, sem mudança]
  -> engine/price_sanity.py::validar_candles_ohlc()           [REAPROVEITADO, sem mudança]
  -> engine/data_provenance.py::classificar_fonte_win_atual() [PRECISA mudar -- ver seção 7,
                                                                 so retorna REAL apos passar
                                                                 o protocolo de aceitacao]
  -> engine/paper_trading_engine.py::tick()                   [gate ja existente, sem mudar
                                                                 a logica -- so o status mudado
                                                                 por classificar_fonte_win_atual()
                                                                 passa a desbloquear entradas]
  -> engine/observability.py                                  [REAPROVEITADO -- ja deriva
                                                                 metricas de eventos reais,
                                                                 sem exigir mudanca de schema]
```

Pontos específicos:
- **Nenhuma estratégia, agente ou motor de risco muda.** A troca de fonte só afeta `engine/data_source.py`/`engine/intraday_data_source.py` (hoje `YFinanceIntradaySource`) — a nova classe implementa o mesmo `Protocol` (`IntradayDataInterface.load_intraday`), então `agents/`, `engine/backtest.py`, `engine/paper_trading_engine.py` não precisam saber qual fonte concreta está por trás.
- **O contrato/vencimento vigente** (campo hoje sempre `None` em `QuoteProvenance`) passaria a ser preenchido de verdade pela primeira vez — a nova fonte precisa expor isso explicitamente (ver pergunta pendente na seção 8 sobre formato de símbolo WINZ26-like).
- **`classificar_fonte_win_atual()` só pode retornar `REAL`/`DELAYED` depois que o protocolo de aceitação da seção 7 passar** — nenhuma mudança de código libera isto automaticamente só porque uma nova classe de fonte foi plugada.
- **`engine/observability.py` não precisa de nenhuma mudança** — ele já deriva tudo de `events.jsonl`/`trades.jsonl`/log do scheduler, que continuam existindo exatamente da mesma forma independente da fonte.

---

## 7. Protocolo de aceitação — quando o status pode virar REAL

`classificar_fonte_win_atual()` só pode deixar de retornar sempre `PROXY` quando TODOS os itens abaixo forem comprovados com evidência registrada (não "o fornecedor disse que sim"):

1. **Identificação inequívoca do contrato WIN vigente**: a resposta da API precisa incluir o código do contrato (ex: formato `WINZ26`) e a data de vencimento, verificável contra o calendário de vencimentos públicado pela B3.
2. **Confirmação da origem**: inspeção manual de pelo menos 1 resposta completa da API, confirmando que vem do canal de market data contratado (não de um cache/proxy do próprio fornecedor que não documentou).
3. **Comparação com referência independente**: comparar o preço/candle do novo feed contra pelo menos 1 fonte adicional no mesmo instante (ex: o preço do WIN exibido no site da B3, ou um segundo fornecedor, mesmo que manual/visual) — divergência maior que um limiar razoável (a definir, ex: alguns pontos) deve bloquear a promoção a REAL.
4. **Verificação de timestamps**: `timestamp_cotacao` do feed precisa corresponder ao horário real de pregão (comparado contra o relógio do sistema, com tolerância de poucos segundos para tempo real, ou o delay declarado se for DELAYED).
5. **Comparação de OHLCV**: candles formados a partir do novo feed precisam ter Open/High/Low/Close/Volume internamente consistentes (High ≥ todos, Low ≤ todos) — reaproveita `engine/price_sanity.py::validar_candles_ohlc` como primeira linha de defesa, mas a validação de ACEITAÇÃO inicial deve ser manual/supervisionada, não só automática.
6. **Teste de interrupção e reconexão**: desconectar deliberadamente a fonte (ex: desligar a rede) e confirmar que o sistema detecta a queda, reporta `status=UNAVAILABLE` (nunca mantém `REAL` com dado parado), e reconecta sozinho quando a rede voltar — sem duplicar nem reprocessar incorretamente (reaproveita a lógica de replay já validada no incidente de 2026-12-01).
7. **Teste de atualização contínua**: rodar por pelo menos 1 pregão completo (idealmente mais de 1), confirmando via `engine/observability.py` que os contadores de tick/candle avançam de forma consistente com o horário de pregão real.
8. **Verificação de duplicata/fora de ordem**: reaproveita `engine/price_sanity.py::normalizar_ordem_e_duplicatas` — já implementado e testado (20+ testes), só precisa ser exercitado contra dado real do novo fornecedor antes da promoção.

**Nenhum destes itens foi executado nesta missão** — não há fornecedor contratado ainda. Isto é o protocolo que deve rodar ANTES de qualquer promoção futura de status.

---

## 8. Perguntas pendentes para encaminhar aos fornecedores

### Para Cedro Technologies
1. Qual o preço mensal para acesso em tempo real (não delay) ao contrato futuro WIN, para uso de pesquisa/paper trading (sem envio de ordens)?
2. Existe taxa de instalação ou setup, além da mensalidade?
3. O acesso ao mercado futuro B3 tem custo adicional separado da mensalidade base da Cedro?
4. É necessário ter conta em alguma corretora para contratar o Market Data da Cedro?
5. Qual o formato exato do símbolo para identificar o contrato WIN vigente e seu vencimento (ex: WINZ26)?
6. Existe SDK ou exemplo oficial em Python, ou a integração é via REST/WebSocket puro (qualquer linguagem)?
7. Qual a política de reconexão automática em caso de queda de conexão — o cliente precisa implementar isso, ou o protocolo já lida com isso nativamente?
8. Os dados podem ser usados para alimentar um motor de paper trading próprio (sem envio de ordens reais), ou há restrição contratual específica para esse uso?
9. Como funciona exatamente o trial de 7 dias — dá acesso ao canal de tempo real do WIN, ou só a dados delayed/end-of-day?

### Para Nelogica
1. É possível contratar o Data Solution/ProfitDLL de forma independente, sem vínculo com conta em corretora parceira?
2. Qual o preço mensal (ou faixa de preço) para uso de pesquisa quantitativa/paper trading, sem envio de ordens?
3. Existe algum trial gratuito para avaliação técnica antes de contratar?
4. O wrapper Python da comunidade (`profitdll-wrapper`, PyPI) é compatível com a versão atual da DLL, ou é necessário usar C++/C#/Delphi diretamente?
5. Qual o formato de identificação do contrato WIN vigente e vencimento retornado pela API?

---

## 9. Rascunho de e-mail (para o Rodrigo revisar e enviar — nada foi enviado)

**Para: contato@cedrotech.com**
**Assunto: Solicitação de orçamento e teste — Market Data WIN (uso em laboratório de pesquisa quantitativa)**

> Olá,
>
> Estamos avaliando a contratação do Market Data Cedro para alimentar um laboratório de pesquisa quantitativa e paper trading (sem envio de ordens reais), com foco no contrato futuro de Mini Índice (WIN) da B3.
>
> Gostaríamos de solicitar:
>
> 1. Orçamento para acesso em tempo real (não delayed) ao WIN, para uso de pesquisa/pessoa física ou pequena operação — incluindo eventuais taxas de instalação ou custo adicional de acesso ao mercado futuro B3.
> 2. Confirmação se é necessário ter conta em corretora parceira para contratar o serviço.
> 3. Detalhes sobre o teste gratuito de 7 dias mencionado no site — especificamente se ele dá acesso ao canal de tempo real do WIN durante o período de teste.
> 4. Formato de símbolo usado para identificar o contrato WIN vigente e seu vencimento.
> 5. Disponibilidade de SDK ou exemplos oficiais em Python, caso existam, além da documentação REST/WebSocket já disponível publicamente.
>
> Ficamos no aguardo do retorno.
>
> Atenciosamente,
> [Rodrigo]

---

## CRITÉRIO DE SUCESSO (avaliação honesta)

A missão definiu sucesso como "uma decisão fundamentada sobre qual fornecedor pode efetivamente entregar dados reais do WIN". Com a pesquisa pública disponível, a decisão fundamentada possível hoje é:

**Cedro Technologies é o candidato mais pronto para avançar primeiro** — não porque seja comprovadamente o mais barato (nenhum preço foi confirmado para nenhum dos 2 candidatos principais), mas porque é o único com um caminho de entrada sem custo e sem compromisso (trial de 7 dias) para validar tecnicamente antes de qualquer decisão financeira. **Nelogica permanece como alternativa forte em paralelo**, especialmente pela integração Python já publicada pela comunidade, mas com uma incerteza comercial real (exigência ou não de corretora) que precisa de resposta direta do fornecedor antes de avançar.

**Nenhum fornecedor foi validado tecnicamente ainda** — essa pesquisa é a base para iniciar contato comercial, não uma aprovação. O protocolo de aceitação (seção 7) continua sendo o único caminho legítimo para `classificar_fonte_win_atual()` deixar de retornar `PROXY`. Nenhuma trava foi alterada, nenhum dado real foi inventado, nenhuma ordem foi ou será enviada nesta missão.
