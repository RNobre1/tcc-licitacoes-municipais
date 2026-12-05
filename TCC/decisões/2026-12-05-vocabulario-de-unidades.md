---
tipo: decisão
data: 2026-12-05
status: aceita
tags: [decisão-relevante, unidade, rn16, d11, c24, rf23, r2, fonte-única]
---

# Unidade de fornecimento por vocabulário fechado, com as chaves do catálogo federal

## Contexto

O RF23 só calcula a proximidade de preço quando a unidade do candidato é igual
à do item. A comparação de hoje ignora só maiúsculas e espaços, e a RN16, que
pede vocabulário fechado, nunca foi implementada. Na base pública há 29.403
grafias distintas de unidade. No ensaio do R2 de 04/12, na partição de ajuste,
só 3,5% dos 20 primeiros candidatos do finalista ficaram com proximidade
definida, e o G(σ) saiu igual em todos os níveis de ruído (C24). Uma canonização
ingênua, de plural, abreviatura e acento, levaria a cerca de 57%, numa
estimativa exploratória. O R1 não depende da unidade.

A pesquisa de 04/12, em fonte primária, está em
`docs/pesquisas/vocabulario-de-unidades.md`. Os achados que pesam aqui:

- no PNCP, a unidade é texto livre, sem tabela de domínio;
- o catálogo de materiais e serviços do Compras.gov.br tem vocabulário oficial
  de unidade de fornecimento, consultável por API, e trata a embalagem como
  unidade própria, com o conteúdo à parte;
- a Lei 14.133/2021, a IN 65/2021 e a IN 58/2022 não tratam de unidade;
- a prática documentada manda comparar preço na mesma unidade, ou justificar a
  diferença.

A escolha muda quais candidatos têm proximidade, e com isso a ordem que o R2
mede, e muda a redação de uma regra de negócio. Foi ao autor, que decidiu em
05/12.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Manifesto de grafias por unidade, com a embalagem como unidade própria | É o que a orientação sugeriu em 01/12. Não lê descrição e respeita a prática de comparar a mesma unidade | Não dá proximidade ao par "caixa com 100" e "unidade" |
| B. Vocabulário do catálogo, puro | Existe, é público e separa embalagem de medida | Não cobre o texto livre do PNCP sozinho, e tem sinônimos |
| C. Converter o conteúdo da embalagem | Recupera pares que A deixa sem proximidade | A norma não descreve, o guia de prática exige justificar caso a caso, e depende de ler a descrição. Erro silencioso muda a ordem do R1 e do R2 |

## Decisão

**Escolhida: A, com as chaves canônicas vindas do catálogo (B).**

- **Manifesto único.** Um módulo declara as unidades canônicas e, para cada
  uma, as grafias com que ela aparece, com o motivo de cada entrada. As chaves
  são as unidades de fornecimento do catálogo, geradas por script a partir da
  API, com versão e resumo criptográfico fixados e um teste de frescor que
  compara o arquivo do projeto com o gerado. As grafias que o catálogo não
  conhece entram à mão, no mesmo manifesto.
- **Embalagem é unidade própria.** Caixa só casa com caixa, frasco com frasco.
  Quando a grafia traz o conteúdo, como "caixa com 100", o conteúdo vira
  atributo e não entra na comparação.
- **Não reconhecida.** Grafia que não cai em nenhuma chave vai para uma classe
  própria. A guarda de varredura é regra, e não lista: toda grafia distinta da
  base cai numa chave ou nessa classe, e a massa da classe é contada e relatada
  antes de medir o R2.
- **Pares de medida pura**, como grama e quilo ou mililitro e litro, ficam
  abertos até a contagem de quantos pares assim aparecem na base. A conversão do
  conteúdo da embalagem (C) fica fora desta rodada.

**A RN16 é reescrita.** O catálogo distingue unidade de fornecimento (caixa,
frasco, unidade, quilo) de unidade de medida. A RN16 falava em unidade de
medida e dizia que embalagem não é unidade de medida. Passa a ser:

> A unidade de fornecimento provém de vocabulário fechado. A embalagem é
> unidade de fornecimento própria: caixa só se compara com caixa, e o conteúdo
> da embalagem é atributo do item.

O termo "unidade de fornecimento" já está no glossário do código.

## Justificativa

- O PNCP não oferece vocabulário, então B pura não resolve o texto livre.
- O catálogo oferece, e separa embalagem de medida. As chaves vêm de quem já as
  mantém, e o projeto não precisa inventá-las.
- A norma é silente, e a prática manda comparar a mesma unidade ou justificar a
  diferença. A cumpre isso sem ler a descrição.
- C custa mais, tem o erro mais difícil de ver e só tem apoio num guia de
  prática de 2015.

## Consequência

- A D11 fecha com esta nota. A C24 segue suspensa: o R2 só é medido depois do
  manifesto, com a cobertura relatada.
- **Ticket de código:** o manifesto, o script que baixa o catálogo, o teste de
  frescor, a guarda de varredura e a comparação canônica na triagem e na
  avaliação. Gravar a chave canônica na ingestão exige migração do banco, e fica
  para depois, com o ok do autor. Termo novo entra antes no `code/GLOSSARY.md`.
- A RN16 muda em `docs/requisitos/README.md` e na tabela de regras do texto do
  TCC I.
- As perguntas sobre unidade do roteiro de 06/12 conferem com a servidora o que
  esta nota supõe: que "CX" e "caixa" são a mesma unidade, e como ela trata
  dúzia e unidade.

## Resultado da implementação (05/12)

O código entrou no `master` em 05/12, depois de revisão independente. A revisão
achou falsa igualdade nos dados. "ser" lia seringa, mas descrevia serviço em 48%
dos itens com essa grafia. "lt" lia lata, mas era litro em cerca de três quartos
deles. "pte" misturava pote e pacote. Essas grafias e "tb" passaram a ser
declaradas uma vez, com o motivo de cada uma, e caem sempre na classe não
reconhecida. Na dúvida, a regra prefere perder cobertura a juntar unidades
diferentes.

| Medida, na base de 16,4 milhões de itens | Valor |
|---|---|
| Grafias distintas reconhecidas | 14.811 de 29.403 (50,37%) |
| Massa de itens reconhecida | 96,85% |
| Massa não reconhecida | 3,15% |
| Proximidade definida nos 20 primeiros do ensaio de ajuste | de 3,5% para 61,3% |
| Pares de medida pura nesses 20 primeiros | 2 de 1.840, ambos dúzia e unidade |

A massa não reconhecida é pequena o bastante para o R2 ser lido, então o
primeiro critério de revisão não se aplica. Os pares de medida pura quase não
aparecem. A recomendação foi fechar sem conversão de medida, e o autor decidiu
assim em 05/12: entre unidades diferentes, a proximidade de valor segue
indefinida, inclusive entre dúzia e unidade.

## Critério de revisão

- Se a massa "não reconhecida" for grande demais para o R2 ser lido, a decisão
  volta, com o número na mão.
- Se, depois de A, a proximidade ficar indefinida sobretudo por embalagem, a C
  volta à mesa, com uma amostra validada pela servidora antes.
- Se o PNCP publicar tabela de domínio de unidade, ela substitui o catálogo
  como fonte das chaves.

## Backlinks

- [[2026-10-28-ordenacao-rf23]]
- [[2026-11-24-espaco-de-busca-e-preco-do-candidato]]
- [[2026-12-04-r2-na-escala-nacional]]
- [[2026-12-05-r1-por-precisao-julgada]]
