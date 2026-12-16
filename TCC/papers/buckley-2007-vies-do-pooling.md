---
tipo: paper
autores: ["Chris Buckley", "Darrin Dimmick", "Ian Soboroff", "Ellen Voorhees"]
ano: 2007
titulo: "Bias and the limits of pooling for large collections"
venue: "Information Retrieval, v. 10, n. 6, p. 491-508"
tags: [fundamentacao, avaliacao, recuperacao-de-informacao, pooling, vies-do-pool, reusabilidade]
citacao_abnt: "BUCKLEY, Chris; DIMMICK, Darrin; SOBOROFF, Ian; VOORHEES, Ellen. Bias and the limits of pooling for large collections. Information Retrieval, [S. l.], v. 10, n. 6, p. 491-508, dez. 2007. DOI: 10.1007/s10791-007-9032-x."
arquivo_local: "TCC/papers/buckley-2007-vies-do-pooling.pdf"
verificado: true
---

# Bias and the limits of pooling for large collections

> **`verificado: true`.** Conferido em 05/12/2026 contra a página da Springer
> nesse DOI e contra o PDF da editora (18 páginas, lido inteiro): quatro autores
> na ordem, título, periódico, volume, número, páginas, mês e DOI. As datas de
> recebimento (12/10/2006), aceite (31/07/2007) e publicação online (21/08/2007)
> estão impressas no PDF. Hoje a Springer lista o periódico como *Discover
> Computing*; em 2007 era *Information Retrieval*, nome usado na citação. O PDF
> foi lido no navegador e salvo em `TCC/papers/` em 16/12/2026.

## Síntese

Os autores examinam o que acontece com o *pooling* quando a coleção cresce e o
*pool* continua do mesmo tamanho. A ideia do método é achar relevantes suficientes para que tratar os
documentos não julgados como irrelevantes dê um conjunto de julgamentos
suficientemente completo e sem viés. Os autores mostram que, em *pools* pequenos
demais para a coleção, o conjunto julgado favorece documentos relevantes que
contêm as palavras do título da consulta, e que a coleção AQUAINT, do TREC 2005,
apresenta esse viés.

Serve a este TCC em dois pontos: define o *pooling* com precisão e declara, com
clareza, **para quem o viés vale e para quem não vale**.

## Contribuições

- Definição do *pooling* e do que se exige dele: diversidade de sistemas,
  profundidade do *pool* e o pressuposto de que o amostrado é uma amostra sem viés
  (p. 491-493).
- Uma estatística da ocorrência de palavras do título nos relevantes
  (*titlestat*) como medida do viés, e a demonstração de que o viés depende do
  tamanho da coleção e não do número de relevantes por consulta (p. 491).
- Retomada do teste de retirar os documentos exclusivos de um sistema (LOU, de
  Zobel, 1998) como diagnóstico (p. 494, 502).
- Sugestões de mudança no *pooling* tradicional (seção 6, a partir da p. 504).

## Método

Compara duas coleções do TREC, a Disks 4&5 e a AQUAINT, com *pools* de
profundidade fixa (55 na AQUAINT, p. 500). Mede, para cada posição do ranque, a
probabilidade de achar um relevante e a ocorrência de palavras do título. Roda o
teste LOU e analisa uma execução (a *sab05ror1*), que usou os julgamentos da
Disks 4&5 para consultar a AQUAINT, como caso em que a injustiça pode ser bem
maior (p. 496, 506).

## Resultados-chave

- O viés pró-título existe na AQUAINT e depende só do tamanho da coleção (p. 491).
- No LOU, o TREC 2004 mostra diferença média de 9,6% entre as notas com e sem os
  únicos, com máximo de 45,5%; no TREC 2005, a média é de 3,9%, com máximo de 17,7%
  (p. 502).
- **A comparação entre sistemas que estão no *pool* não é afetada**; a que
  envolve sistemas de fora pode ser, sem limite superior conhecido (p. 506).
- O efeito é conservador: o desempenho de uma execução afetada só diminui, porque
  relevantes não julgados contam como não relevantes (p. 506).
- Uma comparação entre duas variantes do mesmo sistema, ou entre dois sistemas
  fora do *pool*, pode ser afetada, sem limite superior conhecido (p. 506).

## Limitações

Da leitura: o estudo é feito em coleções grandes do TREC. A fonte não trata de
*pool* formado por dois sistemas. O viés que ela mede é lexical (palavras do
título), o que a torna pertinente a quem compara um sistema por palavra com um
semântico. Ele depende do tamanho da coleção em relação ao *pool* (p. 491), e este
trabalho não o mediu para o seu índice.

## Relevância para este TCC

**Pendência 2 do método**, como fonte do viés do *pool* contra sistemas que não
contribuíram para ele. O trecho decisivo é o da p. 506: a comparação entre
sistemas que estão no *pool* não é afetada. No desenho do TCC, o contraste
confirmatório é entre o finalista e o BM25, e **os dois contribuem** para o
conjunto julgado; os demais modelos da bateria não contribuem. O viés descrito
aqui, portanto, não atinge o contraste confirmatório, mas atinge qualquer
comparação dos outros modelos pelo conjunto julgado. Isso pode ir para a seção de
ameaças à validade, com esta fonte e a de Thakur et al. (2021).

A p. 506 cita como exceção "duas variantes do mesmo sistema". O BM25 do TCC é
ajustado no subconjunto de ajuste e medido no de medição, e entra como um único
sistema, então a ressalva não se aplica ao desenho atual (inferência minha).

O trabalho também descreve a origem do método (*pooling* de Spärck Jones e van
Rijsbergen, 1975), mas só por referência, e essa fonte original não foi lida.

## Citáveis

> "Modern retrieval test collections are built through a process called pooling in which only a sample of the entire document set is judged for each topic." (Buckley et al., 2007, p. 491)

> "In pooling, a set of documents to be judged for a topic (the "pool") is constructed by taking the union of the top k documents retrieved for the topic by a variety of different retrieval methods. Each document in the pool for a topic is judged for relevance, and documents not in the pool are assumed to be irrelevant to that topic." (Buckley et al., 2007, p. 492)

> "A test collection is reusable if it fairly evaluates retrieval runs that did not contribute to the pools used to construct the collection." (Buckley et al., 2007, p. 493)

> "Additionally, if a very effective system does not contribute to the pool, it may find many relevant documents that were not pooled and thus its effectiveness will be underestimated as well." (Buckley et al., 2007, p. 494)

> "Comparisons between two variants of the same system, or between two systems not included in the pool, might also be affected by the unfairness, again with no known upper bound to the unfairness. Comparisons between systems represented in the biased pools should be unaffected." (Buckley et al., 2007, p. 506)

> "In general, the comparison problems on these unfair collections are conservative problems, in the sense that the score of a run affected by the bias in judgments will only be negatively affected (unjudged relevant documents will be counted as non-relevant)." (Buckley et al., 2007, p. 506)

## Backlinks

- [[zobel-1998-confiabilidade-do-pooling]]
- [[thakur-2021-beir]]
- [[rassin-2024-anotacao-parcial-recuperacao]]
- [[../decisões/2026-12-05-r1-por-precisao-julgada]]
