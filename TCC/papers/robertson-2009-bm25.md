---
tipo: paper
autores: ["Stephen Robertson", "Hugo Zaragoza"]
ano: 2009
titulo: "The Probabilistic Relevance Framework: BM25 and Beyond"
venue: "Foundations and Trends in Information Retrieval, v. 3, n. 4, p. 333-389"
tags: [fundamentacao, recuperacao-de-informacao, bm25, linha-de-base, busca-por-palavra]
citacao_abnt: "ROBERTSON, Stephen; ZARAGOZA, Hugo. The probabilistic relevance framework: BM25 and beyond. Foundations and Trends in Information Retrieval, [S. l.], v. 3, n. 4, p. 333-389, 2009. DOI: 10.1561/1500000019."
arquivo_local: "TCC/papers/robertson-2009-bm25.pdf"
verificado: true
---

# The Probabilistic Relevance Framework: BM25 and Beyond

> **`verificado: true`.** Conferido em 05/12/2026 contra o PDF (59 páginas, lido
> inteiro): dois autores na ordem, título, periódico, volume 3, número 4,
> páginas 333-389, ano e DOI, impressos na primeira página. O PDF não informa
> mês, editora nem cidade; a entrada do `refs.bib` não os traz. As páginas
> citadas abaixo são as numeradas pela revista (333-389).

## Síntese

Texto de revisão escrito por dois dos autores da família de modelos que deu
origem ao BM25. Parte do princípio de ranqueamento por probabilidade de
relevância, passa pelo peso de Robertson e Spärck Jones (RSJ) e chega à função
de pontuação BM25 e à variante BM25F, que trata documentos com vários campos. É a
fonte que **define** o BM25 e os dois parâmetros que o texto do TCC ajusta: o
$k_1$, que regula a saturação da frequência do termo, e o $b$, que regula a
normalização pelo tamanho do documento.

## Contribuições

- Dedução do BM25 em etapas: o peso RSJ, a ideia de que a frequência do termo
  reflete uma propriedade latente do documento ("elitismo"), o limite assintótico
  dessa contribuição (saturação) e a normalização suave pelo tamanho.
- A fórmula clássica do BM25 (equação 3.15, p. 360) e a lista das variações que
  circulam em outras fontes (p. 361).
- Seção própria sobre como otimizar parâmetros (cap. 5), com busca gulosa,
  grade de valores permitidos e otimização por gradiente.

## Método

Não há experimento novo. É uma exposição teórica, com referência a experimentos
anteriores dos próprios autores e de outros grupos para as faixas de valores dos
parâmetros.

A pontuação de um documento é a soma, sobre os termos da consulta, de

`w = tf' / (k1 + tf') × w_RSJ`, com `tf' = tf / B` e
`B = (1 - b) + b × dl / avdl`, `0 ≤ b ≤ 1`

(equações 3.12 a 3.15), onde `tf` é a frequência do termo no documento, `dl` o
tamanho do documento e `avdl` o tamanho médio na coleção. Com `b = 1` há
normalização plena pelo tamanho; com `b = 0`, nenhuma.

## Resultados-chave

- **Saturação.** A contribuição de um termo não passa de um teto, por mais que ele
  se repita. Um $k_1$ alto deixa as repetições continuarem contando; um $k_1$
  baixo faz a contribuição de uma ocorrência nova cair depressa (p. 356-358).
- **Normalização suave.** Os autores partem de duas hipóteses opostas sobre por
  que um documento é mais longo (verbosidade, que pede dividir pelo tamanho, e
  escopo, que pede o contrário) e concluem que se deve normalizar só em parte, e
  daí o $b$ (p. 359).
- **O modelo não diz quanto valem $k_1$ e $b$.** Os autores admitem que isso pode
  ser visto como uma limitação, mas dizem que abre espaço para otimização com
  consultas avaliadas (p. 360).
- **Faixas que costumam funcionar:** `0,5 < b < 0,8` e `1,2 < k1 < 2`, com a
  ressalva de que os valores ótimos dependem do tipo de documento e de consulta
  (p. 360-361).
- **Robustez, com ganho possível.** O BM25 é conhecido por ser bastante robusto a
  mudanças pequenas nos parâmetros, mas há ganho relevante em ajustá-los,
  sobretudo numa coleção nova (p. 377).
- **Existem variantes do BM25** (p. 361). Algumas fixam `b = 0,5` e `k1 = 2`;
  outras acrescentam `(k1 + 1)` ao numerador, o que não muda o ranqueamento.

## Limitações

Declaradas: o ajuste de parâmetros custa avaliação humana e vale para a coleção
em que foi feito; a otimização de medidas de recuperação é difícil porque elas
têm platôs e máximos locais (p. 377-378).

Da leitura: é texto dos criadores do modelo, não uma avaliação independente. O
BM25 original (Robertson e Walker, 1994, e relatórios do TREC-3) não foi lido;
este texto o cita. O trabalho não compara o BM25 com busca por vetor.

## Relevância para este TCC

**Pendência 1 do método** (`texto/tcc1/secoes/03-metodologia.tex`, sobre o BM25
como linha de base da busca por palavra). Esta é a fonte da definição do BM25 e
dos parâmetros $k_1$ e $b$, e as duas descrições do texto batem com ela: "o $k_1$,
que regula a saturação da frequência do termo" (p. 357-358) e "o $b$, que regula a
normalização pelo tamanho da descrição" (p. 359).

Também sustenta **ajustar** o BM25 em vez de usar os valores prontos: o modelo
não dá os valores (p. 360), e o ótimo depende do tipo de documento (p. 361).
Descrições de item são textos curtos, e adotar uma faixa pensada para outros
documentos seria menos prudente do que ajustar no subconjunto de ajuste, como o
método já faz. Essa última parte é inferência minha; a fonte só diz que o ótimo
varia com o tipo de documento.

Ponto de cuidado, não de decisão: a grade do TCC é uma grade completa de 12
combinações (k1 em {0,9; 1,2; 1,5; 2,0}, b em {0,4; 0,75; 0,9}). A "grade" de
que o capítulo 5 fala (p. 379) é outra coisa, uma resolução mínima dos valores
permitidos dentro de uma busca gulosa. O texto do TCC pode chamar a sua de "grade"
sem problema, mas não deve atribuir a ela esta página. O que o capítulo 5 sustenta
é o ajuste de $(k_1, b)$ por uma medida de recuperação sobre consultas julgadas
(p. 377-378).

Outro ponto: as variantes do BM25 diferem (p. 361). O texto do TCC deve dizer qual
implementação usa e qual variante do peso de documento raro adota, porque a
fórmula da equação 3.15 não fixa essa escolha por si só.

## Citáveis

> "We refer to this behaviour as saturation. That is, any one term's contribution to the document score cannot exceed a saturation point (the asymptotic limit), however, frequently it occurs in the document." (Robertson; Zaragoza, 2009, p. 356)

> "Thus for high k, increments in tf continue to contribute significantly to the score, whereas for low k, the additional contribution of a newly observed occurrence tails off very rapidly." (Robertson; Zaragoza, 2009, p. 357-358)

> "Thus setting b = 1 will perform full document-length normalisation, while b = 0 will switch normalisation off." (Robertson; Zaragoza, 2009, p. 359)

> "This is the classic BM25 term-weighting and document-scoring function." (Robertson; Zaragoza, 2009, p. 360)

> "Concerning the internal parameters, the model provides no guidance on how these should be set. This may be regarded as a limitation of the model. However, it provides an opportunity for optimisation, given some evaluated set of queries and relevance judgements in the traditional retrieval experiment style." (Robertson; Zaragoza, 2009, p. 360)

> "A significant number of such experiments have been done, and suggest that in general values such as 0.5 < b < 0.8 and 1.2 < k1 < 2 are reasonably good in many circumstances. However, there is also evidence that optimal values do depend on other factors (such as the type of documents or queries)." (Robertson; Zaragoza, 2009, p. 360-361)

> "The BM25 and BM25F models are known to be quite robust with respect to their parameters, meaning that small changes in the parameter values (or in the collection) do not produce large changes in accuracy or relevance. Nevertheless significant gains in relevance can be obtained by properly optimising the parameters, specially when we deal with a new collection." (Robertson; Zaragoza, 2009, p. 377)

## Backlinks

- [[../decisões/2026-12-05-ajuste-do-bm25-por-grade]]
- [[thakur-2021-beir]]
- [[brum-2024-agrupamento-itens-similares]]
