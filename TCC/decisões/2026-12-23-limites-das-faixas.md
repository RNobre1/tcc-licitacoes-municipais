---
tipo: decisão
data: 2026-12-23
status: aceita pelo autor; a apresentar à orientação em 12/01/2027
tags: [decisão-relevante, c15, rf23, r2, g-sigma, faixa-de-comparabilidade]
---

# Os limites das faixas ficam em 0,80 e 0,60 (C15)

## Contexto

O RF23 ordena os candidatos por faixa de comparabilidade e, dentro da faixa, pela
proximidade ao preço esperado. As faixas saem da semelhança entre o item e o
candidato: alta a partir de 0,80, média a partir de 0,60 e baixa abaixo disso. Os
dois números nasceram no protótipo, como provisórios, e a medição do R2 esperava
que fossem fixados antes, para o limite não ser escolhido pelo resultado.

Em 23/12, 25 pares de limites foram testados nos 92 itens de ajuste. Nenhum dá um
ganho diferente de zero para o preço esperado, e o par com o maior número muda
conforme a reamostragem dos itens. Sem faixa nenhuma, o ganho também não cresce.
A medição está em
[[../validações/2026-12-23-limites-das-faixas-no-ajuste]].

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Manter 0,80 e 0,60 | É o que a tela já mostra e o que os testes usam; não escolhe pelo resultado | Os números continuam sem justificativa própria além do uso |
| B. Adotar 0,85 e 0,75, o maior ganho no ajuste | Maior número observado | A diferença é de um item em 92; seria escolher ruído com cara de ajuste |
| C. Tirar as faixas | Tela mais simples | Muda o RF23 e a decisão da ordenação, sem ganho medido |

## Decisão

**Escolhida:** A, pelo autor, em 23/12, pela ferramenta de perguntas.

O texto declara que o ajuste não distingue os limites testados, e que eles são uma
escolha de projeto.

## Justificativa

A medição não dá motivo para trocar, e trocar pelo maior número levaria para a
medição um limite escolhido pelo acaso. Manter o que está em uso não custa nada e
não muda a tela que a servidora vai usar.

## Consequência

- A C15 fecha, e o R2 e o G(σ) são medidos uma única vez na partição de medição,
  com estes limites. Pelo critério pré-registrado, o R2 continua não aceito
  qualquer que seja o número, porque o R1 saiu inconclusivo.
- Os limites deixam de ser chamados de provisórios no código e no texto.
- A hipótese de 05/12, de que o preço ajuda pouco por causa das faixas, não se
  sustentou no ajuste.

## Critério de revisão

- A servidora não entender por que quase tudo aparece numa faixa só, ou usar a
  faixa de um jeito que a medição não previu.
- A troca do modelo do sistema, porque a escala da semelhança é própria de cada
  modelo.
- Uma mudança depois da medição do R2 é declarada como posterior a ela.

## Backlinks

- [[2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional]]
- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[../validações/2026-12-23-limites-das-faixas-no-ajuste]]
