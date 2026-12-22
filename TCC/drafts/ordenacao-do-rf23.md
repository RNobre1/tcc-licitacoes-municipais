---
tipo: draft
destino: "texto/tcc1/secoes/04-desenvolvimento.tex (Arquitetura da solução) e 03-metodologia.tex (Avaliação, R1 e R2)"
status: revisado
tags: [c16, rf23, ordenação, proximidade, emendas, protocolo]
---

# Ordenação do RF23 e emendas ao protocolo: mapa de cada afirmação para a fonte

> **Status:** revisado. O trecho já está nos `.tex`; esta nota guarda o mapa
> afirmação → fonte do item C16, o estado vigente de cada emenda e o que ficou
> marcado como pendência.

Convenção da coluna **Tipo**: *decisão* é o que o autor decidiu e registrou;
*medição* é número do projeto; *fonte* é literatura lida; *aritmética* é conta
que o leitor refaz; *inferência* é raciocínio do autor, declarado como tal no
texto; *código* é o comportamento do sistema hoje.

## Estado vigente das emendas de 28/10

| Emenda | Em 28/10 | Estado em 22/12/2026 | Onde está no texto |
|---|---|---|---|
| Regra de ordenação | Lexicográfica por faixa, limites provisórios 0,80 e 0,60 | **Vigente.** Os limites seguem provisórios; a C15 está aberta e o ajuste só os fixa depois. Evidência de 01/12 de que a faixa larga deixa a proximidade mandar demais | Arquitetura, parágrafos 1 e 2 |
| Proximidade | \|ln(p/e)\|, fator com sentido | **Vigente.** O 03/11 fixou duas casas na tela; 27/11 estendeu à semelhança | Arquitetura, parágrafos 5 a 8 |
| P1, R2 como curva | Sem estimativa mais estimativa = gabarito com ruído log-normal, σ = 0 como limite superior | **Vigente**, com a grade fixada em 24/11 (σ em {0; 0,10; 0,25; 0,50; 1,00}, referência 0,25) e a linha de base só-preço. **Mudou o alcance:** na escala nacional, o R2 se reduz ao R1 e o G(σ) é o resultado que discrimina (C24, 05/12) | Metodologia, critério de R2 |
| P2, preço esperado antes dos candidatos na C5 | Pedir o preço esperado antes de mostrar os candidatos, na sessão C5, e registrar a origem | **Superada pela C33 (15/12).** O palpite sai de cerca de 20 itens já cotados, fora do relógio e depois do último item cronometrado, na sessão do R3 de janeiro, sem candidatos à vista. A origem continua registrada, em quatro classes. O erro se mede contra a média geométrica dos preços escolhidos, e não contra o preço que ela escolhe ao buscar. Pedi-lo antes dos candidatos dentro dos itens cronometrados mudaria a definição do tempo da C19 | Metodologia, observação de uso, e a frase final do critério de R2 |
| P3, preço visível ou oculto sorteado por item | No julgamento às cegas da C5 | **Sem decisão registrada.** O julgamento do R1 é cego a preço em todos os pares desde 05/12 (C23), e por isso não estima a ancoragem. O destino da P3 é a C39, aberta em 22/12, que vai ao autor. O texto a descreve como planejada e ainda não executada, dentro de `\pendente` | Metodologia, fim do critério de R2 |
| R1 declara a chave que mede | R1 passa a declarar a chave de ordenação | **Vigente.** R1 conta a ordem do escore do método, sem preço esperado; a ordem do RF23 sem preço é a da semelhança | Metodologia, critério de R1 |
| Informar a orientação | Reunião de 07/11 | **Fechada em 08/12** por decisão do autor: a orientação lê a decisão no texto, e este item é o que a cobre | Não entra no texto |

## Mapa afirmação → fonte

### Arquitetura da solução (`04-desenvolvimento.tex`)

| # | Afirmação | Fonte | Tipo |
|---|---|---|---|
| A1 | O RF23 manda ordenar pelas duas dimensões sem dizer como; a regra foi decidida em 28/10/2026 | `docs/requisitos/README.md`, RF23; [[../decisões/2026-10-28-ordenacao-rf23]], contexto e decisão | decisão |
| A2 | A faixa vem da semelhança, o cosseno entre os vetores; alta ≥ 0,80, média de 0,60 a < 0,80, baixa < 0,60 | [[../decisões/2026-10-28-ordenacao-rf23]], tabela de limites; [[../decisões/2026-11-03-precisao-do-fator-de-proximidade]] (escore de cosseno); `code/pricing/ranking.py`, `_band_rank` | decisão, código |
| A3 | Ordem: faixa, proximidade crescente quando há preço esperado, semelhança decrescente, identificador | [[../decisões/2026-10-28-ordenacao-rf23]], "Ordenação"; `ranking.py`, `rank_candidates` | decisão, código |
| A4 | A estimativa só reordena dentro da faixa e nunca promove candidato de faixa inferior | [[../decisões/2026-10-28-ordenacao-rf23]], opção A e justificativa | decisão |
| A5 | Sem preço esperado, a ordem é a da semelhança | [[../decisões/2026-10-28-ordenacao-rf23]], tabela de situações; `ranking.py` (chave faixa, semelhança, id). Que isso equivale à ordem por semelhança global decorre de as faixas serem cortes crescentes de semelhança | decisão, código, aritmética |
| A6 | A lista com estimativa é a lista sem ela, reordenada dentro das faixas, e o ganho atribuível ao preço fica limitado | [[../decisões/2026-10-28-ordenacao-rf23]], justificativa; `docs/pesquisas/ordenacao-por-duas-dimensoes.md`, seção 7 | decisão |
| A7 | Os limites 0,80 e 0,60 são provisórios, sem calibração, e serão fixados no ajuste antes de medir | [[../decisões/2026-10-28-ordenacao-rf23]]; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] ("no ajuste se fixam ... os dois limites de faixa"); `docs/tasks/backlog.md`, C15 | decisão |
| A8 | A faixa é partição fixa; a tolerância entre pares não é transitiva (0, δ, 2δ) | `docs/pesquisas/ordenacao-por-duas-dimensoes.md`, seção 5.1 ("Tolerância"), rotulada ali como inferência de projeto | aritmética, inferência |
| A9 | Com faixa larga a proximidade manda demais; com faixa estreita não conta | Mesma nota, seção 6.1, opção A, "Contras" | inferência |
| A10 | Num item de teste, os 20 primeiros tiveram semelhança entre 0,89 e 0,90, todos na faixa alta, e dois não comparáveis subiram para 8º e 9º com preço esperado | `TCC/sessões/2026-12-01.md` (caso do item de teste); `docs/tasks/backlog.md`, C15, evidência de 01/12 | medição |
| A11 | A grafia da unidade também contribuiu, e o vocabulário fechado da RN16 resolveu depois | Mesma sessão; [[../decisões/2026-12-05-vocabulario-de-unidades]] | medição, decisão |
| A12 | Escore único descartado: (i) o operador vê qual dimensão puxou, (ii) o escore compensatório tira o limite do ganho atribuível ao preço e a leitura do R2, (iii) exigiria um peso sem fonte nem medição | (i) texto da arquitetura e RF23; (ii) e (iii) [[../decisões/2026-10-28-ordenacao-rf23]], justificativa, e a nota de pesquisa, seções 5.1 e 7. O texto declara que são razões de projeto | inferência |
| A13 | A crítica geral ao escore composto e a condição formal para representar uma preferência por escore | Latifis et al. (2026), p. 26; Chomicki (2003), seção 3.2. **Sem entrada em `refs.bib`** | fonte, `\pendente` |
| A14 | Alternativas consideradas: coluna escolhida pelo operador, fronteira de Pareto em camadas, grade de faixas, veto por valor, e por que cada uma ficou de fora | [[../decisões/2026-10-28-ordenacao-rf23]], tabela de opções; nota de pesquisa, seção 6.1 | decisão |
| A15 | Nenhuma fonte consultada mede qual formato o operador entende melhor; a escolha é reversível; critérios de reabertura | [[../decisões/2026-10-28-ordenacao-rf23]], "Limite que precisa ser dito" e "Critério de revisão", itens 1 e 2; nota de pesquisa, seção 9 | decisão |
| A16 | d = \|ln(p/e)\|, com p e e positivos e na mesma unidade; fator exp(d) com sentido, como em "1,35× acima" | [[../decisões/2026-10-28-ordenacao-rf23]], "Proximidade de valor"; `ranking.py`, `compute_proximity` e `format_proximity` | decisão, código |
| A17 | A diferença absoluta depende da escala do preço | Nota de pesquisa, seção 5.2, linha da diferença absoluta | aritmética |
| A18 | A diferença relativa é assimétrica: o dobro conta 100%, a metade conta 50% | Nota de pesquisa, seção 5.2 (Tofallis; Morley). A conta se refaz: \|2e − e\|/e = 1 e \|e/2 − e\|/e = 0,5 | aritmética |
| A19 | O logaritmo da razão é simétrico (trocar p e e muda só o sinal) e adimensional | Mesma nota, seção 5.2. A simetria é aritmética | aritmética |
| A20 | A escala logarítmica é a mesma do ruído de R2 | Nota de pesquisa, seção 8, P1; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] (âncora = exp(média de ln dos preços + σ·Z)) | decisão |
| A21 | As propriedades estão demonstradas em previsão; a transferência para preço de compra é inferência, e nenhum dos trabalhos lidos de acurácia de previsão trata de preço de mercado; a hipótese de dispersão crescente com o nível do preço não foi verificada | [[../decisões/2026-10-28-ordenacao-rf23]] ("as fontes ... são de previsão, não de preço"); nota de pesquisa, seções 5.2 e 9. Nenhuma verificação posterior nos dados públicos está registrada | fonte, inferência, `\pendente` |
| A22 | Sem preço esperado: traço na coluna, ordem pela faixa e semelhança, nada imputado, nem a mediana | [[../decisões/2026-10-28-ordenacao-rf23]]; `ranking.py`, `format_proximity`. A razão (premiar consenso, número não informado, duplicar o recurso do preço discrepante) é inferência declarada na nota de pesquisa, seção 7 | decisão, código, inferência |
| A23 | Unidade diferente ou preço igual a zero ou negativo: proximidade indefinida, mensagem na tela, fim da faixa, nunca zero nem infinito. Preço ausente mostra traço, e não "preço inválido" | [[../decisões/2026-10-28-ordenacao-rf23]]; `ranking.py` (`has_no_prox`; `format_proximity` dá "—" para preço `None`, "preço inválido" para preço ≤ 0 e "unidade diferente" para unidade que não casa). A razão de não usar zero nem infinito é raciocínio do autor | decisão, código, inferência |
| A24 | A unidade não é convertida; a embalagem é unidade própria | `docs/projeto.md`, linha D11; [[../decisões/2026-12-05-vocabulario-de-unidades]], opção C descartada; RN16 | decisão |
| A25 | Fator e semelhança com duas casas e vírgula decimal; o percentual foi descartado porque sugere probabilidade | [[../decisões/2026-11-03-precisao-do-fator-de-proximidade]] e o adendo de 27/11 | decisão |
| A26 | A ordem usa a distância e a semelhança sem o arredondamento da tela | Mesma nota, justificativa 1; `ranking.py`, `rank_candidates` arredonda a distância na nona casa, contra ruído de ponto flutuante (`docs/pesquisas/precisao-do-fator-de-proximidade.md`). Por isso o texto não diz "valor exato" | decisão, código |
| A27 | Dois fatores iguais na tela podem estar em ordem aparentemente contrária; "1,07× acima" antes de "1,07× abaixo", com o menos parecido em cima | Mesma nota, contexto; `docs/pesquisas/precisao-do-fator-de-proximidade.md`, "A pergunta" (dados de demonstração, sintéticos) | medição, decisão |
| A28 | Três casas reduzem os empates aparentes sem eliminá-los | Mesma nota, tabela de opções (empates dez vezes mais raros) | decisão |
| A29 | Duas casas foram mantidas porque não alteram a ordem, nem R1 nem R2, e porque o ganho de três casas é pequeno (o efeito apareceu uma vez nos dados de demonstração e três casas só reduzem a frequência). Fora do `\pendente` só isso | Mesma nota, razões 1 e 2. A razão 3 (mais precisão dá mais peso ao fator de proximidade no julgamento de quem usa a tela) perdeu o apoio com a precisão julgada do C23 (05/12) e está no adendo de 22/12 da nota; a premissa vem de Pena-Marin et al. (2026), lida só no resumo, e vive inteira dentro do `\pendente`, escrita como hipótese do autor sem fonte lida. **Sem entrada em `refs.bib`** | decisão, hipótese, `\pendente` |
| A30 | A escolha é reaberta se a servidora, com o preço visível, questionar ou ler errado a ordem; a alternativa mudaria a chave de ordenação | Mesma nota, critério de revisão 1. O texto não nomeia a sessão; o adendo de 22/12 registra que a observação de uso da C5 passou à sessão do R3 (C33, 15/12), sem dizer se o preço esperado é digitado nela | decisão |
| A31 | A8: Tailscale Serve, só na rede privada, sem endereço público; o canal termina no computador do autor; senha em todas as telas e limite de tentativas continuam | [[../decisões/2026-12-21-serve-no-lugar-do-funnel]]; [[../decisões/2026-12-16-acesso-da-servidora-pela-tailscale]]; `docs/projeto.md`, linha A8; política de dados do teste de campo (`docs/projeto.md`) | decisão |

### Metodologia (`03-metodologia.tex`)

| # | Afirmação | Fonte | Tipo |
|---|---|---|---|
| M1 | Os limites 0,80 e 0,60 só valem para o protótipo, e usá-los numa medição seria escolher o limiar olhando o resultado | [[../decisões/2026-10-28-ordenacao-rf23]], "Limites de faixa provisórios" | decisão |
| M2 | R1 conta a ordem do escore do método, sem preço esperado; a ordem por faixa e por proximidade só se distingue da semelhança no R2 | [[../decisões/2026-10-28-ordenacao-rf23]] ("O R1 passa a declarar a chave"); nota de pesquisa, seção 8 (R1); [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] (o RF23 reordena os 20 primeiros com a âncora, no R2); [[../decisões/2026-12-05-r1-por-precisao-julgada]] (a medição roda só o R1) | decisão |
| M3 | O contraste com e sem estimativa mistura o efeito do sistema e o efeito do gabarito | Nota de pesquisa, seção 8, R2 (rotulado ali como inferência); [[../decisões/2026-10-28-ordenacao-rf23]], "Emendas ao protocolo" | inferência |
| M4 | O gabarito foi montado por quem descarta pelo valor antes de ler a descrição, e o candidato próximo do preço está super-representado | Observação de campo em `docs/requisitos/README.md`, nota sobre o RF23; a super-representação é inferência, "testável" segundo a decisão de 28/10 | observação, inferência |
| M5 | A âncora derivada do gabarito vira oráculo; o nível sem ruído é limite superior; o nível de referência deve vir de dado real | [[../decisões/2026-10-28-ordenacao-rf23]], P1 e P2; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] | decisão |
| M6 | O R2 só é medido depois do vocabulário RN16 e de os limites de faixa serem fixados no ajuste | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], decisão (o R2 na medição segue suspenso pela C15); [[../decisões/2026-12-05-vocabulario-de-unidades]] | decisão |
| M7 | O palpite de preço da sessão de janeiro confere o nível de referência | [[../decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos]]; `docs/tasks/backlog.md`, C33 | decisão |
| M8 | Na escala nacional, no ajuste, a linha de base só-preço não põe nenhum preço escolhido nos dez primeiros, em nenhum nível; cerca de 14,5 milhões de itens do espaço de busca de cada consulta (e não o índice de 16,4 milhões), com ponteiro para a subseção Espaço de busca | [[../decisões/2026-12-04-r2-na-escala-nacional]] (14,5 milhões); `TCC/validações/2026-12-05-rodada-de-ajuste-da-bateria.md` (nenhum relevante entre os dez primeiros em nenhum nível; nenhum item fácil) | medição |
| M9 | A 2ª condição passa sem separar nada, a 3ª repete o R1, e R2 aceito se reduz a R1 aceito | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], contexto; `docs/tasks/backlog.md`, C24 | decisão, medição |
| M10 | O critério foi mantido para não escolher o critério pelo resultado; a pergunta do R2 segue respondida | Mesma decisão, justificativa | decisão |
| M11 | G(σ) é o Recall@10 com a âncora no nível σ menos o Recall@10 sem âncora, relatado em todos os níveis, sem critério de aceitação | [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] ("Relata-se G(σ) ..."); [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]] | decisão |
| M12 | Hipótese não medida: o efeito pequeno vem de o preço só reordenar dentro da faixa, com limites provisórios | [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]], consequência; validação de 05/12, "Observações" | inferência |
| M13 | A seção de resultados relata o G(σ) em todos os níveis | A decisão de 05/12 mandava a declaração ao TCC II; [[../decisões/2026-12-16-texto-unico-do-tcc]] a traz para o texto único. No `master` não existe seção de resultados; o ramo `docs/capitulo-de-resultados` tem `04a-resultados-medidos.tex`. `\pendente`: ligar por referência cruzada quando os dois ramos entrarem; o G(σ) da medição depende da C15. **Os números do G(σ) ficam para o redator do capítulo de resultados** | decisão, `\pendente` |
| M14 | O julgamento do R1 é cego a preço em todos os pares | [[../decisões/2026-12-05-r1-por-precisao-julgada]], "Cegueira" | decisão |
| M15 | A literatura de ancoragem lida trata de estimativas numéricas; nenhuma fonte lida mede se o preço exibido enviesa um julgamento categórico | Nota de pesquisa, seções 5.3 e 9. **Sem entradas em `refs.bib`** | fonte, `\pendente` |
| M16 | P3: parte dos itens com o preço visível e parte oculto, sorteados por item; planejada, não executada | [[../decisões/2026-10-28-ordenacao-rf23]], P3; [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]]; `docs/tasks/backlog.md`, C39 (em `master`, e9b8b10). Dentro de `\pendente` | decisão aberta |
| M17 | O palpite é dado sem candidatos à vista, com a origem em quatro classes, e "sem ideia" conta como dado faltante | Roteiro do C6, parte D (`TCC/requisitos/`, não versionado); [[../decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos]], item 3 | decisão |
| M18 | Pedir o palpite dentro dos itens cronometrados, antes dos candidatos, acrescentaria um passo ao tempo e mudaria a definição de início e fim | [[../decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos]], tabela de opções | decisão |

### Tabela de resultados esperados (`05-resultados-esperados.tex`)

| # | Afirmação | Fonte | Tipo |
|---|---|---|---|
| T1 | A linha do R2 diz como se verifica: revocação sem âncora, com âncora nos cinco níveis e na linha de base só-preço, G(σ) em todos os níveis, aceito pelas condições da subseção de avaliação, e na escala nacional o R2 se reduz ao R1 | [[../decisões/2026-11-24-limiares-de-aceitacao-r1-r2]] (grade, linha de base, G(σ)); [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]. Reescrita fora do território original do C16, a pedido do coordenador | decisão |

### Siglas (`06-cronograma.tex`)

A primeira menção de "TCC I" e "TCC II" no corpo era a da metodologia, que a
emenda de P2 removeu junto com a frase superada. A tabela do cronograma passou a
trazer o nome por extenso. Fora do território do C16, mas exigido pela regra de
siglas; está no recibo.

## Pendências marcadas no texto

1. Citar Latifis et al. (2026) e Chomicki (2003), na crítica ao escore único.
2. Citar Tofallis (2015) e Morley et al. (2018), nas propriedades da razão
   logarítmica.
3. Pena-Marin et al. (2026), no argumento das duas casas: premissa escrita como
   hipótese do autor sem fonte lida, inteira dentro do marcador; ler por inteiro e
   citar, ou tirar a frase.
4. Citar Schley e Weingarten (2026), Kazak et al. (2026) e Azzopardi (2021), na
   ancoragem.
5. P3, destino aberto na C39.
6. Ligar por referência cruzada à subseção do R2 em `04a-resultados-medidos`,
   quando os dois ramos entrarem; o G(σ) da medição depende da C15.

As quatro primeiras exigem, antes de a citação entrar: texto completo lido, PDF
em `TCC/papers/`, metadados conferidos na fonte primária e entrada em
`refs.bib`. A nota de pesquisa registra o estado de cada fonte, entre eles que
Chomicki foi lido na versão preprint e Schley no manuscrito em revisão, com
números que podem diferir do publicado.

## Pontos abertos para fora do C16

- A linha do R2 da Tabela de resultados esperados foi reescrita na revisão de
  22/12 (T1). O resto de `05-resultados-esperados.tex` não foi tocado.
- Os números do G(σ) do ajuste (0,0036; 0,0038; 0,0037; 0,0015; −0,0015) e o
  ganho de 0,0895 sobre o só-preço em σ = 0,25 estão na validação de 05/12, e
  entram no capítulo de resultados.

## Backlinks

- [[../decisões/2026-10-28-ordenacao-rf23]]
- [[../decisões/2026-11-03-precisao-do-fator-de-proximidade]]
- [[../decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]
- [[../decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos]]
