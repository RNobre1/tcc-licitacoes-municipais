---
tipo: paper
autores: ["Justin Zobel"]
ano: 1998
titulo: "How Reliable are the Results of Large-Scale Information Retrieval Experiments?"
venue: "Proceedings of the 21st Annual International ACM SIGIR Conference on Research and Development in Information Retrieval (SIGIR '98), p. 307-314"
tags: [fundamentacao, avaliacao, recuperacao-de-informacao, pooling, vies-do-pool]
citacao_abnt: "ZOBEL, Justin. How reliable are the results of large-scale information retrieval experiments? In: ANNUAL INTERNATIONAL ACM SIGIR CONFERENCE ON RESEARCH AND DEVELOPMENT IN INFORMATION RETRIEVAL, 21., 1998, Melbourne. Proceedings [...]. New York: ACM, 1998. p. 307-314. DOI: 10.1145/290941.291014."
arquivo_local: "TCC/papers/zobel-1998-confiabilidade-do-pooling.pdf"
verificado: true
---

# How Reliable are the Results of Large-Scale Information Retrieval Experiments?

> **`verificado: true`.** Conferido em 05/12/2026 contra o PDF da ACM (8 páginas,
> lido inteiro) e a página da ACM nesse DOI: autor, título, evento (SIGIR '98,
> Melbourne), páginas 307-314 e direitos de 1998 impressos no PDF. O título dos
> anais, a editora, o mês (agosto) e o DOI vêm do registro da ACM, não do PDF.
> O PDF foi lido no navegador e salvo em `TCC/papers/` em 16/12/2026. As
> páginas citadas são as da publicação.

## Síntese

Um pesquisador da RMIT examina duas etapas da medição nos experimentos do TREC:
a coleta dos documentos que vão ser julgados (o *pooling*) e o uso dos
julgamentos para calcular a eficácia. A pergunta é se os resultados são
confiáveis e justos, em especial para sistemas novos que não contribuíram para o
*pool*. A resposta é que a ordem relativa dos sistemas é confiável quando o *pool*
é suficientemente fundo, mas que a revocação é superestimada, porque muitos
relevantes não foram achados.

É a fonte **descritiva do método**: diz o que é o *pool*, como é montado e
com que suposição os não julgados entram na conta.

## Contribuições

- Descrição do método de *pooling* do TREC, com profundidade do *pool* e
  profundidade de medição como conceitos separados (p. 308-309).
- Teste de retirar do *pool* o que só um sistema trouxe, repetido para cada
  sistema, que mede quanto contribuir para o *pool* melhora a nota dele (p. 311).
  O nome *leave out uniques* (LOU) vem de Buckley et al. (2007), que o retomam.
- Estimativa de que só 50% a 70% dos relevantes foram achados nas coleções do TREC
  estudadas (p. 307).
- Proposta de aprofundar o *pool* só nas consultas mais promissoras (p. 313).

## Método

Usa os dados do TREC 3, 4 e 5 (32, 33 e 61 execuções). Em cada consulta, as 100
primeiras posições de cada execução formam o *pool*. O autor refaz as avaliações
com *pools* de profundidade menor, com profundidade de medição maior e sem os
documentos que só um sistema trouxe, e compara os resultados com os oficiais.

## Resultados-chave

- Sobre um *pool* de profundidade 100 e medição a 100, no TREC 5, retirar os
  documentos exclusivos de um sistema reduz a sua nota em média 0,5% (máximo de
  3,5%, desprezados os piores sistemas). Nas dez consultas com mais respostas, a
  média sobe para 7% (p. 311).
- **Com profundidade 10, o efeito cresce**: 2,3% no TREC 5 e 14% no TREC 3 (p. 311).
  O autor conclui que o uso de uma profundidade adequada é essencial (p. 311).
- A conclusão geral é que o limite de 100 parece adequado, tanto para sistemas que
  contribuíram quanto para sistemas novos (p. 313).
- Ressalva do autor: ao avaliar um método novo com esses julgamentos, é preciso
  considerar quantos documentos não julgados ele traz, porque o desempenho dele
  provavelmente está sendo subestimado (p. 311).

## Limitações

Da leitura: as conclusões valem para *pools* de profundidade 100 formados por
dezenas de execuções, em coleções do TREC dos anos 1990. A fonte não mostra o que
acontece com dois sistemas e profundidade 10, e ela própria registra que o viés é
maior em *pools* rasos (p. 311). O texto de 1998 também usa a revocação, que o
TCC não usa como medida de decisão (ver a nota de decisão sobre R1).

## Relevância para este TCC

**Pendência 2 do método** (julgamento sobre a união dos primeiros resultados dos
sistemas comparados). Esta é a fonte da descrição do método: o *pool* é a união
das primeiras posições de sistemas diferentes, sem duplicatas, e o que não está
nele é presumido não relevante (p. 308). A frase do texto, "o conjunto julgado é,
para cada item, a união das descrições distintas que o finalista e o BM25 põem
entre os dez primeiros", é essa definição com profundidade 10 e dois sistemas.

Uma diferença de escala que o texto deveria declarar: o TREC junta dezenas de
execuções a profundidade 100; aqui são dois sistemas a profundidade 10, e o
próprio Zobel mostra que *pools* rasos são mais arriscados (p. 311).

**Inferência minha, não da fonte.** Como o P@10 é calculado só sobre as dez
primeiras posições de cada sistema, e todas elas entram no *pool*, nenhum dos dois
sistemas tem documento não julgado nessas posições. O problema dos não julgados
tratados como não relevantes recai sobre medidas que olham além do décimo posto,
como a revocação, e sobre sistemas que não contribuíram. Isso coincide com a
decisão de medir o R1 pela precisão julgada.

## Citáveis

> "For each query, the top 100 identifiers from each run are pooled, that is, merged to eliminate duplicates and to remove any association between document and retrieval method. The number of identifiers taken from each run is the pool depth. The documents in each pool are then manually assessed for relevance; unjudged documents are assumed to be not relevant." (Zobel, 1998, p. 308)

> "Pooling is used because it is perceived to be fair: each system contributes the same number of documents for assessment. With enough systems and a sufficiently deep pool, there is some likelihood that most of the relevant documents will be found." (Zobel, 1998, p. 309)

> "To investigate this aspect of pooling, we selected a run, formed a pool using all runs, then removed from the pool those documents contributed only by the selected run. By comparing performance on the original pool and the modified pool we can measure the degree to which contributing to the pool improves perceived effectiveness." (Zobel, 1998, p. 311)

> "Not surprisingly, these problems are more serious with a small pool; using a depth of 10 there is a 2.3% overall improvement for TREC 5 and 14% overall for TREC 3. These results show that use of adequate pool depth is essential." (Zobel, 1998, p. 311)

> "[...] an existing set of judgements may seriously underestimate the performance of a method that is good at finding "difficult" relevant documents, as well as underestimate the performance of systems that did not contribute to the pool." (Zobel, 1998, p. 311)

> "[...] our empirical investigation has shown that results based on the relevance judgements formed from a limited depth pool are reliable-if the pool is sufficiently deep-both for systems that contributed to the pool and for "new" systems." (Zobel, 1998, p. 313)

## Backlinks

- [[buckley-2007-vies-do-pooling]]
- [[thakur-2021-beir]]
- [[rassin-2024-anotacao-parcial-recuperacao]]
- [[../decisões/2026-12-05-r1-por-precisao-julgada]]
