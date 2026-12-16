---
tipo: paper
autores: ["Jeff Sauro", "James R. Lewis"]
ano: 2010
titulo: "Average Task Times in Usability Tests: What to Report?"
venue: "CHI 2010, Atlanta, ACM, p. 2347-2350"
tags: [metodo, avaliacao, tempo-de-tarefa, media-geometrica, protocolo-r3]
citacao_abnt: "SAURO, Jeff; LEWIS, James R. Average task times in usability tests: what to report? In: CONFERENCE ON HUMAN FACTORS IN COMPUTING SYSTEMS (CHI '10), 2010, Atlanta. Proceedings [...]. New York: ACM, 2010. p. 2347-2350. DOI: 10.1145/1753326.1753679."
arquivo_local: "TCC/papers/sauro-2010-tempo-medio-de-tarefa.pdf"
verificado: true
---

# Average Task Times in Usability Tests: What to Report?

> **`verificado: true`** — conferido em 16/12/2026 contra o PDF dos anais (4
> páginas, lido inteiro): autores na ordem, título, evento, cidade, datas e
> páginas 2347 a 2350, impressas no rodapé. Título dos anais e DOI vêm do
> registro da ACM, porque o PDF não os imprime.

## Síntese
O tempo de tarefa em testes de usabilidade tem assimetria positiva, com cauda
longa à direita. Quem percebe isso costuma relatar a mediana da amostra, mas a
mediana de amostra pequena é estimador enviesado da mediana da população. Por
simulação com 61 tarefas de amostra grande, os autores mostram que a média
geométrica estima melhor o centro da distribuição.

## Contribuições
- Compara, como estimadores do centro, a mediana da amostra com as médias
  aritmética, geométrica e harmônica, duas médias aparadas e a winsorizada, em
  amostras de 2 a 25 tempos.
- Recomenda a média geométrica, calculada sobre o logaritmo dos tempos e
  devolvida à escala original, para amostras pequenas.

## Método
Reamostragem de Monte Carlo sobre 61 tarefas de testes de usabilidade com
amostra grande, 1.000 amostras por combinação de tarefa e tamanho de amostra,
de 2 a 25. A mediana da tarefa inteira é tomada como o centro da população. Erro
medido pela raiz do erro quadrático médio e viés pela diferença média.

## Resultados-chave
- A média geométrica tem, em média, 13% menos erro e 22% menos viés que a
  mediana da amostra (resumo, p. 2347).
- As médias aparadas, harmônica e winsorizada ficaram piores que a mediana.

## Limitações
- O tamanho da amostra é o número de usuários numa mesma tarefa, e não o
  número de tarefas feitas por um usuário. O R3 tem uma servidora decidindo
  vários itens. A assimetria do tempo é a mesma ideia, mas a transposição é do
  autor deste TCC, e não da fonte.
- As tarefas são de testes de usabilidade de produtos de software, não de
  trabalho de rotina em compras públicas.
- Artigo curto (nota de quatro páginas), sem intervalo de confiança para os
  percentuais de ganho.

## Relevância para este TCC
Sustenta, em `texto/tcc1/secoes/03-metodologia.tex`, no critério de aceitação
de R3, a afirmação de que o tempo de tarefa é assimétrico e de que a média
geométrica estima o centro com menos erro e viés que a mediana em amostras
pequenas. A outra metade do argumento, a de que a comparação relativa pede a
média geométrica, vem de Fuhr (2017, p. 35).

## Citáveis
> "The distribution of task time data in usability studies is positively skewed." (Sauro; Lewis, 2010, p. 2347)

> "Using the geometric mean to estimate the center of the population will, on average, have 13% less error and 22% less bias than the sample median." (Sauro; Lewis, 2010, p. 2347)

## Backlinks
- [[motulsky-2025-dados-lognormais]]
- [[fuhr-2017-erros-comuns]]
- [[../decisões/2026-12-14-limiar-do-r3]]
- [[../../docs/pesquisas/limiar-do-r3]]
