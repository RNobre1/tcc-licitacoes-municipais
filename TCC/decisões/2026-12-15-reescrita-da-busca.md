---
tipo: decisão
data: 2026-12-15
status: aceita
tags: [rf43, triagem, busca, r1, r3, teste-de-campo, decisão-relevante]
---

# A servidora pode reescrever a busca, e cada consulta fica registrada

## Contexto

A triagem busca os candidatos sempre com o texto do item cadastrado. A tela não
tem campo para reescrever a consulta: o único campo é o do preço esperado. Até
aqui isso bastava, porque os itens eram os 11 de demonstração.

Em janeiro, a servidora usa o sistema com itens reais, na sessão do R3 e no
teste de campo. O texto de um item pode estar mal escrito para a busca. No banco
de preços, ela pode trocar as palavras e buscar de novo. No sistema, a única
saída seria editar o próprio item, o que altera a descrição cadastrada.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Campo editável, com cada consulta registrada | É o uso real; o R3 compara o fluxo do sistema com o fluxo de hoje; a primeira busca continua sendo a do R1 | Código e um requisito novo antes de janeiro |
| Sem campo: só o texto do item | Nenhum código | O sistema fica em desvantagem no R3; para buscar de outro jeito, ela teria de alterar o item |
| Decidir depois do ensaio | Decide com evidência | Pode não dar tempo de implementar antes da sessão |

## Decisão

**Escolhida:** campo editável, com cada consulta registrada. Decidido pelo autor
em 15/12.

## Justificativa

O R3 mede o tempo por item com o sistema contra o tempo por item como hoje. Se
só um dos dois lados permite tentar outras palavras, a comparação fica
desequilibrada contra o sistema por um motivo que não é a busca semântica.

A primeira busca de cada item continua sendo o texto do item, montado como na
avaliação (C22). Assim, o primeiro resultado que ela vê é exatamente a condição
que o R1 mediu, e o que vem depois é o uso dela.

## Consequência

- **Novo requisito: RF43.** A primeira busca de cada item usa o texto do item. O
  operador pode reescrever a consulta e buscar de novo. O sistema registra cada
  consulta usada no item. O RF43 entra no UC04, triar candidatos.
- **As consultas registradas viram dado do R3.** Para cada item da condição com
  o sistema, dá para contar quantas vezes ela reescreveu a busca. Isso não muda o
  limiar do R3 (C32); é diagnóstico, e ajuda a explicar o tempo.
- **O R1 não muda.** Ele vale para a primeira busca, que é a única que não
  depende da servidora.
- **A implementação entra no mesmo trabalho da tela de cadastro (RF42)**, porque
  os dois mexem na mesma função de busca.
- **Remover um item não apaga as consultas dele.** Decidido pelo autor em
  15/12, depois que a revisão do cadastro mostrou que a remoção apagava o
  histórico junto. O item sai da lista, e as consultas ficam guardadas com uma
  cópia do texto do item, para que o dado do R3 não suma.
- **A consulta reescrita vai no endereço da página**, como o preço esperado.
  Ela não é sigilosa, mas segue o mesmo caminho fechado a log e a cache.

## Critério de revisão

- O ensaio mostrar que ela reescreve a busca em quase todo item. Então o texto
  do item, ou a forma de montá-lo, precisa de outra atenção antes da sessão.
- O registro das consultas se mostrar sensível de algum modo que hoje não se vê.

## Backlinks

- [[2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo]]
- [[2026-12-14-limiar-do-r3]]
- `docs/requisitos/README.md`, RF43
- `docs/casos-de-uso/README.md`, UC04
