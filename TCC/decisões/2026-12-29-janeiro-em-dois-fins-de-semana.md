---
tipo: decisão
data: 2026-12-29
status: aceita pelo autor; apresentar à orientação em 12/01, antes de executar
tags: [decisão-relevante, avaliação, r3, c52, c19, c40, tempo-de-tarefa]
---

# O tempo de janeiro é medido em dois fins de semana, com os mesmos itens nas duas ferramentas (C52)

> Decidida e registrada **antes** do primeiro item da sessão do R3, para que o resultado da
> sessão não escolha a regra desta medida.

## Contexto

Pelo protocolo de 08/12, as cotações reais de janeiro alternariam entre o banco de preços e o
sistema, uma ferramenta por processo, com o tempo corrido, sem parar nas interrupções
([[2026-12-08-protocolo-do-teste-de-tempo]]). Ele foi apresentado à orientação em 22/12.

Em 29/12 o autor reviu o desenho. No dia a dia, outra demanda interrompe a cotação e entra em
todos os tempos. Alternar processos diferentes compara processos, e não só ferramentas. E
fazer um processo real só no sistema depende de o jurídico aceitar o documento (C50).

A pesquisa está em `docs/pesquisas/desenho-da-medicao-de-janeiro.md`.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Como estava: uma ferramenta por processo, no dia a dia | Uso real | A interrupção entra no tempo; processo difícil contra processo fácil; depende da C50 |
| B. O mesmo processo nas duas, no dia a dia, alternando qual começa | Compara o processo com ele mesmo | Trabalho dobrado em semana de prazo; a interrupção continua |
| C. Fins de semana controlados, com os mesmos itens nas duas | Sem interrupção; cada item comparado com ele mesmo; a parte do banco adianta o trabalho dela | Nada se mede da rotina; a segunda vez leva a lembrança da primeira |
| D. Só a sessão do R3 | Nenhum trabalho a mais | Só confirma efeito grande |

## Decisão

**Escolhida: C**, pelo autor, com **dois** fins de semana de 20 itens. Datas previstas: 16 e
17/01 e 23 e 24/01. Um terceiro fica de reserva, só para o caso de um dos dois não acontecer.

### Como é feito

- **Processo.** O próximo da fila que ela teria de cotar na semana seguinte. Não se escolhe
  pelo tamanho nem pela dificuldade. Fica de fora processo de obra ou serviço. Os dois fins de
  semana usam processos diferentes.
- **Itens.** Vinte por fim de semana. Com mais de 20 no processo, sorteiam-se 20, e o resto ela
  cota no banco durante a semana, na mesma cotação. Com menos, entram todos, e completa-se com
  o processo seguinte.
- **Sorteio.** Os 20 são divididos em dois grupos de 10, por sorteio com semente gravada antes.

| | Grupo A | Grupo B |
|---|---|---|
| Sábado | banco de preços | sistema |
| Domingo | sistema | banco de preços |

- **Ordem no dia.** Blocos de até três itens, alternando a ferramenta, como na sessão (C43).
- **Tempo.** As definições da sessão: começa quando a especificação aparece para ela, termina
  em "pronto" ou na desistência, e a pausa sai da conta. O cadastro fica fora do tempo (C48).
- **Domingo.** Ela não consulta o que escolheu no sábado para aqueles itens.
- **À distância.** Por chamada de vídeo. O autor mostra a página do cronômetro na tela
  compartilhada e marca o tempo.
- **Sistema e base.** A mesma versão da sessão. A base para de receber dias novos na véspera.

### A regra da análise, fixada agora

1. **Contraste.** Por item, o logaritmo do tempo no sistema menos o logaritmo do tempo no banco.
2. **Estimativa.** A média do contraste em cada uma das quatro células (dois fins de semana,
   dois grupos), e a média simples das quatro. Metade dos itens começou em cada ferramenta, e
   por isso uma ajuda da segunda vez que seja igual nos dois sentidos se cancela. O resultado
   volta à escala do tempo como razão, sistema sobre banco.
3. **Intervalo.** De 95%, t, com a variância de dentro das células e *n* menos o número de
   células como graus de liberdade.
4. **Item sem preço** entra com o tempo até a desistência. Item que não foi feito nas duas
   ferramentas sai da conta, e o texto diz quantos e por quê.
5. **Lembrança.** Relatam-se, sem teste, a razão de cada dia em separado e quanto o segundo dia
   foi mais rápido em cada ferramenta. **Se a razão do sábado e a do domingo ficarem em lados
   opostos de 1, a razão conjunta não é apresentada como resumo**, só as duas separadas.
6. **Veredito.** Nenhum. O R3 é decidido só pela sessão (C32). Esta medida diz se o efeito se
   repete com itens novos. A margem do R3 aparece ao lado, como referência.
7. **Número fixo.** Dois fins de semana, seja qual for o resultado do primeiro. Se só um
   acontecer, relata-se um.
8. **Resultado, nos mesmos itens:** preços aceitos, itens com três ou mais, itens sem preço
   comparável e a razão entre os valores estimados, com o mesmo método nas duas ferramentas. Só
   descrição.

> **Emenda de 30/12, antes do primeiro item da sessão do R3.** A revisão independente do código da
> análise achou duas lacunas na regra, e o autor as fechou:
>
> - **Ponto 8.** A razão entre os valores estimados é a média geométrica das razões de cada item. É a
>   mesma conta do tempo, e um item caro não decide sozinho. Ela não diz quanto muda o total do
>   processo. As alternativas eram a razão entre as somas, em que um ou dois itens mandam, e as duas
>   lado a lado.
> - **Ponto 5.** Além do sábado e do domingo dos dois fins de semana juntos, o relatório mostra os
>   quatro dias em separado, sem teste. A regra dos lados opostos de 1 não muda e continua olhando os
>   dias juntos. Sem isso, um domingo destoante poderia ficar escondido na soma.
>
> **Sorteio com dois processos.** Quando o segundo processo completa os 20 itens, os grupos A e B são
> sorteados dentro de cada processo, para que os dois grupos tenham itens de ambos. O segundo fim de
> semana não repete processo do primeiro.

### No dia a dia

Ela usa o sistema se quiser, sem relógio, e o que travar é anotado. O documento oficial continua
sendo o do banco de preços.

### O processo de dezembro

O processo de cerca de 32 itens que ela faz agora no banco entra no sistema depois da sessão do
R3. Serve para testar a importação real e comparar o resultado (ponto 8), e não o tempo.

> **Revisto no mesmo dia, antes da sessão:** ele vira o treino da servidora, antes da sessão, e
> sai da comparação de resultado. Ver [[2026-12-29-treino-antes-da-sessao]].

## Consequência

- A C40, a média geométrica do tempo corrido no campo, sai. A C19 fica só com a sessão.
- A C50 e o uso do Mac no horário de trabalho dela (A8) deixam de segurar janeiro.
- A versão fica congelada até o fim do segundo fim de semana (C47).
- O texto muda na metodologia e nos limites, e passa a dizer que nada foi medido na rotina.
- A página do cronômetro para os grupos sorteados e a análise foram escritas em 30/12.

## Critério de revisão

- Pedido da orientação em 12/01, antes do primeiro fim de semana.
- Se ela não puder ceder os dois fins de semana, vale o ponto 7.
