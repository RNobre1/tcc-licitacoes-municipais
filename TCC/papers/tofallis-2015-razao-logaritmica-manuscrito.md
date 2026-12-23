---
tipo: paper
autores: ["Chris Tofallis"]
ano: 2015
titulo: "A Better Measure of Relative Prediction Accuracy for Model Selection and Model Estimation"
venue: "Journal of the Operational Research Society, v. 66, n. 8, p. 1352-1362 (lida a versão do autor)"
tags: [fundamentacao, razao-logaritmica, erro-relativo, rf23]
citacao_abnt: "TOFALLIS, Chris. A better measure of relative prediction accuracy for model selection and model estimation. Journal of the Operational Research Society, v. 66, n. 8, p. 1352-1362, 2015. DOI: 10.1057/jors.2014.103. Versão do autor: arXiv:2105.05249."
arquivo_local: "TCC/papers/tofallis-2015-razao-logaritmica-manuscrito.pdf"
verificado: true
---

# A Better Measure of Relative Prediction Accuracy for Model Selection and Model Estimation

> **`verificado: true`** — conferido em 23/12/2026. **A versão lida é a do
> autor**, e não a da editora: 25 páginas, lidas inteiras com o apêndice. O
> arquivo é idêntico no arXiv (2105.05249) e no repositório da Universidade de
> Hertfordshire (uhra.herts.ac.uk/id/eprint/5086). Ele imprime o periódico,
> o volume 66, as páginas 1352 a 1362 e o DOI. O número 8 e o mês (agosto de
> 2015) vêm do registro no Crossref. A versão publicada é paga e não foi lida.
> A errata (v. 66, n. 3, p. 524, DOI 10.1057/jors.2014.124), de acesso livre,
> foi lida: corrige uma equação da demonstração da seção 3.2.

## Síntese
O artigo mostra que o erro percentual absoluto médio (MAPE) favorece modelos que
preveem para baixo e propõe no lugar o logaritmo da razão entre previsão e
valor real. Prova que o ajuste por mínimos quadrados dessa razão prevê a média
geométrica e compara as medidas por simulação.

## Contribuições
- Explica o viés do MAPE pela assimetria do denominador.
- Traz para a previsão o resultado de Törnqvist, Vartia e Vartia (1985) sobre
  medidas de mudança relativa.
- Liga a medida à regressão com erro multiplicativo.

## Método
Demonstrações, ajuste a dois conjuntos de dados de esforço de projetos de
software e simulações de Monte Carlo para seleção de modelo.

## Resultados-chave
- O logaritmo da razão é simétrico: trocar o previsto pelo real só muda o sinal
  (p. 6 e 22), e a medida é adimensional (p. 22).
- Pelo resultado citado de Törnqvist e colegas, `ln(g/f)` é o indicador de
  mudança relativa simétrico, aditivo e normado (p. 5 e 6).
- O erro percentual é assimétrico: prever 10 e obter 100 dá 90%, e prever 100 e
  obter 10 dá 900% (p. 6, exemplo de Shepperd e MacDonell).
- Com ruído multiplicativo, a soma dos quadrados de `ln Q` escolhe o modelo
  verdadeiro mais vezes que o MAPE (tabelas 1 e 2, p. 16 e 17). Com ruído
  aditivo, outra medida (LSD) se sai melhor, e a razão logarítmica pende para
  baixo (p. 18 e 19).
- O autor recomenda a medida quando os dados parecem ter erro multiplicativo,
  isto é, são heterocedásticos (p. 20).

## Limitações
- Os dados são de esforço de software e de simulação, e não de preço.
- A aditividade e a normalização vêm de fonte citada e não lida aqui.
- A vantagem sobre o MAPE é demonstrada para seleção e estimação de modelos, e
  não para ordenar candidatos.
- As páginas citadas são as do manuscrito, e não as da revista. Por isso a
  citação no texto vai sem número de página.

## Relevância para este TCC
Sustenta, em `texto/tcc1/secoes/04-desenvolvimento.tex`, no parágrafo da
distância logarítmica, as propriedades da razão logarítmica e a ressalva de que
ela é preferível quando a dispersão cresce com o nível.

## Citáveis
Páginas do manuscrito.

> "This measure is symmetric in the sense that interchanging f and g merely alters the sign" (Tofallis, 2015, p. 6 do manuscrito)

> "Ln(Q) = ln(forecast/actual) is dimensionless" (Tofallis, 2015, p. 22 do manuscrito)

## Backlinks
- [[morley-2018-razao-logaritmica-de-acuracia]]
- [[../decisões/2026-10-28-ordenacao-rf23]]
- [[../../docs/pesquisas/ordenacao-por-duas-dimensoes]]
