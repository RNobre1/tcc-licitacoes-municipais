---
tipo: decisão
data: 2026-12-23
status: aceita
tags: [decisão-relevante, d33, rf32, rf30, política-de-dados, usabilidade]
---

# O registro da triagem entra antes do campo, com o preço esperado (D33)

## Contexto

O RF32 pede registrar, para cada decisão, quem decidiu, quando, quais candidatos
estavam disponíveis e sob qual critério. Até 22/12, o sistema guardava só a
consulta e o último estado de cada decisão. A base cresce todo dia, então a lista
que a servidora viu numa data não se refaz depois.

Em 16/12, o autor tinha deixado a autoria e a trilha para depois do campo
([[2026-12-16-pontos-da-auditoria-e-da-triagem]]). A sessão do R3 e o teste de
campo são o primeiro uso real, e o que não for gravado neles se perde.

O preço esperado digitado entra na ordem da lista, e pode ser orçamento sigiloso
(Lei nº 14.133/2021, art. 24).

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Registro com o preço esperado | Explica por que a lista saiu naquela ordem; atende ao "sob qual critério" do RF32 | Guarda um valor que pode ser sigiloso, numa tabela que só aceita inclusão |
| B. Registro sem o preço esperado | Nenhum valor sigiloso a mais no banco | A ordem da lista fica sem explicação quando houve preço |
| C. Deixar tudo para depois do campo | Nenhuma mudança antes do uso real | O uso real fica sem registro, e isso não se recupera |

## Decisão

**Escolhida:** A, pelo autor, em 23/12, pela ferramenta de perguntas. Na mesma
resposta, ele aprovou o leiaute novo da página do processo, com os itens primeiro.

## Justificativa

A política de dados de 15/12 já permite que o valor sigiloso fique no banco do Mac
do autor, e só nele. O registro não muda tela nenhuma, e a página nova não muda o
que o sistema calcula.

## Consequência

- Duas tabelas novas no banco, que recusam alteração e exclusão: a lista
  apresentada, na ordem, e o histórico de cada decisão, com quem decidiu.
- O preço esperado continua fora de log, de cópia em nuvem e de exportação de
  teste. As cópias do banco feitas no próprio Mac passam a contê-lo.
- Decisões tomadas antes da migração não têm registro, e nada foi preenchido para
  trás.
- A tela que reconstitui uma pesquisa antiga (RF30) continua para depois.

## Critério de revisão

- A servidora ou o setor pedirem que o valor não fique guardado. Nesse caso, o
  registro volta à opção B para as pesquisas novas.
- O sistema sair do Mac do autor.

## Backlinks

- [[2026-12-16-pontos-da-auditoria-e-da-triagem]]
- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-11-24-espaco-de-busca-e-preco-do-candidato]]
