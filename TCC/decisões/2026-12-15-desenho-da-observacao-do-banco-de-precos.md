---
tipo: decisão
data: 2026-12-15
status: aceita pelo autor; vai à orientação em 22/12, porque diz como se confere o corte em dez do R1 e o nível de referência do R2
tags: [decisão-relevante, avaliação, c6, c33, observação-de-uso, r1, r2, r3, caso-único]
---

# A observação do banco de preços acontece na sessão do R3, sem tocar no que é cronometrado

## Contexto

A C6 pedia um roteiro para observar a servidora usando o banco de preços. A
observação confere duas premissas da avaliação que vieram de relato, e não de
medição:

- o corte em dez do R1, isto é, quantos candidatos ela examina antes de parar;
- o nível de referência de ruído do R2, $\sigma = 0,25$, isto é, quão perto do
  preço escolhido fica a ideia de preço que ela tem antes de buscar.

Ela também responde ao que falta saber sobre a busca por palavra do banco, que
a C31 simula.

Desde a C19 ([[2026-12-08-protocolo-do-teste-de-tempo]]), a observação e a
sessão do R3 acontecem no mesmo fim de semana de janeiro. A sessão cronometra
de 30 a 40 itens, sorteados entre "com o sistema" e "como hoje". O limiar foi
fixado em 14/12 ([[2026-12-14-limiar-do-r3]]), e a regra diz que nada muda
depois de cronometrado o primeiro item.

O problema é aproveitar os itens "como hoje", que já são uso observado do banco,
sem alterar o tempo. O roteiro de 14/12, com a relação do que ela já respondeu e
do que está aberto, está em `TCC/requisitos/`, que não é versionado.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Silêncio nos itens "como hoje", perguntas gerais só no fim | Não toca no cronometrado; o instrumento fica igual nas duas condições | Não registra o motivo de cada descarte; não mede o erro do palpite |
| A + palpites em itens já cotados, fora do relógio (B1) | Mede o erro do palpite na mesma régua do R2, em cerca de 25 min | Ela conhece essas cotações, então o erro medido é um limite inferior |
| A + palpites em itens novos, com busca e escolha (B2) | Mais fiel ao "preço que ela acaba escolhendo"; rende a narração dos descartes | De 2 a 3 h a mais para ela; exige itens novos fora do R3 e do conjunto de avaliação |
| Pedir o palpite dentro dos itens cronometrados | Uma coleta só | Acrescenta um passo à conta do tempo e muda a definição de início e fim da C19 |
| Pensar em voz alta nos itens "como hoje" | Motivo de cada descarte, na hora | Alonga a tarefa só numa condição e empurra a razão do R3 para o lado do sistema |
| Perguntar depois de cada item | Memória fresca | Muda o ritmo; a pergunta sobre o descarte sugere que havia razão |

## Decisão

**Escolhida:** A mais B1, decidida pelo autor em 15/12/2026. Em detalhe:

1. **Durante os itens cronometrados**, nas duas condições, ela trabalha em
   silêncio. O autor anota, sem perguntar, o que a tela mostra nos itens "como
   hoje": os termos que ela digita, os filtros, quantas páginas ela percorre e
   onde para. As anotações ficam entre um item e outro, com o relógio parado.
2. **O corte em dez é relatado também nos itens "com o sistema"**, a partir da
   contagem de candidatos examinados que a página do cronômetro já registra.
   São os únicos itens em que a lista vem ordenada. Entra como descrição, sem
   critério.
3. **Depois do último item cronometrado**, e sem o banco aberto, ela dá o preço
   que espera para cerca de 20 itens já cotados do conjunto de avaliação. O erro
   é o logaritmo da razão entre o palpite e a média geométrica dos preços que
   ela escolheu, a mesma construção da âncora do R2. O viés e o desvio-padrão
   são relatados separados. Os itens saem de um sorteio com semente gravada,
   decidido pelo autor também em 15/12: entre os 231 itens do conjunto de
   avaliação, estratificado por relatório, sem os 7 itens que ela julgou em
   06/12. São 20 itens, repartidos entre os relatórios em proporção aos
   elegíveis de cada um. A semente, 263795206, foi sorteada e gravada aqui antes
   de qualquer sorteio de itens.
4. **Em seguida vêm algumas buscas de teste no banco**, que ela digita enquanto o
   autor anota (todas as palavras ou qualquer uma, acento, palavra contida,
   ordem do resultado), e perguntas gerais sobre a rotina, sem referência a item
   específico.
5. **Áudio só nas perguntas do fim**, com o consentimento dela e desligado nas
   pausas. A tela não é gravada.

## Justificativa

- **Falar em voz alta alonga a tarefa.** Numa meta-análise de 29 estudos de teste
  de usabilidade, o tempo de tarefa foi maior com fala concorrente, com Hedges'
  g = −0,43 e IC de 95% de −0,64 a −0,21, sem mudar o sucesso das tarefas
  (Hertzum, 2024, lida na íntegra; metadados ainda não conferidos no editor).
  Pedido numa só condição, isso alongaria só os itens "como hoje" e favoreceria
  o sistema. A transferência de estudos de usabilidade de site para a cotação de
  preço é inferência.
- **Perguntar sobre um item depois que ele acabou rende pouco.** Sem gravação de
  tela não há pista para a memória, e em 06/12 ela não lembrava as próprias
  respostas que queria rever. Por isso as perguntas do fim são sobre o que ela
  faz em geral.
- **O corte em dez se confere na lista ordenada.** Ele é a profundidade da lista
  que o sistema mostra. No banco, a lista não tem ordem, e o que ela lê ali
  mostra outra coisa.
- **B1 é a forma mais barata de medir o erro do palpite.** Com 20 itens, o
  desvio-padrão do logaritmo da razão sai com erro relativo de cerca de 16%
  (aproximação normal, $1/\sqrt{2(n-1)}$). Isso distingue 0,25 de 0,10 ou de
  0,50, mas não de 0,30. B2 daria a narração dos descartes, que desde a precisão
  julgada às cegas (C23) deixou de ser condição do R1 e passou a desejável.
- **Áudio só no fim.** Nos itens, que são em silêncio, ele não rende nada. Nas
  perguntas, evita perder resposta. Em 06/12 a gravação captou dados pessoais
  numa pausa.

## Consequência

- **O critério do R2 não muda com o valor observado.** Ele foi pré-registrado, e
  a C24 o manteve. O desvio medido é relatado ao lado da grade de ruído, e o
  texto diz em que ponto da grade a servidora está. Trocar o nível de referência
  depois de ver o R2 seria escolher a régua olhando o resultado.
- **Se o palpite ficar sistematicamente acima do preço escolhido**, o ruído do
  R2, que tem média zero no logaritmo, não descreve o erro dela, que seria viés
  mais ruído. Ela já disse que os preços do banco são negociados e baixos. Isso
  muda o que o texto pode dizer do R2 e é relatado como limitação. Por enquanto
  é hipótese.
- **Os 20 itens de B1 saem do conjunto de avaliação**, mas não dos itens da
  sessão do R3 nem dos que ela julgou em 06/12.
- **Antes de janeiro, o autor envia à servidora duas perguntas:**
  - se o banco guarda e exporta a hora de cada preço incluído, que é o critério
    de revisão da C19;
  - a lista de 30 a 40 itens de processos encerrados mais antigos, sem preços,
    separados por processo, com o nome do item e a descrição completa como
    aparecem no banco. Assim a consulta do sistema no R3 é montada como a do
    R1 (C22). Decidido pelo autor em 15/12.
  Sem a lista não há sorteio, e o sorteio precisa de semente gravada antes da
  sessão.
- **O texto do TCC I** ganha a observação na metodologia, no lugar da pendência
  da C6, e uma frase no critério do R1 sobre onde se confere o corte em dez.

## Critério de revisão

- **Se o banco guardar e exportar a hora de cada preço**, a C19 é reaberta: o
  campo passa a medir o tempo ativo, e a observação pode virar sessão própria,
  sem cronômetro, com fala em voz alta.
- **Se a servidora não tiver processos encerrados com itens suficientes**, vale o
  critério de revisão da C19: a sessão usa itens de uma demanda real ainda não
  cotada.
- **Se a sessão passar de um dia**, B1 pode ir para outro dia, sempre depois dos
  itens cronometrados, nunca antes, para não aquecer a condição "como hoje".

## Backlinks

- [[2026-12-08-protocolo-do-teste-de-tempo]]
- [[2026-12-14-limiar-do-r3]]
- [[2026-12-08-busca-exata-como-linha-de-base]]
