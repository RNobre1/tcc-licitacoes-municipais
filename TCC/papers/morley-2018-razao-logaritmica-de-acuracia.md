---
tipo: paper
autores: ["Steven K. Morley", "Thiago V. Brito", "Daniel T. Welling"]
ano: 2018
titulo: "Measures of Model Performance Based On the Log Accuracy Ratio"
venue: "Space Weather, v. 16, n. 1, p. 69-88"
tags: [fundamentacao, razao-logaritmica, erro-relativo, rf23]
citacao_abnt: "MORLEY, Steven K.; BRITO, Thiago V.; WELLING, Daniel T. Measures of model performance based on the log accuracy ratio. Space Weather, v. 16, n. 1, p. 69-88, 2018. DOI: 10.1002/2017SW001669."
arquivo_local: "TCC/papers/morley-2018-razao-logaritmica-de-acuracia.pdf"
verificado: true
---

# Measures of Model Performance Based On the Log Accuracy Ratio

> **`verificado: true`** — conferido em 23/12/2026 contra o PDF publicado pela
> AGU/Wiley (20 páginas, acesso livre), lido inteiro com as referências:
> autores na ordem, título, periódico, volume 16, páginas 69 a 88 e DOI. O
> número 1 vem do registro no Crossref. O artigo não tem apêndice. O PDF
> imprime os autores com iniciais (S. K. Morley, T. V. Brito e D. T. Welling);
> os nomes por extenso são os do registro no Crossref.

## Síntese
O artigo revisa medidas de acurácia baseadas em erro relativo e propõe duas
derivadas do logaritmo da razão entre previsto e observado: a acurácia simétrica
mediana e o viés percentual simétrico. São pensadas para grandezas que variam
por ordens de grandeza, como o fluxo de elétrons nos cinturões de radiação.

## Contribuições
- Lista os defeitos do erro percentual absoluto médio (MAPE), entre eles a
  assimetria entre prever para mais e para menos.
- Define medidas que penalizam igualmente o mesmo fator nas duas direções.
- Mostra o uso da razão logarítmica para estimar a dispersão de um modelo
  multiplicativo.

## Método
Derivações, um exemplo sintético com ruído multiplicativo e dois casos com dados
de satélite.

## Resultados-chave
- Um fator 2 dá MAPE de 50% numa direção e 100% na outra, e a medida proposta
  dá 100% nas duas (p. 77).
- A razão logarítmica iguala o mesmo fator de diferença nas duas direções
  (p. 75).
- `exp(|ln Q|)` é a razão entre o maior e o menor dos dois valores (eqs. 8 e 9,
  p. 75).
- Medidas baseadas em razão ficam indefinidas com zero (p. 81 e 86).

## Limitações
- O domínio é o de clima espacial. Nada é sobre preço.
- As medidas propostas resumem um conjunto de previsões, e não ordenam
  candidatos.
- Os autores dizem que a lista de propriedades desejáveis não é universal
  (p. 70).

## Relevância para este TCC
Sustenta, em `texto/tcc1/secoes/04-desenvolvimento.tex`, no parágrafo da
distância logarítmica, a simetria da medida. A leitura em fator, que a tela usa
em "1,35× acima", é a razão da equação 9.

Versão lida antes: o manuscrito aceito, no repositório do Laboratório Nacional
de Los Alamos (55 páginas).

## Citáveis
> "Taking the logarithm ensures that a factor of 3 difference between x and y is the same magnitude of error, regardless of the direction of error." (Morley; Brito; Welling, 2018, p. 75)

> "underprediction and overprediction by the same factor should be penalized equally" (Morley; Brito; Welling, 2018, p. 70)

## Backlinks
- [[tofallis-2015-razao-logaritmica-manuscrito]]
- [[../decisões/2026-10-28-ordenacao-rf23]]
- [[../../docs/pesquisas/ordenacao-por-duas-dimensoes]]
