---
tipo: decisão
data: 2026-12-22
status: aceita pelo autor, com a ordem dos blocos fechada em 23/12 (C43); a apresentar à orientação em 12/01/2027
tags: [decisão-relevante, avaliação, r3, c42, c34, intervalo, bloco, amostra, sorteio]
---

# O R3 usa o intervalo t, blocos de três itens e uma amostra de 40 (C42 e C34)

## Contexto

Ao simular outras margens para a C41, em 22/12, apareceram dois problemas no
que estava decidido para o R3:

- o intervalo de 95% por reamostragem, escolhido em 14/12, cobre de 91% a 94%
  no desenho verdadeiro da sessão, com dois relatórios;
- os blocos de cinco itens, do protocolo de 08/12, deixam qualquer intervalo
  frágil: se itens seguidos demorarem de modo parecido, a cobertura cai para
  81% a 92%.

A medição e a literatura estão em `docs/pesquisas/intervalo-do-r3.md`. Faltava
também o tamanho da amostra, entre 30 e 40, que o sorteio dos itens esperava
desde 16/12.

Nenhum item foi cronometrado até esta decisão.

## Opções consideradas

| Pergunta | Opções | Escolhida |
|---|---|---|
| Intervalo | t sobre o logaritmo do tempo, com a inversão do teste de aleatorização como sensibilidade (recomendada); só o t; manter a reamostragem e declarar a cobertura | Só o t |
| Tamanho do bloco | dois itens (recomendado); três; cinco | Três |
| Amostra | 40 itens (recomendado); 35; 30 | 40 |
| Divisão entre os relatórios | proporcional aos elegíveis, por maiores restos (recomendada); metade de cada | Proporcional |

## Decisão

Decidido pelo autor em 22/12, pela ferramenta de perguntas.

- **Intervalo.** O contraste continua sendo a razão das médias geométricas do
  tempo por item. O intervalo passa a ser o t sobre o logaritmo do tempo:
  - a célula é um relatório numa condição;
  - a variância é a de dentro das células, conjunta, com graus de liberdade
    iguais ao número de itens menos o de células;
  - o intervalo é calculado no logaritmo e convertido de volta para a razão.
- **Sem análise de sensibilidade por ora.** O autor preferiu a conta simples.
  Se o t se mostrar insuficiente, uma segunda análise pode entrar depois. Nesse
  caso, o texto a declara como acrescentada depois da coleta, se for depois
  dela.
- **Bloco:** no máximo três itens seguidos da mesma condição.
- **Amostra:** 40 itens, divididos entre os relatórios em proporção aos itens
  elegíveis (69, 51 e 1), pelo método dos maiores restos, o mesmo do sorteio do
  palpite. Dá 23, 17 e nenhum.
- **Semente do sorteio dos itens:** 999521271, tirada do gerador aleatório do
  sistema operacional em 22/12, antes de qualquer sorteio.

O que não muda: a margem (C41), a regra de três desfechos, o "sem preço"
dentro da conta e a pausa a cada dois pares de blocos.

## Justificativa

- **O t cobre o que diz.** Na simulação, ele cobre de 94% a 96%. Combina com a
  média geométrica, que já é uma média de logaritmos, tem fonte lida e se
  explica em poucas linhas na banca.
- **Blocos de três ficam no meio do caminho.** Com a semelhança entre itens
  vizinhos variando de 0,2 a 0,6, a cobertura do t fica em 92% a 93%, contra
  81% a 92% com blocos de cinco. A medição da noite de 22/12, com a ordem dos
  blocos que o protocolo manda, dá 90% a 93%, e é ela que o texto cita. Blocos
  de dois chegariam a 93% a 95%, com mais trocas de ferramenta.
- **Quarenta itens** compram de volta parte do poder que o t custa. Para uma
  redução verdadeira de 50%, o R3 sai aceito em 82% das vezes com σ de 0,5 e em
  45% com σ de 0,8.

## Consequência

- **A sessão tem 14 blocos em 7 pares**, com até 13 trocas de ferramenta, e
  pausa depois do segundo, do quarto e do sexto par. A pergunta feita ao autor
  dizia cerca de 11 trocas; o número certo é até 13, e ele foi avisado no mesmo
  dia.
- **O código muda em três pontos:** a análise da sessão, o tamanho do bloco no
  gerador da página e o comando novo que sorteia os itens. O ticket está nos
  artefatos do Traycer.
- **O texto do R3 na metodologia muda:** o intervalo, o bloco e o tamanho da
  amostra.
- **A limitação do bloco fica declarada:** se itens vizinhos demorarem de modo
  parecido, o intervalo ainda cobre um pouco menos do que diz.
- A tabela de poder da decisão de 14/12 deixa de valer. Vale a da nota de
  pesquisa, com o desenho verdadeiro.

## Correção na noite de 22/12: o bloco tem três, a sequência chega a seis

A revisão independente do código mostrou que a frase "no máximo três itens
seguidos da mesma condição", na seção "Decisão", não descreve o que o protocolo
faz. O bloco tem até três itens. Os blocos andam aos pares, com uma moeda por
par, como o protocolo de 08/12 manda, e dois pares vizinhos podem se emendar em
até seis itens da mesma condição.

As duas regras não cabem juntas: ou uma moeda por par, ou no máximo três
seguidos. A escolha é do autor e está aberta como C43. Até ela fechar, o gerador
da página segue com uma moeda por par, e a outra ordem fica pronta como opção. A
medição está na seção 3.1 da nota de pesquisa. Nada disso muda o sorteio dos 40
itens nem a conta do intervalo.

## A ordem dos blocos, fechada em 23/12 (C43)

O autor escolheu **uma moeda só para a sessão inteira**, pela ferramenta de
perguntas, antes de qualquer item cronometrado. Os blocos se alternam sempre, e
nunca há mais de três itens seguidos da mesma condição, que era o que a decisão de
22/12 pedia. Se itens vizinhos demorarem de modo parecido, o intervalo de 95%
cobre de 93% a 95%, contra 90% a 93% com uma moeda por par.

O custo é a servidora trocar de ferramenta mais vezes, 13 no plano sorteado contra
11, e a ordem dos pares deixar de ser sorteada um a um. O protocolo de 08/12 muda
neste ponto, e o texto do trabalho passa a descrever a regra nova. O gerador da
página já usa a moeda única como padrão. A outra ordem continua disponível, e só
serve para reproduzir a comparação.

## O que a própria fonte recomenda e esta decisão não segue

A revisão do texto apontou que Motulsky, a fonte do intervalo, recomenda usar de
rotina a variante de Welch, com uma variância para cada condição (p. 19). A
decisão do autor foi só o t comum. Na simulação, os dois cobriram na mesma
proporção em todos os cenários, porque as condições dividem os itens quase ao
meio, que é o caso em que a fonte diz que a escolha pesa menos. O texto declara a
recomendação e o motivo.

## Critério de revisão

- O ensaio mostrar que trocar de ferramenta a cada três itens atrapalha a
  sessão. A mudança só vale antes do primeiro item cronometrado.
- Depois desse item, nada desta nota muda. O que entrar depois é adicional e é
  declarado assim.

## Backlinks

- [[2026-12-14-limiar-do-r3]]
- [[2026-12-08-protocolo-do-teste-de-tempo]]
- [[2026-12-16-itens-da-sessao-do-r3]]
- `docs/pesquisas/intervalo-do-r3.md`
