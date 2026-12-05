---
tipo: decisão
data: 2026-12-05
status: aceita
tags: [decisão-relevante, avaliação, r1, c27, concordância, kappa]
---

# A concordância entre os julgadores é relatada com o kappa e a tabela de concordância

## Contexto

O método do TCC I diz que a concordância entre o autor e a servidora, nos pares
que os dois julgam, é relatada pela proporção de acordo e pelo kappa de Cohen,
com intervalo por reamostragem de itens
([[2026-12-05-r1-por-precisao-julgada]]). A leitura de Artstein e Poesio
(2008), fichada em `TCC/papers/artstein-2008-concordancia-entre-codificadores.md`,
levantou três pontos:

- para inferir a confiabilidade de um procedimento de anotação, eles preferem π
  ou α ao κ. O κ, dizem, informa a confiança nos dados que os julgadores
  produziram, e não a reprodutibilidade. Na prática, a diferença entre π e κ
  costuma ser pequena, e diminui quanto maior o acordo e quanto mais julgadores
  há (p. 571 e 590);
- quando uma categoria domina, como o "não" deve dominar aqui, o κ pode sair
  baixo mesmo com acordo alto, e por isso eles pedem a tabela de concordância
  (p. 573 e 591);
- medir a reprodutibilidade de um procedimento pede, na recomendação de
  Krippendorff que eles resumem, três ou mais julgadores, trabalhando de forma
  independente sobre instruções escritas fixadas antes (p. 575). Aqui são
  dois.

A escolha muda como a concordância é medida e relatada, então foi ao autor.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Proporção e κ, mais a tabela de concordância, com o κ declarado como medida da confiança nos pares julgados pelos dois | Mantém o que o texto já diz, resolve a prevalência pela tabela, e é a medida usada em julgamento de relevância | Não mede a confiabilidade do procedimento como um todo |
| B. Trocar o κ pelo α de Krippendorff | É a medida que a fonte prefere para o procedimento | Medir o procedimento pede três ou mais julgadores, e aqui são dois. Com uma categoria sim ou não, o α não traz pesos que o κ não tenha |
| C. κ e α lado a lado | Cobre as duas leituras | Mais texto, mais uma fonte para defender, e a fonte desaconselha relatar dois coeficientes em vez de escolher pela tarefa (p. 571) |

## Decisão

**Escolhida: A.** Decidida pelo autor em 05/12, antes de qualquer julgamento.

- A concordância é relatada pela proporção de acordo, pela tabela de
  concordância das três respostas e pelo κ, com intervalo por reamostragem de
  itens.
- O texto declara que o κ mede quanto confiar no julgamento dos pares que os
  dois julgaram, e não estende isso ao procedimento como um todo.
- O intervalo por reamostragem é escolha do método, e não vem da fonte, que cita
  a aproximação normal para o κ.

## Justificativa

- O que o texto afirma é quanto confiar no julgamento dos pares julgados pelos
  dois, e é isso que o κ informa, segundo a fonte (p. 571).
- Na prática, a diferença entre π e κ costuma ser pequena e diminui com o acordo
  (p. 571).
- A tabela mostra o que o κ esconde quando o "não" domina (p. 573 e 591).
- A reprodutibilidade do procedimento pede três ou mais julgadores (p. 575), e o
  desenho tem dois. Trocar de medida não resolveria isso.

**Correção de 05/12.** A recomendação levada ao autor dizia que, com dois
julgadores, a diferença entre κ e π ou α encolhe. A fonte diz o contrário: ela
encolhe com mais julgadores (p. 571 e 590). Dizia também que o α pede três ou
mais julgadores, quando essa é a recomendação de Krippendorff para medir a
reprodutibilidade de qualquer procedimento (p. 575), e que a calibração conjunta
das regras era um problema, quando a recomendação é justamente instruções
escritas fixadas antes. A releitura não muda a recomendação, pelos motivos
acima, e o autor foi avisado.

## Consequência

- O texto do TCC I passa a citar a tabela de concordância e o alcance do κ.
- O cálculo já existe no código, no cálculo da precisão julgada: ele grava a
  tabela de concordância das três respostas e a do "sim" contra as demais, com
  a proporção de acordo e o κ, cada um com intervalo por reamostragem de itens.
  A decisão não pede código novo.
- Afeta a avaliação, então vai à orientação na reunião seguinte, como
  informação. O autor decidiu sem esperar por ela, para não travar o trabalho.

## Critério de revisão

- Se entrar um terceiro julgador independente, o α volta à mesa, antes de
  calcular.

## Backlinks

- [[2026-12-05-r1-por-precisao-julgada]]
- [[2026-12-05-empate-ou-perda-no-r1-julgado]]
