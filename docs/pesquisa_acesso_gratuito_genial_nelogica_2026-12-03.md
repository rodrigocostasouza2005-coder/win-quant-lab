# PESQUISA — Acesso gratuito ao WIN real via Genial/Nelogica e alternativas

Resposta à diretriz "MARKET DATA DO WIN COM CUSTO ZERO ABSOLUTO" (2026-12-03). Pesquisa 100% pública (WebSearch/WebFetch) — sem acesso à conta pessoal do Rodrigo na Genial. Nenhum código alterado.

## 1. Genial + Profit — o que a conta já permite

A Genial oferece as plataformas Profit (One/Plus/Pro/Scalper Pro/Ultra) sem mensalidade, mas **todas as versões gratuitas exigem operação real mensal mínima em minicontratos (WIN/WDO/BIT/WSP) com RLP ativo** para manter o acesso — confirmado em múltiplas fontes: [blog Nelogica sobre Genial](https://blog.genialinvestimentos.com.br/nelogica/), [landing page oficial "Profit One a custo zero"](https://lp.genialinvestimentos.com.br/profit-one/), [página de suporte Genial sobre contratação](https://suporte.genialinvestimentos.com.br/hc/pt-br/articles/360055396912-Como-contratar-a-plataforma-Profit). Termos públicos da Genial: *"Genial tem o direito de suspender o acesso ao Profit em qualquer momento, ou oferecer acesso a uma versão mais básica, caso identifique ausência de operações em conta real envolvendo minicontratos de índice ou dólar."*

**Isso desqualifica esse caminho pela regra explícita do Rodrigo** ("nenhuma exigência de volume operado em conta real").

Reverifiquei se isso é peculiaridade da Genial ou padrão do mercado — pesquisei outras 6 corretoras (CM Capital, Ativa, Modal Mais, Nova Futura, Clear, Inter): **todas sem exceção exigem RLP ativo + operação real mínima mensal** (de 1 a 230 minicontratos, dependendo da corretora/versão) para manter qualquer versão do Profit grátis. Não é uma política isolada da Genial — é o modelo de negócio padrão de "Profit grátis" no mercado brasileiro inteiro, sem exceção encontrada em 7 corretoras pesquisadas.

**O que só o Rodrigo pode confirmar logado na própria conta**: qual versão específica do Profit sua conta Genial tem contratada hoje, e se ela já está ativa/suspensa. Isso não muda a conclusão abaixo (mesmo confirmando acesso ativo, a trava de volume real continua existindo).

## 2. ProfitDLL — a pergunta técnica central, respondida

Mesmo hipoteticamente aceitando o Profit grátis (o que já está descartado pela regra de volume real): **ProfitDLL é SEMPRE uma licença separada e paga da Nelogica, nunca incluída em nenhuma versão do Profit, de nenhuma corretora** — confirmado via [página oficial da Nelogica "Como obter acesso à ProfitDLL"](https://ajuda.nelogica.com.br/hc/pt-br/articles/51583791325211-Como-obter-acesso-%C3%A0-ProfitDLL): é uma licença "DLL Feed" distinta, contratada separadamente em "Assinaturas" no site da Nelogica, com chave de ativação própria. Preço não publicado — contratação via e-mail comercial (`corporativo@nelogica.com.br`).

**Conclusão dupla**: "ter Profit grátis da Genial" e "poder usar ProfitDLL em Python sem custo extra" são duas coisas completamente diferentes, como suspeitado. Mesmo que o Rodrigo aceitasse operar volume real (o que ele rejeitou explicitamente), ainda precisaria pagar pela ProfitDLL separadamente para ter qualquer integração Python.

## 3. Alternativas gratuitas genuínas — nenhuma encontrada

Reforcei a pesquisa de ontem (que já tinha descartado yfinance/TradingView/Investing.com/BRAPI/AwesomeAPI para dado intraday real do WIN). Pesquisa adicional de hoje, focada em distinguir indicativo vs. negociado: a maioria das cotações públicas gratuitas de WIN (ex: Investing.com, TradingView sem conta) são **indicativas e/ou atrasadas**, não o preço efetivamente negociado em tempo real na B3 — não contam como solução real, mesmo quando "parecem" tempo real visualmente.

Nenhuma fonte 100% gratuita (sem trial, sem cadastro com compromisso comercial, sem exigência de volume real) com dado intraday **negociado** (não indicativo) do contrato futuro WIN foi encontrada.

## 4. Limitações desta pesquisa

- Não verifiquei login real da conta Genial do Rodrigo (não tenho acesso) — a confirmação de qual versão do Profit está ativa hoje na conta dele é algo que só ele pode checar, mas não afeta a conclusão (a trava de volume real é estrutural, independente da versão).
- Preço da ProfitDLL não está publicado — se um dia o orçamento zero for revisado, a pergunta pronta para a Nelogica seria: "Qual o custo da licença DLL Feed, isoladamente, sem precisar de conta Profit ativa em nenhuma corretora?"

## 5. É possível alimentar o win-quant-lab sem custo hoje?

**Não.** Com as restrições inegociáveis desta diretriz (zero pagamento, zero trial, zero cadastro com compromisso comercial, zero volume operado real), **não existe caminho técnico e legítimo para obter dado intraday real (negociado, não indicativo) do contrato futuro WIN hoje**. Isso não é falta de esforço de pesquisa — é o estado real do mercado de dados de derivativos B3: toda via gratuita de acesso ao Profit (de qualquer corretora, incluindo Genial) está condicionada a operação real, e a única via de integração programática (ProfitDLL) é paga independentemente disso.

O laboratório continua, portanto, corretamente classificado como `PROXY`, com novas entradas bloqueadas — nenhuma mudança de código recomendada ou feita nesta pesquisa.
