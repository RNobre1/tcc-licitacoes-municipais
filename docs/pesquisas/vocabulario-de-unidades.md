---
tipo: pesquisa
titulo: "Vocabulário de unidades de fornecimento: o que o PNCP e o catálogo do Compras.gov.br oferecem, e o que a norma pede (D11)"
status: proposta para decisão do autor — nada aqui está decidido
criado: 2026-12-04
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md (D11, C24)
  - docs/requisitos/README.md (RN13, RN16)
  - TCC/decisões/2026-11-24-espaco-de-busca-e-preco-do-candidato.md
  - docs/pesquisas/api-pncp-viabilidade-pesquisa-de-precos.md
  - docs/pesquisas/in-65-2021-metodos-do-valor-estimado.md
tags: [pesquisa, unidade, rn13, rn16, d11, pncp, catmat, rf23]
---

# Vocabulário de unidades de fornecimento

> **Como ler.** O que está provado na fonte vem com o número da fonte entre colchetes, \[n], definido no §5. O que é medição minha leva **\[Med.]** e o que é inferência minha leva **\[Inf.]**. A decisão é do autor, e a D11 mexe no que o R1 e o R2 medem (decisão relevante, critério 1 do protocolo do projeto). As recomendações abaixo são propostas.

## Resumo

| Pergunta | Resposta curta |
| --- | --- |
| O PNCP define vocabulário de unidade? | Não. A unidade do item é texto livre de até 30 caracteres, obrigatório, sem tabela de domínio \[1, 2, 3]. O próprio manual exemplifica com "UNIDADE", "UN", "Unidade", "Kilograma" e "Caixa 100 unidades" \[1]. |
| O catálogo do Compras.gov.br tem? | Sim, por padrão descritivo de material (PDM). Cada PDM admite uma lista curta de unidades de fornecimento, e a embalagem vem em três campos: a unidade de fornecimento (CAIXA), a capacidade (100) e a unidade de medida (UN) \[4, 5]. Há API pública e arquivo paginado. |
| A norma trata de compatibilidade de unidade ou de conversão de embalagem? | Não encontrei. A Lei 14.133, a IN 65 e a IN 58 não usam "embalagem" nem "conversão" e não definem comparabilidade de unidade \[8, 9, 10]. Exigem preço compatível com o mercado, atento a quantidade e a condições comerciais. |
| Há prática documentada? | Sim, mas sem força de norma. Um guia do MPF (2015) manda usar a mesma unidade e justificar a diferença \[13]. O Caderno de Logística pede análise crítica e reconhece erro de unidade na base federal \[11]. Nenhum acórdão do TCU sobre unidade foi achado. |

**Recomendação (proposta):** a opção A, com as chaves canônicas tiradas do catálogo (A sobre B). Embalagem segue como unidade própria e a conversão (C) fica fora desta rodada. Detalhe no §10.

## 1. Contexto

A comparação de unidade no protótipo ignora só maiúsculas e espaços, e a RN16, que pede vocabulário fechado, nunca foi implementada. A base pública tem 29.403 grafias distintas. No ensaio do R2 na partição de ajuste, 94% dos 20 primeiros candidatos do finalista têm preço, mas só 3,7% têm a mesma unidade do item e só 3,5% ficam com proximidade de valor definida. É por isso que o G(σ) deu 0,0054 em todos os σ (C24). Uma canonização só de plural, abreviatura e acento levaria a cerca de 57%, em estimativa exploratória. O R1 não é afetado (D11 no backlog).

A orientação sugeriu em 01/12 guardar, para cada unidade, todas as grafias com que ela aparece. A pergunta que faltava era se existe um vocabulário oficial que sirva de chave para essas grafias, ou se o projeto teria de inventar uma lista. Decidir errado custa caro de duas formas. Um vocabulário inventado vira mais uma lista a manter, sem ninguém que a ateste. E uma conversão de embalagem mal feita muda quais candidatos têm proximidade, e portanto a ordem que o R1 e o R2 medem, sem que o erro apareça.

## 2. Pergunta central

Para itens de compra cuja unidade chega como texto livre, existe vocabulário oficial de unidade (no PNCP ou no catálogo do Compras.gov.br)? A norma ou a prática documentada trata de compatibilidade de unidade e de conversão de embalagem? E o que isso sustenta para o escopo do vocabulário fechado da RN16?

## 3. Subperguntas

| # | Subpergunta | Escopo da busca |
| --- | --- | --- |
| 3.1 | O PNCP define vocabulário ou tabela de domínio para a unidade do item? É obrigatório? | Manual de Integração, OpenAPI de integração e de consulta, página de tabelas de domínio do portal |
| 3.2 | O catálogo CATMAT/CATSER tem unidades padronizadas? Como representa embalagem com conteúdo? Há API ou arquivo público? | API de dados abertos do Compras.gov.br, manual da API, tutoriais da ferramenta de pesquisa de preços |
| 3.3 | Alguma norma trata de compatibilidade de unidade ou de conversão de embalagem na pesquisa de preços? | Lei 14.133/2021, IN SEGES 65/2021, IN SEGES 58/2022 |
| 3.4 | Há prática documentada (TCU, CGU, manual federal ou estadual) sobre comparar preços em unidades ou embalagens diferentes? | Caderno de Logística, Licitações e Contratos do TCU, guias de órgãos |

## 4. Metodologia aplicada

- **Nível**: L2. Fonte primária obrigatória, sem literatura acadêmica, então o Consensus não se aplica. A busca na web serviu só para localizar documentos; nada citado vem de resumo de buscador.
- **Como li**: PDF e HTML baixados e convertidos em texto. O manual do PNCP e a página de tabelas de domínio foram abertos pela sessão de navegador, porque o servidor do manual não respondeu a `curl`. As APIs foram consultadas direto. A coluna "Lido" do §5 diz, fonte por fonte, o que foi lido de ponta a ponta e o que foi pesquisado por termo.
- **Medição própria** (duas, descritas no §6.2 e §6.5): o vocabulário de unidades do catálogo, baixado inteiro em 04/12/2026, e uma amostra pequena de itens do PNCP. Os scripts não estão versionados; os parâmetros estão na nota e o cálculo se refaz em minutos.
- **Dados de licitação**: nenhum documento real foi lido nem citado. A amostra do PNCP foi reduzida a contagens e a grafias de unidade, sem identificar compra, órgão ou fornecedor, e os dados brutos ficaram fora do repositório.
- **Revisão adversarial**: não executada por revisor independente. A autocrítica está no §12.

## 5. Fontes consultadas

Todas primárias (norma, documentação oficial, API oficial), salvo \[13], que é guia de um órgão. Acesso em 04/12/2026, salvo onde indicado.

| # | Referência | Lido |
| --- | --- | --- |
| 1 | PNCP. *Manual de Integração do PNCP*, v. 2.6 (31/08/2026). <https://pncp.gov.br/manual/pt-br/latest/> (versão em página única, `.../singlehtml/`) | Texto inteiro extraído (cerca de 536 mil caracteres) e pesquisado por termo ("unidade", "embalagem", "domínio"). Lidos: §2 (histórico), §7 (introdução e índice das 58 subseções), §11.1.5 e as tabelas de campos que trazem unidade nas seções 9 a 13. Não li as demais subseções do §7 |
| 2 | PNCP. OpenAPI da API de integração (`API PNCP` 1.0). <https://pncp.gov.br/api/pncp/v3/api-docs>. OpenAPI da API de consulta. <https://pncp.gov.br/pncp-consulta/v3/api-docs> | Todas as propriedades com "unidade" no nome ou no corpo listadas e conferidas esquema a esquema |
| 3 | PNCP. Portal, página *Tabelas de Domínio*. <https://pncp.gov.br/app/entidades-dominio> | Lida a lista de entidades. As tabelas apareceram sem dados na minha sessão e não digo nada sobre o conteúdo delas |
| 4 | Compras.gov.br. API de dados abertos, OpenAPI. <https://dadosabertos.compras.gov.br/v3/api-docs>. Endpoints `modulo-material/6_consultarMaterialUnidadeFornecimento` e `modulo-servico/7_consultarUndMedidaServico` | Esquemas lidos. Listas baixadas inteiras (77 páginas de materiais, 7 de serviços) e agregadas |
| 5 | Compras.gov.br. *Manual do Usuário – API do Compras.gov.br*, 135 p. (arquivo `api-comprasv2`, de fev/2026). <https://www.gov.br/compras/pt-br/acesso-a-informacao/manuais/manual-dados-abertos/manual-api-compras.pdf> | §4.6 (unidade de fornecimento) e §5.7 (unidade de medida) lidos; o resto pesquisado por termo |
| 6 | Compras.gov.br. *Pesquisa de preços: unidades de fornecimento* (27 slides, 30/08/2023). <https://www.gov.br/compras/pt-br/acesso-a-informacao/cursos-e-capacitacoes/materiais-de-apoio/pesquisa-de-precos-unidades-fornecimento-30-08.pdf> | Texto dos 27 slides; imagens só dos slides 6 e 12. Os slides declaram usar base de teste com dados fictícios |
| 7 | Compras.gov.br. *Tutorial do usuário: Pesquisa de Preços Lite*, v. 1.0 (jun/2026), 15 p. <https://www.gov.br/compras/pt-br/acesso-a-informacao/manuais/manual-fase-interna/manual-pesquisa-de-precos/tutorial-pesquisa-de-precos-lite.pdf> | Texto inteiro; imagens não vistas. O arquivo avisa que parte do conteúdo foi removida por causa do período eleitoral |
| 8 | Brasil. Lei nº 14.133/2021. <https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14133.htm> | Art. 23 inteiro; arts. 39 e 82 nos incisos citados; texto todo pesquisado por "unidade de medida", "embalagem", "conversão" e "comparabilidade" |
| 9 | Brasil. Instrução Normativa SEGES/ME nº 65/2021. <https://www.gov.br/compras/pt-br/acesso-a-informacao/legislacao/instrucoes-normativas/instrucao-normativa-seges-me-no-65-de-7-de-julho-de-2021> | Inteira (11 mil caracteres). É a cópia do portal, que traz a ressalva de que não substitui o *Diário Oficial*. A página do DOU não abriu na minha sessão |
| 10 | Brasil. Instrução Normativa SEGES nº 58/2022. <https://www.gov.br/compras/pt-br/acesso-a-informacao/legislacao/instrucoes-normativas/instrucao-normativa-seges-no-58-de-8-de-agosto-de-2022> | Pesquisada por termo no texto todo; lidos o preâmbulo e o art. 9º. Mesma ressalva de cópia do portal |
| 11 | Brasil. MGI/SEGES. *Caderno de Logística – Pesquisa de Preços*, v. 1.0, 03/2024. <https://www.gov.br/compras/pt-br/agente-publico/cadernos-de-logistica/midia/caderno-de-pesquisa-de-precos-2023_final.pdf> | Inteiro (38 páginas numeradas, em texto); as três figuras não foram vistas |
| 12 | TCU. *Licitações e Contratos: Orientações e Jurisprudência*, §4.3.9.1 "Pesquisa de preços" (atualizado em 29/08/2025). <https://licitacoesecontratos.tcu.gov.br/4-3-9-1-fontes-para-obtencao-de-precos-2/> | Pesquisada por termo; lido o trecho sobre especificações diferentes |
| 13 | MPF, Comissão Permanente de Licitação (PR/RJ). *Guia prático de pesquisa de mercado em contratações públicas*, jun/2015, 23 p. <https://www.mpf.mp.br/o-mpf/unidades/pr-rj/transparencia/modelos-de-editais/manuais/manual-de-pesquisa-de-mercado> | Pesquisado por termo; lidos o início (p. 1–3) e as p. 7–8 (requisitos do documento de preço). **Anterior à Lei 14.133** |

**Tentadas e não lidas.** Manual de pesquisa de preços do STJ (revisão 2021): o link devolveu uma página de erro. Documentos do Painel de Preços (`paineldeprecos.planejamento.gov.br`): HTTP 403. Nada deles sustenta qualquer afirmação.

## 6. Síntese

### 6.1 O PNCP não tem vocabulário de unidade \[1, 2, 3]

- **O campo.** O item da contratação traz `unidadeMedida`, tipo "Texto (30)", obrigatório ("Sim"), descrito só como "Unidade de medida do item da contratação" \[1, §11.1.5]. No OpenAPI de integração, `IncluirCompraItemDTO.unidadeMedida` é `string` com `maxLength: 30` e consta de `required`; não há `enum` \[2]. O item do plano de contratações usa `unidadeFornecimento`, "Texto (255)", e o manual (§9.1.4) marca "Não" em obrigatório, enquanto o OpenAPI lista o campo em `required` \[1, 2]. As duas fontes divergem; não investiguei qual vale.
- **Inconsistência de tamanho.** Na inclusão o limite é 30 caracteres; no OpenAPI de alteração (`AlterarCompraItemDTO`) é 255 \[2]. Nada obriga a unidade retificada a caber nos 30 da inclusão.
- **Domínios existem para outros campos, não para este.** O OpenAPI usa `enum` para `materialOuServico` (M ou S), `tipoBeneficioId` (1 a 5) e `situacaoCompraItemId`. O §7 do manual abre com a regra: "as plataformas devem seguir as tabelas de domínio definidas nesta página" \[1, §7]. A página de domínios do portal lista 13 tabelas (instrumento convocatório, modalidade, amparo legal, normativo base, modo de disputa, critério de julgamento, catálogo, categoria de item, instrumento de cobrança, fonte orçamentária, tipo de contrato, tipo de documento, porte da empresa) e 4 regras de conformidade \[3]. **Nenhuma é de unidade**, e a busca por "unidade de medida", "unidade de fornecimento" e "embalagem" no manual todo só encontra os campos dos itens, nunca uma tabela \[1].
- **O manual exemplifica sem padrão.** Os exemplos de carga usam `"unidadeFornecimento": "Caixa 100 unidades"` e `"UNIDADE"` (plano), `"UN"` (IRP), `"Unidade"` e `"Kilograma"` (contratação) \[1, §9, §10, §11.1]. Nenhum exemplo declara que a grafia siga uma lista.
- **Ligação opcional com o catálogo.** O item aceita `catalogoId` e `catalogoCodigoItem` (texto, 20), fora de `required` no OpenAPI \[1, 2]. O endpoint `GET /v1/catalogos` devolve duas entradas: 1, "Catálogo do Compras.gov.br" (o CATMAT para materiais e o CATSER para serviços, segundo o tutorial \[7]), e 2, "Outros" \[Med.].

A nota de 2026 sobre a API (`api-pncp-viabilidade-pesquisa-de-precos.md`) observou que os campos de catálogo "vieram nulos nos itens inspecionados". Minha amostra do §6.5 diz outra coisa.

### 6.2 O catálogo tem vocabulário oficial, por PDM \[4, 5]

- **Estrutura.** Para material, o catálogo associa a cada PDM uma lista de unidades de fornecimento. Cada registro traz `siglaUnidadeFornecimento`, `nomeUnidadeFornecimento`, `descricaoUnidadeFornecimento`, `siglaUnidadeMedida`, `capacidadeUnidadeFornecimento` e dois campos de status \[5, §4.6]. O exemplo CAIXA de 100 unidades é, então, a tripla (CX, 100, UN), e não uma sigla única.
- **O caso do exemplo do manual.** O item de catálogo 468205 ("Apontador lápis") é o do exemplo do manual do PNCP com "Caixa 100 unidades". Seu PDM admite quatro unidades: UNIDADE, e CAIXA com capacidade 12, 24 ou 100 e unidade de medida UN \[Med.].
- **Tamanho do vocabulário** (consulta de 04/12/2026, última atualização de registro em 03/12/2026) \[Med.]:

| Medida | Material | Serviço |
| --- | --- | --- |
| Registros | 38.166 (19.538 PDMs) | 3.463 (3.110 serviços) |
| Unidades distintas (siglas) | 141 (137 ativas), em 135 nomes | 53 |
| Média de unidades por PDM ou serviço | 1,95 (máximo 334) | 1,11 |
| Unidade mais frequente | UNIDADE, em 14.933 registros | UNIDADE, em 2.846 (82%) |

- **Embalagem e medida são campos separados.** Dos 135 nomes de unidade de fornecimento, 46 aparecem com capacidade preenchida (frasco, caixa, embalagem, pacote, rolo, bisnaga, ampola, lata...) e 107 sem (unidade, grama, quilograma, mililitro, litro...); 18 nomes aparecem nos dois grupos (caixa, embalagem, frasco, rolo, resma, par e outros). A unidade de medida (58 siglas, entre elas UN, ML, G, KG, M, L, FL) é um campo próprio, e vem preenchida nas embalagens. Só CAIXA tem 336 combinações distintas de capacidade e unidade de medida (as mais frequentes: 100 UN, 50 UN, 12 UN, 10 UN). Ao todo há 3.040 combinações (unidade de fornecimento, unidade de medida, capacidade).
- **O vocabulário oficial tem sinônimos.** Seis nomes têm duas siglas cada: PAR (P e PAR), TONELADA (T e TON), MILICURIE (MCI e MCU), MICROLITRO (MCL e MICROL), SERINGA (SER e SER-O) e TABLETE (TAB e TABLE). Mesmo a lista oficial precisa de uma tabela de equivalência.
- **Acesso.** API pública sem autenticação, paginada (até 500 por página), com filtro por PDM. Os dados abertos foram baixados em 77 requisições para material.
- **Como a ferramenta federal usa isso.** No seletor da ferramenta de pesquisa de preços, as unidades aparecem como rótulos de três partes ("Lata 1 Quilograma", "Copo 330 Grama (0 ocorrências)", "Embalagem 1 Quilograma (0 ocorrências)", "Quilograma (3 ocorrências)"), e o usuário marca quais incluir na cotação \[6, slide 12]. O número entre parênteses é a quantidade de compras com aquela unidade. As telas são de uma base de teste com dados fictícios \[6, slide 3]. O tutorial de 2026 repete o exemplo "Caixa 50 Unidade" \[7, passo 11]. **Nenhuma das duas fontes descreve conversão entre unidades**; o que as telas mostram é filtro e escolha manual. Não verifiquei se a ferramenta converte em algum ponto que as fontes não mostram.

### 6.3 A norma não trata de unidade \[8, 9, 10]

- **Lei 14.133/2021.** O art. 23 manda que o valor estimado seja "compatível com os valores praticados pelo mercado, considerados os preços constantes de bancos de dados públicos e as quantidades a serem contratadas, observadas a potencial economia de escala e as peculiaridades do local de execução do objeto" \[8, art. 23]. A palavra "embalagem" não aparece na lei. "Unidade de medida" aparece uma vez, no contrato de eficiência (art. 39, §1º, I, b), e o plural, no art. 82, II, sobre a quantidade mínima a cotar \[8]. O art. 82, III, b, que trata do edital de registro de preços, admite "preços diferentes [...] em razão da forma e do local de acondicionamento" \[8, art. 82]. É o único ponto em que a lei reconhece que a forma de acondicionar altera o preço.
- **Competência do município.** O art. 23, §3º, deixa município, estado e DF definir o valor "por meio da utilização de outros sistemas de custos adotados pelo respectivo ente federativo", desde que não haja recursos da União \[8]. A IN 65 só obriga o município quando ele executa recursos de transferência voluntária da União (art. 1º, §2º) \[9]. Se Prainha tem regulamento próprio de pesquisa de preços, **não o procurei**.
- **IN SEGES 65/2021.** Lida inteira. Não contém "unidade", "embalagem", "conversão" nem "comparabilidade" \[9]. O que ela diz sobre condições da pesquisa está no art. 4º: devem ser observadas, "sempre que possível, [...] as condições comerciais praticadas, incluindo prazos e locais de entrega, [...] quantidade contratada, formas e prazos de pagamento, fretes, garantias exigidas e marcas e modelos". Pede análise crítica dos preços coletados (art. 6º, §4º) e permite descartar valores "inconsistentes" (art. 2º, I; art. 6º, caput e §3º). Na contratação direta, a justificativa de preço usa "objetos idênticos" (art. 7º, §1º) ou, excepcionalmente, "semelhantes de mesma natureza", com especificações que demonstrem similaridade (art. 7º, §2º) \[9]. A proposta de fornecedor deve trazer "valor unitário e total" (art. 5º, §2º, II, a), sem dizer unitário de quê \[9].
- **IN SEGES 58/2022.** O art. 9º, V e VI, exige no estudo técnico "estimativa das quantidades" e "estimativa do valor da contratação, acompanhada dos preços unitários referenciais", com memória de cálculo \[10]. Não define unidade nem vocabulário.

Sobre a palavra "inconsistentes": nenhuma das normas diz se preço em unidade diferente da demandada é inconsistente. O Caderno cita, de uma portaria do Ministério da Justiça, uma definição que chega perto: "preço inconsistente: preço incoerente em relação à quantidade e qualidade do item pesquisado" \[11, p. 27]. É portaria de um órgão, não regra geral.

### 6.4 Prática documentada \[11, 12, 13]

- **Caderno de Logística (federal).** Diz que "o uso de itens com especificações diferentes ou em condições diferentes pode ocasionar distorções nos resultados e direcionar erroneamente a avaliação do preço estimado" \[11, p. 14]. Reconhece que a base da ferramenta federal "não está livre de preenchimentos equivocados pelo usuário como, por exemplo, erros de digitação na especificação do item, na indicação da unidade de fornecimento, no preço e na quantidade", e por isso pede "análise crítica dos dados obtidos" \[11, p. 18–19]. A ferramenta tem a função "Compor", pela qual o usuário liga e desliga cada preço do cálculo \[11, p. 18], e "busca de preços [...] em intervalos de quantidade" \[11, p. 17]. O checklist do anexo pergunta se os preços foram "retirados de contratos que possuem objetos semelhantes" \[11, p. 36]. O texto **não trata de conversão de embalagem**.
- **TCU.** A página do manual do tribunal reproduz o trecho do Caderno sobre especificações diferentes e não acrescenta nada sobre unidade \[12]. Os acórdãos que o Caderno cita (868/2013, 2147/2014, 2943/2013, 594/2020, 1875/2021, todos do Plenário) tratam de cesta de preços, valores que não refletem o mercado e competência de quem verifica a pesquisa \[11, p. 8, 16, 20, 26]; nenhum é sobre unidade. **Não consultei a base de jurisprudência do tribunal**, então a ausência vale só para o que li.
- **Guia do MPF (2015).** É o único texto que dá regra explícita. Entre as características do documento de preço, o item 4 diz: "a unidade do item pesquisado deve ser igual à unidade desejada pela Administração, sendo obrigatória a justificativa da utilização de itens de unidades distintas, além da comprovação de sua admissibilidade (quilo x rolo; unidade x metro). Também é possível a utilização de pesquisas com unidades distintas, desde que suas unidades sejam compatíveis (unidade x dúzia) e que o preço obtido não fique comprometido" \[13, p. 7–8]. O item 3 pede quantidade "similar àquela desejada" para evitar distorção por economia de escala \[13, p. 7]. É guia de uma comissão de licitação, anterior à Lei 14.133, e vale como prática, não como norma.
- **CGU, manuais estaduais e municipais:** nada localizado (ver §9).

### 6.5 Amostra do PNCP: onde a unidade vem do catálogo \[Med.]

Medição minha em 04/12/2026, para saber quanto do texto livre é, de fato, livre. **Amostra**: as 45 primeiras compras de pregão eletrônico e as 45 primeiras de dispensa publicadas em 01/12/2026, da consulta pública de contratações, e os itens delas (453 itens: 297 de pregão e 156 de dispensa). Para os itens com código de catálogo, busquei no catálogo as unidades admitidas para o item (PDM, para material; serviço, para serviço) e comparei com a grafia escrita.

| Fato | Resultado |
| --- | --- |
| Itens com `catalogoCodigoItem` | 288 de 453 (63,6%); todos no catálogo 1 (Compras.gov.br) |
| Por modalidade | pregão eletrônico 89,2%; dispensa 14,7% |
| Itens com código para os quais obtive a lista do catálogo | 284 (nos outros 4 a lista não veio: limite de requisições ou código sem unidades) |
| Grafia coincide com unidade admitida para o item | **284 de 284.** Em 255 (89,8%) a grafia é igual ao nome ou à sigla; em 29 (10,2%) ela começa pelo nome e acrescenta o conteúdo ("caixa 100 un") |
| Sem contar "unidade" (a mais comum e admitida em quase todas as listas) | 70 itens, **70 coincidem** (41 iguais, 29 com conteúdo acrescentado) |
| Grafias distintas, só com código | 30; "unidade" em 75,7% dos itens |
| Grafias distintas, sem código (165 itens) | 23; "UN" em 34,5%, "UNIDADE" em 21,8%, depois SV, SERVIÇO, LOTE, "UNIDADE(UN)", ROLO |
| Grafias com dígito (capacidade escrita na própria grafia) | 18 de 453 itens (4,0%) |

**\[Inf.]** Onde há código de catálogo, a plataforma que publica parece preencher a unidade a partir da lista do catálogo, e não a partir de digitação livre. A unidade livre mora no resto: 36% dos itens da amostra, e 85% das dispensas. O "UN" contra "UNIDADE" do backlog parece ter essa causa: item sem código escreve "UN", item com código vem como "UNIDADE". É inferência a partir de 453 itens, e o §12 diz o que ela não prova.

## 7. Afirmações-chave e triangulação

| # | Afirmação | Fontes | Status | Grau |
| --- | --- | --- | --- | --- |
| 1 | O PNCP não tem tabela de domínio de unidade; o campo é texto livre obrigatório de 30 caracteres | \[1], \[2], \[3] | triangulado (três fontes oficiais concordam; o manual e o OpenAPI divergem em outros detalhes) | A |
| 2 | O catálogo representa embalagem em três campos (unidade de fornecimento, capacidade, unidade de medida) e tem API pública | \[4], \[5], consulta direta | triangulado | A |
| 3 | O vocabulário oficial de unidade de fornecimento tem 141 siglas em 135 nomes (material) e 53 unidades (serviço), com seis nomes de duas siglas | \[4] | fonte única (a própria API, em 04/12/2026); o número muda com o catálogo | B |
| 4 | Lei, IN 65 e IN 58 não tratam de unidade nem de conversão | \[8], \[9], \[10] | ausência: IN 65 lida inteira, Lei e IN 58 por termo; cópia do portal, não do DOU | B |
| 5 | A forma de acondicionar altera o preço (art. 82, III, b) | \[8] | fonte única, e vale para edital de registro de preços; aplicar à pesquisa de preços é **\[Inf.]** | C |
| 6 | Pedem-se preços comparáveis e análise crítica; erro de unidade ocorre na base federal | \[11], \[12] (reproduz \[11]) | duas fontes, mas uma copia a outra | B |
| 7 | Unidade igual, ou compatível e justificada | \[13] | fonte única, 2015, anterior à lei vigente | C |
| 8 | A ferramenta federal filtra por unidade e deixa o usuário escolher; não mostra conversão | \[6], \[7] | telas de teste de 2023 e tutorial de 2026; comportamento atual não verificado | C |
| 9 | Onde há código de catálogo, a unidade vem do catálogo | amostra (§6.5) | medição exploratória, um dia, 453 itens | C |

Triangulados: 2 de 9 (0,22). As afirmações 5, 7, 8 e 9 sustentam a recomendação só como indício.

## 8. Alternativas consideradas

As três opções abaixo são propostas para a D11. Nenhuma está decidida.

| Opção | O que é | Prós | Contras | Custo |
| --- | --- | --- | --- | --- |
| **A** | Canonizar só as grafias de uma mesma unidade, num manifesto, com a embalagem como unidade própria; caixa só casa com caixa | É a sugestão da orientação de 01/12 e o ponto de partida do backlog. Não lê descrição. Combina com a prática federal e a do MPF (mesma unidade, ou diferença justificada) \[11, 13]. A norma é silente, então não contraria nada | Não recupera a proximidade entre "caixa 100 un" e "unidade". O teto é o que a estimativa exploratória de 57% sugere | O manifesto e um teste de cobertura. A cauda de 29 mil grafias precisa de uma regra de varredura, não de uma lista |
| **B** | Adotar o vocabulário oficial como o vocabulário fechado | Existe, é público e separa embalagem de medida, como a RN16 pede \[4, 5]. Onde há código de catálogo, a unidade já vem dele (§6.5). Dá chaves que o projeto não precisa inventar | O PNCP não tem vocabulário; o catálogo só cobre item com código (64% da amostra, 15% nas dispensas). Tem sinônimos (seis nomes com duas siglas). Não resolve o texto livre sozinho | Um script que gera a lista a partir da API, com teste de frescor. Baixo |
| **C** | Converter o conteúdo da embalagem (caixa de 100 vira 100 unidades) | Recupera pares que A deixa sem proximidade. O catálogo tem a capacidade estruturada | A norma não pede nem descreve. O guia do MPF exige justificar e provar a admissibilidade caso a caso \[13]. O preço de embalagem não é neutro \[8, art. 82]. No PNCP a capacidade está escrita na grafia em 4% dos itens da amostra; no resto só se acha lendo a descrição. Erro silencioso muda a ordem do R1 e do R2 | Alto: extração da descrição, validação com a servidora e novo teste de cobertura |

## 9. Limitações conhecidas

- **Amostra do PNCP.** Um dia (01/12/2026), 90 compras, a primeira página da consulta por modalidade, duas das três modalidades do espaço de busca (sem pregão presencial). A ordem da página e a concentração por comprador não foram controladas. Os percentuais indicam direção e não estimam a base de 14,5 milhões de itens.
- **"284 de 284" mede pertinência, não acerto.** Uma grafia que casa com a lista do PDM pode ainda ser a unidade errada para aquele item. O teste mostra só que o texto saiu da lista. Mesmo sem contar "unidade", os 70 itens restantes casam, o que torna improvável o acaso, mas não prova o mecanismo.
- **Não procurados**: decreto ou regulamento municipal de Prainha sobre pesquisa de preços; a base de jurisprudência do TCU; materiais da CGU e de tribunais de contas estaduais; manuais estaduais. A ausência de resultado nesses pontos é de busca, não de prova.
- **IN 65 e IN 58 lidas na cópia do portal**, não no *Diário Oficial*, e não verifiquei alterações posteriores. A nota de 03/11 leu o art. 6º da IN 65 no DOU; para esta pergunta, só a cópia.
- **Compras.gov.br**: li a estrutura e baixei as listas, mas não vi como as plataformas de licitação preenchem a unidade; a ligação com o catálogo é inferida da amostra.
- **STJ e Painel de Preços**: fontes tentadas e não lidas.
- **Manual do PNCP**: não li as 58 subseções do §7, só o índice e a introdução. A busca por "unidade" cobre o texto todo.
- **Vocabulário do catálogo é de hoje.** Os números de 04/12/2026 mudam com as atualizações. Uma versão fixada para o TCC precisa de data e de resumo criptográfico do arquivo baixado.

## 10. Decisão sugerida (não vinculante)

**Recomendação: A, com as chaves canônicas vindas do catálogo (B).** Em quatro passos, cada um decidível à parte:

1. **Chaves.** O manifesto único declara as unidades canônicas e, para cada uma, as grafias com que ela aparece, com o motivo de cada entrada. As chaves são as unidades de fornecimento do catálogo (141 siglas de material, 53 unidades de serviço), geradas por script a partir da API, com teste de frescor que compara o arquivo do projeto com o catálogo. As grafias que o catálogo não conhece ("UN", "UND", "SV", "unidade(un)", "cx", "pc") entram à mão. É a sugestão da orientação, com as chaves emprestadas de quem já as ateste.
2. **Embalagem.** Segue como unidade própria: caixa só casa com caixa, frasco com frasco. Quando a grafia traz o conteúdo ("caixa 100 un"), o conteúdo vira atributo e não entra na comparação.
3. **Dois lados, duas regras.** No lado do item demandado, a RN16 se cumpre na origem: a secretaria escolhe a unidade numa lista, e a lista é a do catálogo. No lado dos candidatos, a canonização acontece na ingestão, e o que não casar com nada vai para uma classe "não reconhecida", contada e reportada. A guarda de varredura é regra e não lista: toda grafia distinta da base cai numa chave ou na classe "não reconhecida", e a massa dessa classe é relatada antes de medir o R2.
4. **Conversão (C) fica fora desta rodada.** Pares de medida pura, sem embalagem (g e kg, ml e l), são decisão separada: têm fator exato e o guia do MPF os trata como compatíveis (unidade x dúzia) \[13]. Falta medir quantos pares assim existem na base antes de decidir. A conversão do conteúdo de embalagem só volta à mesa se, depois de A, a proximidade continuar indefinida por causa de embalagem.

**Por quê.** (i) O PNCP não oferece vocabulário, então a opção B pura não existe para o texto livre. (ii) O catálogo oferece e separa embalagem de medida, o que dá à RN16 uma definição que o projeto não precisa inventar. (iii) A norma é silente e a prática documentada manda comparar a mesma unidade, ou justificar a diferença, o que A respeita sem ler descrição. (iv) C custa mais, tem o risco de erro mais difícil de ver e só tem apoio em guia de 2015.

**O que faria a recomendação mudar.**

- Se a medição na base nacional mostrar que o código de catálogo é raro entre os itens que importam (a amostra dá 15% nas dispensas, que são 26% dos preços escolhidos pela servidora), as chaves do catálogo ajudam menos e o peso passa para o manifesto de grafias. A recomendação segue A, mas o custo sobe.
- Se, depois de A, a proximidade ficar indefinida sobretudo por embalagem, a C deixa de ser descartável, com amostra validada pela servidora antes.
- Se o PNCP passar a publicar tabela de domínio de unidade (a v. 2.6 do manual não tem), ela vira a fonte das chaves, no lugar do catálogo.
- Se a orientação preferir converter o conteúdo da embalagem, a decisão é dela e do autor, e a nota de decisão registra o custo de C.

**Pontos que precisam do autor** (decisão relevante, pelo protocolo do projeto):

| Decisão | Opções | Aguarda |
| --- | --- | --- |
| Escopo do vocabulário da RN16 | A com chaves do catálogo (proposta) / A com chaves próprias / B pura | Nada |
| Redação da RN16 | O catálogo distingue *unidade de fornecimento* (caixa, frasco, unidade, grama) de *unidade de medida* (UN, G, ML), e a embalagem é unidade de fornecimento. A RN16 diz "unidade de medida". Dizer qual das duas | Nada. O termo entra antes em `code/GLOSSARY.md` |
| Limiar de massa "não reconhecida" aceitável antes do R2 | a definir | A cobertura medida sobre as 29.403 grafias |
| Pares de medida pura (g e kg, ml e l) | converter / não converter | A contagem de pares na base |

## 11. Seguimentos

- [ ] Reproduzir a medição do §6.5 na base nacional, com uma consulta: parcela de itens com `catalogoCodigoItem`, por modalidade, e grafias distintas de unidade com e sem código.
- [ ] Medir a cobertura de A: quantas das 29.403 grafias caem em uma chave do catálogo depois de normalizar caixa, espaço, acento e pontuação, e que massa de itens elas respondem.
- [ ] Contar, na base, os pares de unidade entre o item demandado e o candidato que têm fator exato (g e kg, ml e l, dúzia e unidade).
- [ ] Baixar o catálogo e fixar versão e resumo criptográfico antes de usá-lo como chave.
- [ ] Procurar no portal de jurisprudência do TCU e na CGU se há decisão sobre unidade de medida em pesquisa de preços.
- [ ] Conferir o texto da IN 65 e da IN 58 no *Diário Oficial* e verificar alterações posteriores.
- [ ] Perguntar à servidora como ela trata, hoje, o par caixa e unidade na hora de escolher o preço (sessão de requisitos), antes de decidir C.
- [x] Se o autor decidir: nota em `TCC/decisões/`; atualizar a D11 e a C24 no backlog; ajustar a RN16 e o glossário. Feito em 05/12; o glossário já tinha o termo.

## 12. Registro de autocrítica

Não houve revisão adversarial independente. Fraquezas que eu mesmo vejo:

| # | Classe | Fraqueza | Ação |
| --- | --- | --- | --- |
| 1 | Deve corrigir | A afirmação "onde há código, a unidade vem do catálogo" apoia-se numa amostra de um dia e 453 itens, e a parcela de itens com código (64%) contradiz a observação anterior de que os campos vinham nulos | Rotulada como medição exploratória (grau C); reproduzir na base nacional antes de usar o número no texto do TCC |
| 2 | Deve corrigir | A regra de casamento aceita "nome do catálogo seguido de mais texto" como correspondência (29 itens). Isso pode esconder uma unidade errada com o prefixo certo | O resultado é dado em separado (255 iguais, 29 com texto a mais); a conferência fina é com a servidora |
| 3 | Sugestão | A recomendação combina A e B, que a comparação do §8 trata como opções separadas | Dito no §10; as duas puras também estão no §8 |
| 4 | Sugestão | Li a IN 65 e a IN 58 na cópia do portal, e o Caderno não é norma | A conclusão "a norma é silente" vale para o texto lido |
| 5 | Sugestão | O guia do MPF é de 2015 e de um órgão fora do município; pesa como prática, e não como regra | Grau C no §7; não sustenta nenhuma decisão sozinho |

## 13. Referências

As referências numeradas estão no §5, com o que foi lido de cada uma. Nenhuma entrada de `refs.bib` foi criada: a nota não propõe citação para o texto do TCC. Se o autor quiser citar o manual do PNCP, o Caderno ou a Lei, o metadado se confere no momento, na fonte.

## Registro de versão

| Data | Versão | Mudança | Autor |
| --- | --- | --- | --- |
| 2026-12-04 | 0.1 | Primeira versão, para decisão do autor | Rafael Nobre de Souza |
| 2026-12-05 | 0.2 | Decidida pelo autor: A com as chaves do catálogo, a embalagem como unidade própria e a RN16 como unidade de fornecimento. Ver `TCC/decisões/2026-12-05-vocabulario-de-unidades.md` | Rafael Nobre de Souza |
