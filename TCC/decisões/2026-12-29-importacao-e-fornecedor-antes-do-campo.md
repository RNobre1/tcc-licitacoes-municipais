---
tipo: decisão
data: 2026-12-29
status: aceita
tags: [decisão-relevante, c49, c47, rf15, rf26, privacidade, teste-de-campo]
---

# A importação por planilha e o fornecedor no mapa entram antes da sessão (C49)

## Contexto

A versão estava congelada desde a madrugada de 29/12
([[2026-12-27-telas-definitivas-antes-da-sessao]]). Duas faltas apareceram na preparação da
sessão:

- **Planilha (RF15).** A servidora cadastra a lista de itens no banco de preços importando
  uma planilha. No sistema, ela teria de digitar item por item, o que não serve para as
  cotações de janeiro. O requisito é essencial desde setembro.
- **Fornecedor.** O relatório do banco traz o fornecedor vencedor de cada preço. O mapa do
  sistema trazia só o órgão que comprou. O fornecedor tinha ficado de fora em 22/12 de
  propósito: ele pode ser pessoa física, e o documento dele seria o CPF.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. As duas entram antes da sessão, que passa a usar a versão nova | Sessão, treino e campo na mesma versão; ela aprende o que vai usar | Mudança na véspera |
| B. As duas entram depois da sessão, antes do campo | A sessão não corre risco | Duas versões; o treino mostraria um caminho que muda em janeiro |
| C. Ficam para depois do campo | Nenhum risco | Digitação à mão de listas inteiras; documento mais pobre que o do banco |

## Decisão

**Escolhida:** A, pelo autor, em 29/12, com a condição de passar por testes, navegador e
revisão independente antes do primeiro item. Sem isso, a sessão usa a versão anterior.

**O que o mapa mostra do fornecedor:**

- empresa: razão social e CNPJ, que são públicos;
- pessoa física: nem nome nem CPF, só o aviso de que ela está identificada no registro do
  PNCP, cujo endereço já está na linha;
- razão social de empresário individual que traga o CPF no fim: o CPF é cortado;
- fornecedor estrangeiro: sem nome, porque o PNCP não diz se é empresa ou pessoa;
- fornecedor sem dado no registro: o preço continua valendo, e o mapa diz que não foi
  informado.

## Justificativa

Nenhuma das duas muda a busca, a ordem dos candidatos, a tela de triagem ou o cálculo. O
que a sessão mede continua igual. A regra da pessoa física mantém o motivo da exclusão de
22/12 e devolve ao documento o que o processo espera.

## Consequência

- A forma do documento passa à versão 2. Nenhum mapa tinha sido emitido no banco real.
- A tabela de preços do PDF ganhou uma coluna e larguras novas. No caminho saiu um defeito
  antigo: o cabeçalho da tabela podia ficar sozinho no pé da página.
- O PNCP não traz o endereço do fornecedor. O relatório do banco traz.

- A revisão independente achou, antes da integração, planilhas em que a importação leria a
  coluna errada sem avisar: quantidade por secretaria, título de valor com a palavra
  quantidade, aba oculta e mais de uma aba. O sistema passou a recusar e dizer o motivo, em
  vez de adivinhar, e a mostrar de que aba e de que coluna leu.

- **Conserto de 29/12, à noite, antes do treino.** O modelo de planilha do banco de preços traz a
  coluna da unidade sem título, e a importação recusava o arquivo real da servidora. Agora ela
  aceita a coluna sem título quando a maior parte do que está escrito nela é unidade conhecida, e a
  tela de conferência diz de que letra leu. Os 32 itens foram lidos, todos com a unidade.

## Critério de revisão

- O modelo de planilha do banco de preços ter colunas que o sistema não reconhece.
- O jurídico ou o controle interno pedir outro dado do fornecedor.

## Backlinks

- [[2026-12-22-autenticidade-e-datas-da-pesquisa]]
- [[2026-12-27-telas-definitivas-antes-da-sessao]]
- [[2026-12-29]]
