---
tipo: decisão
data: 2026-12-05
status: aceita
tags: [decisão-relevante, avaliação, r1, c26, c11, precisão-julgada]
---

# Na precisão julgada, empate ou perda refutam o R1

## Contexto

O C11 fixou, em 24/11, que um empate ou uma perda do finalista contra o BM25
não refutam o R1, por causa do viés do gabarito a favor da busca por palavra
([[2026-11-24-limiares-de-aceitacao-r1-r2]]). Em 05/12, o R1 passou a ser
decidido pela P\@10 julgada às cegas
([[2026-12-05-r1-por-precisao-julgada]]), e o julgamento tira esse viés do
instrumento: quem decide se um preço serve é o julgador, e não o gabarito
montado por quem buscou por palavra. Ficou aberto se a cláusula ainda vale. A
resposta muda como o resultado do R1 é lido, então foi ao autor. Precisava
estar decidida antes de abrir a chave do *pool*, e foi decidida antes de
qualquer julgamento.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. A cláusula cai para o R1 que decide e fica só para o Recall\@10 diagnóstico | O motivo da cláusula era um viés que o julgamento remove. O teste passa a poder dizer "não" | Um resultado negativo passa a contar contra o sistema |
| B. A cláusula vale também para a P\@10 julgada | Protege do julgador, que é o autor e não a fonte de domínio | Protege o resultado de um viés que não está mais no instrumento. O R1 deixaria de poder ser refutado |
| C. Decidir depois de ver a concordância com a servidora | Usa mais informação | Deixa a regra de leitura depender de dados já vistos |

## Decisão

**Escolhida: A.** Decidida pelo autor em 05/12, antes de qualquer julgamento do
*pool* de medição.

A leitura do contraste em P\@10 passa a ter três desfechos:

- **R1 aceito**, se o limite inferior do intervalo de 95% da diferença pareada
  passar de 0,05;
- **R1 refutado**, se houver empate, isto é, o intervalo de 90% inteiro dentro
  de ±0,08, ou perda, isto é, o intervalo de 95% inteiro abaixo de zero. O
  cálculo da precisão julgada já relata as duas coisas: o desfecho e a direção
  do intervalo;
- **inconclusivo**, em qualquer outro caso.

O aceite é conferido primeiro, como já faz o código. Com 139 itens e o
desvio-padrão de 0,34 da auditoria, aceite e empate não cabem juntos: o limite
superior do intervalo de 90% teria de ficar a menos de 0,03 do limite inferior
do de 95%, e a distância entre os dois é de cerca de 0,10.

No Recall\@10 diagnóstico, a cláusula continua: empate ou perda não refutam,
porque ali o gabarito ainda favorece a busca por palavra.

## Justificativa

- A cláusula existia por causa do viés do gabarito. O julgamento cego sobre a
  união dos dez primeiros dos dois métodos tira esse viés: os dois métodos
  contribuem para o conjunto julgado, e cada posição dos dez primeiros tem
  julgamento, direto ou pela amostra do grupo empatado na fronteira.
- Manter a cláusula tornaria o R1 impossível de refutar, o que esvazia o teste.
- O julgador ser o autor é uma limitação real, mas ela é tratada pela cegueira
  e pela concordância com a servidora, e não por uma regra que protege o
  resultado.
- Decidir agora, antes de qualquer julgamento, impede escolher a leitura pelo
  resultado.

## Consequência

- O texto do TCC I perde a pendência da C26 e diz os três desfechos.
- A chave do *pool* pode ser aberta depois do último julgamento dos dois
  julgadores. Esta era a última decisão que precisava vir antes dela.
- Afeta a avaliação, então vai à orientação na reunião seguinte, como
  informação. O autor decidiu sem esperar por ela, para não travar o trabalho.

## Critério de revisão

- Antes de abrir a chave: se a concordância com a servidora sair muito baixa,
  isso entra como limitação escrita. A regra de leitura não muda.
- Depois de abrir a chave: nada muda.

## Backlinks

- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[2026-12-05-r1-por-precisao-julgada]]
- [[2026-12-05-relato-da-concordancia]]
