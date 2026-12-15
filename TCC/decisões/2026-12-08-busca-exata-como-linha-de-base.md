---
tipo: decisão
data: 2026-12-08
status: aceita pelo autor; vai à orientação em 22/12, porque acrescenta uma medida ao texto
tags: [decisão-relevante, avaliação, c31, busca-exata, linha-de-base, viés-do-gabarito]
---

# A busca por palavra entra como linha de base descritiva, medida pelo esforço até o preço escolhido

## Contexto

O banco de preços que a servidora usa busca por palavra. O autor quer comparar o BM25 e os modelos com uma simulação dessa busca, para enriquecer o texto, e não para escolher o modelo. O finalista já saiu do ajuste de 05/12. A comparação mede três coisas por item:

- quantos resultados a busca devolve;
- se os preços que a servidora escolheu estão no conjunto;
- quantos resultados ela teria de ler até chegar a eles.

A pesquisa está em `docs/pesquisas/busca-exata-como-linha-de-base.md`. Ela traz quatro pontos:

- **Saída sem ordem.** Uma busca booleana devolve um conjunto sem ordem, uma ordem fraca.
- **Esforço.** A medida clássica de esforço para esse caso é o comprimento esperado de busca de Cooper.
- **Desempate.** Desempatar pela ordem de entrada pode inflar a métrica. Recomenda-se o valor esperado sob ordem aleatória, com o melhor e o pior caso.
- **Viés do gabarito.** O gabarito saiu de buscas por palavra no próprio banco. Isso favorece a busca exata na cobertura, e a direção do viés é conhecida.

## Opções consideradas

| Ponto | Escolhida | Alternativas |
|---|---|---|
| Consulta | Nome do item, todas as palavras, palavra contida, sem acento e sem caixa; a consulta do C22 como o outro extremo | Só o nome; família de consultas com variantes relaxadas |
| Até onde ler | Posição esperada do primeiro e do último preço escolhido no conjunto | Só o primeiro |
| Unidade lida | Descrição distinta, a mesma do BM25 e dos modelos (C20) | Linha de preço, como o banco mostra |
| Itens sem preço escolhido no conjunto | Fração relatada à parte | Penalizar contando o conjunto inteiro |
| Ordem dentro do conjunto | Aleatória em valor esperado, com melhor e pior caso | Ordem arbitrária, por identificador ou data |

## Decisão

**Escolhida:** a busca por palavra entra como linha de base **descritiva**, sem teste de aceitação.

**Consultas.** São duas por item:

- **Principal:** o nome do item, exigindo todas as palavras. A palavra casa contida na descrição, sem acento e sem caixa.
- **Outro extremo:** o texto de consulta do C22, nome e especificação, também com todas as palavras.

**Métricas da busca exata.** O conjunto devolvido tem N descrições, e r delas estão no gabarito, de R preços escolhidos no total. Por item, relata-se:

- o tamanho N do conjunto, como distribuição;
- a cobertura r/R, e a fração de itens com r = 0, mostrada à parte;
- nos itens com r ≥ 1:
  - a posição esperada do primeiro preço escolhido, (N+1)/(r+1);
  - a posição esperada do último, r(N+1)/(r+1);
  - o melhor e o pior caso de cada uma;
- o Recall\@10 esperado.

**Métricas do BM25 e dos modelos.** Relatam-se a posição do primeiro e do último preço escolhido na lista inteira, e o recall no corte igual ao tamanho do conjunto da busca exata do mesmo item. Esse é o esforço igualado.

**Unidade.** ~~A unidade é a descrição distinta. O banco mostra uma linha por compra, então o esforço real da busca exata é maior. Esse limite é declarado.~~ Mudada em 14/12 para a linha de preço; ver a emenda abaixo.

**Viés.** A direção do viés do gabarito é dita junto de cada número. A cobertura da busca exata é um teto otimista.

**Partição.** Até a chave do julgamento ser aberta, a comparação roda só na partição de ajuste.

## Justificativa

- **Consulta curta.** A servidora pesquisa com termos curtos e reclama de excesso de resultados (sessões de 06/09 e 06/12). A consulta longa, com todas as palavras, tenderia a esvaziar o conjunto. As duas juntas dão a faixa.
- **Palavra contida.** O exemplo de "funerário", que trouxe serviços funerários, sugere esse comportamento. Casar a palavra contida, sem acento e sem caixa, é a leitura mais permissiva, e por isso a mais favorável à busca exata.
- **Primeiro e último preço.** O primeiro responde à pergunta do autor. O último mede o esforço de juntar os preços de uma cotação.
- **Descrição distinta.** Mantém a comparação na mesma unidade dos outros métodos.
- **Itens sem acerto à parte.** Fundir os itens sem preço escolhido na média esconderia a falha principal da busca por palavra: o preço comparável que a palavra não acha.

## Consequência

- Um ticket de código, com teste antes. A busca exata é calculada sobre as descrições da bateria. O ticket inclui uma função nova para a posição esperada do s-ésimo relevante dentro de um grupo empatado, porque as funções atuais calculam recall, sucesso e MRR, mas não a posição esperada.
- O resultado entra no TCC II como comparação descritiva, junto do R1, e não muda o critério do R1.
- Depois da abertura da chave, a cobertura pode ser recalculada contra os preços julgados comparáveis no *pool*. É a versão que passa pela correção do viés do gabarito.

## Emenda de 14/12/2026: a unidade é a linha de preço

A escolha da descrição distinta partia de uma premissa errada: a de que o BM25 e
os modelos contam posição por descrição distinta. Conferido no código do arnês
nacional em 14/12, antes de escrever o código desta comparação: o C20 calcula um
vetor por descrição distinta, mas a posição é contada por item público, isto é,
por linha de preço. As descrições iguais formam um grupo empatado, e o tamanho
do grupo é o número de linhas. O gabarito também é um conjunto de linhas. É a
mesma unidade do R1, cuja precisão conta posições, e não descrições.

Contar a busca simulada em descrições a poria noutra unidade que a dos métodos
com que ela é comparada, e o "esforço igualado" compararia um conjunto em
descrições com um corte em linhas.

**Decidido pelo autor em 14/12, pela ferramenta de perguntas:** a busca simulada
conta o tamanho do conjunto e as posições em linhas de preço. É a unidade do
BM25, dos modelos e do R1, e é também o que o banco mostra, uma linha por
compra. O limite "o esforço real no banco é maior" deixa de existir. A contagem
em descrições distintas sai ao lado, só como número descritivo.

A recomendação mudaria se o banco juntasse descrições iguais numa linha só. Isso
entra nas perguntas à servidora sobre o comportamento da busca.

## Critério de revisão

- **Ordem do banco.** Se a servidora ou o manual disserem que o banco ordena o resultado por um critério conhecido, mede-se a posição naquela ordem, e não a esperada.
- **Comportamento da busca.** Se o banco exigir a palavra inteira, ou usar radical ou sinônimos, a consulta da simulação muda.

## Backlinks

- [[2026-12-04-texto-da-consulta]]
- [[2026-12-03-execucao-da-bateria]]
- [[2026-12-05-r1-por-precisao-julgada]]
