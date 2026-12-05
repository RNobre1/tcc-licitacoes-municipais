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
  ou α ao κ, embora a diferença encolha com poucos julgadores (p. 571 e 590);
- quando uma categoria domina, como o "não" deve dominar aqui, o κ pode sair
  baixo mesmo com acordo alto, e por isso eles pedem a tabela de concordância
  (p. 573 e 591);
- o α pede três ou mais julgadores independentes, e aqui são dois, com
  calibração conjunta das regras antes (p. 575).

A escolha muda como a concordância é medida e relatada, então foi ao autor.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Proporção e κ, mais a tabela de concordância, com o κ declarado como medida da confiança nos pares julgados pelos dois | Mantém o que o texto já diz, resolve a prevalência pela tabela, e é a medida usada em julgamento de relevância | Não mede a confiabilidade do procedimento como um todo |
| B. Trocar o κ pelo α de Krippendorff | É a medida que a fonte prefere para o procedimento | Pede três ou mais julgadores independentes; aqui são dois, e calibrados juntos |
| C. κ e α lado a lado | Cobre as duas leituras | Mais texto, mais uma fonte para defender, e o α continua mal servido por dois julgadores |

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

- Com dois julgadores, a diferença entre κ e π ou α encolhe (p. 590).
- A tabela mostra o que o κ esconde quando o "não" domina.
- O α foi pensado para três ou mais julgadores independentes, e o desenho tem
  dois, com regras combinadas antes. Trocar de medida não resolveria isso.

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
