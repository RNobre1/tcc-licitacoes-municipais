---
tipo: decisão
data: 2026-12-21
status: aceita pelo autor; a prática da escolha do método é conferida com a servidora em 24/12
tags: [pesquisa-de-preços, rf25, rn09, valor-estimado, teste-de-campo]
---

# Escolha do método e justificativa do valor estimado (RF25)

## Contexto

A próxima fatia do C37 é o RF25: o sistema calcula o valor estimado pelo
critério escolhido pela usuária, com memória de cálculo. A primeira fatia, o
critério de preço discrepante com o piso no MAD, foi integrada em 21/12. Hoje
a tela mostra a média, a mediana e o menor preço lado a lado, sem que nenhum
deles seja o valor estimado do item.

A IN SEGES 65/2021 diz o que precisa ser decidido. O art. 6º admite a média, a
mediana ou o menor dos valores, sobre três preços ou mais, desconsiderados os
inexequíveis, os inconsistentes e os excessivamente elevados. O art. 3º exige,
no documento da pesquisa, o método estatístico aplicado (V), as justificativas
da metodologia, em especial para desconsiderar valores (VI), e a memória de
cálculo (VII). A RN09 registra que a prática observada no setor é a média
aritmética.

Antes de implementar, ficaram duas perguntas que mudam o que o documento afirma
num processo real: em que nível a servidora escolhe o método, e quem escreve a
justificativa da metodologia.

## Opções consideradas

**Nível da escolha do método**

| Opção | Prós | Contras |
|---|---|---|
| A. Um método por pesquisa, que qualquer item pode trocar | Uma escolha por processo, com menos cliques no campo; o documento traz uma seção de metodologia, como o art. 3º a lista | Item com preços muito dispersos precisa de troca explícita |
| B. Um método por item | Mais fiel a cada item | Mais cliques por processo, e o tempo do campo cresce sem ganho de conformidade |
| C. Média já marcada, trocável | Mais rápido; segue a prática do setor (RN09) | O sistema passa a escolher por ela num processo real, e a escolha deixa de ser ativa |

**Autoria da justificativa da metodologia**

| Opção | Prós | Contras |
|---|---|---|
| A. Ela escreve; o sistema registra os fatos | A justificativa é do agente responsável (art. 3º, II); os fatos (quantos preços, o critério, o que saiu) entram sozinhos na memória de cálculo | Ela escreve um texto a mais por processo |
| B. Texto-modelo sugerido pelo sistema, editável | Mais rápido | O sistema redige justificativa de processo real, e o texto-modelo tende a ser aceito sem leitura |

## Decisão

**Escolhidas:** um método por pesquisa, que qualquer item pode trocar, sem
nenhum método marcado de antemão; e a justificativa escrita por ela, com os
fatos registrados pelo sistema.

- O método vale para a pesquisa do processo inteiro. Um item pode adotar outro
  método, e então esse item tem justificativa própria.
- Nenhum método vem marcado. Enquanto ela não escolher, o item mostra os três
  valores, como hoje, e nenhum deles é o valor estimado.
- A justificativa da metodologia é um texto dela: uma por pesquisa, mais uma
  por item que troque de método e uma por preço sinalizado que ela decida
  desconsiderar.
- O texto é obrigatório para encerrar a pesquisa. O encerramento entra com o
  RF28, que espera a D7. Até lá, a tela só aponta o que falta.
- O arredondamento não muda (D14): o valor exato fica na memória de cálculo, e
  a tela continua exibindo duas casas.

## Justificativa

- **Escolha ativa.** Num processo real, o valor estimado é teto (RN05). Se o
  método viesse marcado, o sistema estaria escolhendo por ela, e o documento
  diria que ela escolheu.
- **Um método por pesquisa** corresponde à forma do documento, que tem uma
  seção de método e de justificativa (art. 3º, V e VI). Também reduz o tempo do
  campo, sem perder a troca por item quando os preços pedirem.
- **A justificativa é do agente responsável** (art. 3º, II). O que o sistema
  sabe são os fatos, e eles entram na memória de cálculo sem ela digitar.

## Consequência

- O C37b implementa, nesta ordem:
  - o método por pesquisa;
  - a troca por item;
  - as justificativas;
  - o valor estimado do item;
  - o descarte do preço sinalizado com justificativa (D13, com três ou quatro
    preços);
  - a indicação do que falta para encerrar.
- Há modelo de dados novo, com migração. A migração roda no banco do Mac só
  com o ok do autor, depois da reunião de 22/12.
- A exportação da memória de cálculo sai com o documento do RF26.
- Os outros critérios do art. 6º, § 1º, e o percentual do § 2º ficam fora do
  escopo.
- Em 24/12, o autor confirma com a servidora se ela escolhe o método uma vez
  por processo.

## Critério de revisão

- Se a servidora disser que escolhe o método item a item, a escolha passa a ser
  por item.
- Se a orientação pedir texto-modelo, ou objetar ao documento em processo real
  (C37), a decisão volta ao autor.

## Backlinks

- [[2026-12-16-fechar-a-pesquisa-antes-do-teste-de-campo]]
- [[2026-12-16-criterio-de-preco-discrepante]]
- [[2026-12-21-piso-do-mad-no-criterio-de-discrepante]]
