---
tipo: decisão
data: 2026-12-22
status: aceita
tags: [decisão-relevante, avaliação, r3, c19, c40, campo, tempo-de-tarefa, média-geométrica]
---

# O teste de campo resume o tempo pela média geométrica, só para descrever (C40)

## Contexto

O protocolo de 08/12 relata o teste de campo de janeiro ponto a ponto. Para
cada cotação, relata o tempo corrido por item, sem resumo e sem teste de
aceitação. Ver [[2026-12-08-protocolo-do-teste-de-tempo]].

Na reunião de 22/12, o autor apresentou à orientação um resumo dos tempos do
campo pela média geométrica. O motivo é que interrupção estica processo
pequeno: a demanda que chega no meio faz um processo curto durar semanas. Nos
processos que a servidora já mandou, dois de tamanho parecido, com cerca de 200
itens cada, levaram um menos de uma semana e o outro quase três. A orientação
concordou com a direção. O autor confirmou a escolha no mesmo dia, pela
ferramenta de perguntas.

A decisão é relevante porque muda o que se relata da medição do esforço.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Só os pontos, como no protocolo de 08/12 | Nenhum resumo esconde a variação; nada a justificar | Não há como comparar as duas condições sem ler ponto a ponto; o texto não bateria com o que foi apresentado à orientação |
| B. Média geométrica do tempo por item em cada condição, a razão entre as duas e os pontos ao lado | Usa todos os processos; pesa menos o processo que a interrupção esticou; é o mesmo estimador da sessão (C32), na mesma escala relativa | Supõe que o tempo cresce na proporção do número de itens; com 5 a 10 cotações, o resumo continua frágil |
| C. Média aritmética | É a mais conhecida | Um processo de três semanas domina o resultado |
| D. Mediana | É resistente ao extremo | Com 2 a 5 processos por condição, é um único ponto, ou a média de dois |

## Decisão

**Escolhida:** B. Para cada condição, a média geométrica do tempo corrido por
item. O tempo por item é o tempo corrido da cotação dividido pelo número de
itens. O resumo inclui a razão entre as duas médias, com o sistema sobre o
banco de preços, e fica ao lado dos pontos de cada cotação. Não há limiar nem
teste: o campo só descreve, e o R3 continua decidido pela sessão.

## Justificativa

- **O tempo é assimétrico e a comparação é relativa.** O R3 fala em "reduzir o
  tempo", e a sessão já usa a razão das médias geométricas (C32). Usar o mesmo
  estimador no campo deixa as duas medições na mesma escala, e o leitor não
  precisa de duas leituras. O texto não afirma que o tempo é lognormal: a fonte
  lida inteira diz que isso é incomum em tempos e durações (Motulsky, Head e
  Clarke, 2025, fichado em `TCC/papers/motulsky-2025-dados-lognormais.md`).
- **A média geométrica pesa menos o extremo do que a aritmética**, e por isso o
  processo esticado pela interrupção move o resumo menos. Ela não remove o
  efeito da interrupção. O relógio não para, e isso fica declarado.
- **O tempo por item** deixa comparáveis cotações de tamanhos diferentes. A
  suposição de proporcionalidade é declarada como limitação.
- **Os pontos ficam visíveis.** Com tão poucas cotações, quem lê precisa ver
  cada uma.

## Consequência

- O protocolo de 08/12 ganha o resumo na parte "o que se relata". O resto
  fica como está: a condição alterna por processo inteiro, só a primeira é
  sorteada, e o relógio não pausa.
- A metodologia do texto ganha uma frase sobre o resumo do campo, junto da
  descrição do teste de campo.
- A conta sai das datas que o sistema vai registrar (RF28) ou, sem elas, da
  datação do banco de preços e das mensagens da servidora. Nenhum passo é feito
  à mão.

## Critério de revisão

- Se o banco de preços exportar a hora de cada preço incluído (critério de
  revisão da C19), o campo passa a medir tempo ativo por item. O estimador
  continua sendo a média geométrica.
- Se uma condição ficar com menos de dois processos, só os pontos são
  relatados.

## Backlinks

- [[2026-12-08-protocolo-do-teste-de-tempo]]
- [[2026-12-14-limiar-do-r3]]
- [[../sessões/2026-12-22]]
