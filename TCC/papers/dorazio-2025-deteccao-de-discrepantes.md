---
tipo: paper
autores: ["Marcello D'Orazio"]
ano: 2025
titulo: "An empirical comparison of some outlier detection methods with longitudinal data"
venue: "arXiv, preprint arXiv:2507.21203v1"
tags: [estatistica, discrepante, estatistica-oficial, valor-estimado, preprint, c37]
citacao_abnt: "D'ORAZIO, Marcello. An empirical comparison of some outlier detection methods with longitudinal data. arXiv, 28 jul. 2025. Preprint arXiv:2507.21203v1. Disponível em: https://arxiv.org/abs/2507.21203. Acesso em: 23 dez. 2026."
arquivo_local: "TCC/papers/dorazio-2025-deteccao-de-discrepantes.pdf"
verificado: true
---

# An empirical comparison of some outlier detection methods with longitudinal data

> Lido inteiro em 21/12/2026, na pesquisa sobre o MAD zero. Em 23/12, título, autor, data e a passagem citada (p. 3) foram conferidos no PDF. Preprint, sem revisão por pares.

## Síntese

Compara métodos clássicos da estatística oficial, entre eles o de Hidiroglou e Berthelot (1986), com métodos de mineração de dados, para achar discrepantes em painéis: a mesma variável medida nas mesmas unidades em duas datas.

## Resultados-chave

- O método de Hidiroglou e Berthelot põe uma constante A, positiva e pequena (sugerida 0,05), na distância entre a mediana e os quartis, para os casos em que os valores estão concentrados demais em torno da mediana (p. 3).
- Quando mais de um quarto das unidades têm o mesmo valor, Hidiroglou e Emond (2018) trocam os quartis pelos percentis 10 e 90, porque senão o método acusa unidades demais (p. 3).
- Todos os métodos comparados exigem escolher parâmetros, e nenhum dispensa a inspeção dos dados.

## Limitações

Painéis com centenas ou milhares de unidades, e não conjuntos de 3 a 10 preços. O artigo de 1986 não foi lido no original.

## Relevância para este TCC

É a descrição usada para o precedente do piso no MAD, na subseção do valor estimado. O valor do piso, ln(1,25)/3, é calibração do autor do TCC, e não deste artigo.

## Citáveis

> "The constant A is a positive small quantity (suggested A = 0.05) introduced to overcome cases [...] that may occur when the ratios are too concentrated around their median" (D'Orazio, 2025, p. 3)

## Backlinks

- [[../decisões/2026-12-21-piso-do-mad-no-criterio-de-discrepante]]
- `docs/pesquisas/mad-zero-no-criterio-de-discrepante.md`
