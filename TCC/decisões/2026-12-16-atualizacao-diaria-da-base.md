---
tipo: decisão
data: 2026-12-16
status: aceita
tags: [a3, ingestao, atualizacao, indice, teste-de-campo]
---

# Atualização da base no teste de campo: rotina diária no Mac

## Contexto

A A3 pergunta como a base pública de contratações entra e se mantém no sistema.
Para a avaliação, ela foi decidida em 27/11: o índice é construído uma vez,
depois da coleta nacional e da A7
([[2026-11-27-indexacao-apos-a-coleta]]). Faltava o uso real.

Em 29/11, o autor deu a direção: uma rotina diária coleta o dia anterior e
indexa só essa fatia, para que os dias novos já estejam no índice quando a
servidora usar. A decisão esperava a A8, porque a rotina roda na máquina que
hospeda o teste. A A8 fechou em 15/12 com o Mac do autor
([[2026-12-15-hospedagem-do-teste-de-campo]]), e a coleção nacional foi
construída no mesmo dia, com 16.408.810 pontos.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Rotina diária no Mac | As compras do dia anterior já estão no índice quando ela usa; é a direção de 29/11 | Precisa de agendador, de teste e de registro do que cada noite coletou; ocupa a máquina por dezenas de minutos por noite, pela média de cerca de 3 mil compras por dia |
| Índice congelado em 03/12 | Nenhum trabalho novo, e o índice fica igual ao da avaliação | Em janeiro, nenhuma compra posterior a 03/12 aparece, justo as mais próximas da data da pesquisa |
| Atualização manual semanal | Controle de quando a máquina é ocupada | Depende do autor lembrar; até sete dias de defasagem |

## Decisão

**Escolhida:** rotina diária no Mac, decidida pelo autor em 16/12.

## Justificativa

A IN SEGES/ME nº 65/2021 aceita, entre os parâmetros, contratações similares
no período de até um ano anterior à data da pesquisa (art. 5º, II). A janela
anda todo dia, e um índice parado perde justamente as compras mais recentes. O
Mac já fica ligado durante todo o teste, por decisão da A8, de modo que a rotina
não acrescenta condição nova.

O tempo por noite é estimativa, e não medição: a coleta de uma semana do Pará
levou 49,6 s em 05/11, e a escala nacional é maior. A primeira execução real
mede.

## Consequência

- Um trabalho de implementação, antes do teste de campo: o agendamento no
  macOS, a coleta do dia anterior, a indexação só dessa fatia na coleção do
  sistema e um registro, por noite, do que entrou e do que falhou.
- A avaliação não muda. A busca exata que mede o R1 roda fora do Qdrant, sobre
  os vetores gravados da bateria, e a rotina só escreve na coleção que a tela
  usa.
- A coleta do preço homologado (D17) fica fora desta rotina e, se entrar,
  muda o tempo por noite.
- O texto tira a A3 da tabela de decisões abertas.

## Critério de revisão

Reabrir se a rotina de uma noite não terminar antes do horário de uso da
servidora, se ela disputar a máquina com o uso a ponto de atrasar a busca, ou
se a A8 mudar de máquina.

## Backlinks

- [[2026-11-27-indexacao-apos-a-coleta]]
- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-12-15-armazenamento-da-colecao-nacional]]
