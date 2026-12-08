---
tipo: pesquisa
titulo: "Como medir o esforço da pesquisa de preços com uma única usuária: tempo corrido de poucas cotações ou tempo de decisão por item (C19)"
status: decidida pelo autor em 08/12 (opção C, com ajustes dele); vai à orientação em 22/12, por mudar o que é medido (C19 do backlog)
criado: 2026-12-08
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - texto/tcc1/secoes/05-resultados-esperados.tex
  - texto/tcc1/secoes/03-metodologia.tex
tags: [pesquisa, avaliação, r3, r4, c19, c6, esforço, caso-único, interrupção]
---

# Como medir o esforço da pesquisa de preços com uma única usuária

> **Como ler.** O que vem das fontes está marcado \[n]; o que é inferência minha está marcado \[Inf.]. As fontes citadas foram lidas na íntegra. As que apareceram na busca e não foram lidas estão listadas no fim, sem uso no argumento. A decisão é do autor e, por mudar o que é medido, vai também à orientação.

## 1. Contexto

Na reunião de 01/12, o autor descreveu o teste com a servidora como cerca de cinco processos em janeiro, cronometrando o início e o fim do levantamento de preços, antes e depois do sistema. Em 06/12, ele detalhou a direção:

- entre cinco e dez cotações;
- início e fim marcados pela mensagem dela no WhatsApp ou pelas datas que o banco de preços registra sozinho;
- sem pausar o relógio a cada interrupção, porque pausar e retomar pesaria demais na rotina dela.

A Tabela 8 do TCC I diz outra coisa. O R3 é "o tempo de decisão por item cai em relação ao processo atual", verificado por "cronometragem pareada sobre os mesmos itens, com e sem o sistema, contando o número de candidatos examinados até a escolha". O texto justifica a contagem de candidatos porque ela "é menos sensível a interrupção do que o relógio". A metodologia pede ainda uma linha de base de esforço medida antes de a servidora usar o sistema.

O ponto que a C19 deixou aberto: o tempo corrido mede também as interrupções, e com poucas cotações a diferença entre antes e depois pode refletir o número de interrupções, e não o sistema.

## 2. Pergunta central

Com uma única usuária e poucas cotações, que medida de esforço permite atribuir ao sistema uma diferença de tempo, e qual o papel do teste de janeiro?

## 3. O que já se sabe do caso

Do relato da entrevista de 06/09, com números declarados por ela como estimativa:

- cotação de 100 itens, com atenção dedicada, leva cerca de 2 dias; de 150 itens, cerca de 1 semana;
- na rotina real, a cotação tem "pelo menos 1 semana só de espera", e "mais espera do que trabalho";
- ela conduz cerca de 10 contratações por semana, com 2 a 3 processos parados ao mesmo tempo;
- o banco de preços comercial registra sozinho o início e o fim da composição da cotação.

\[Inf.] Com 2 a 3 processos abertos ao mesmo tempo, o tempo entre o início e o fim de uma cotação inclui trabalho em outros processos. A quantidade desse trabalho depende da semana, e não do sistema.

## 4. O que as fontes dizem

**Interrupção aumenta o tempo da tarefa, mesmo descontado o tempo da interrupção.** A medida usual do custo de uma interrupção é o atraso para retomar a tarefa. Interrupções mais longas produzem atrasos maiores \[3]. Num experimento com trabalhadores no próprio ambiente deles, as trocas de tarefa aconteciam a cada cinco minutos. Quem se interrompia mais era bem mais lento, mesmo depois de descontado o tempo fora da tarefa \[3]. Em observação de trabalho de escritório, as trocas entre esferas de trabalho aconteciam a cada 11 minutos, em média \[3].

\[Inf.] Num desenho antes e depois com poucas cotações, uma semana com mais interrupções pode produzir sozinha a diferença que se atribuiria ao sistema.

**Início e fim são uma medida grossa.** Na medição do tempo de tarefa em computador, a diferença entre o início e o fim do trabalho é menos precisa que medidas finas, como o registro de cada ação \[1]. Com o registro de cada tecla, um modelo estatístico separa o tempo engajado das pausas, mesmo em tarefas espalhadas por vários dias \[1]. Quando as pessoas estimam depois o tempo que gastaram, superestimam em 78% dos casos, com mediana de 1,45 hora declarada para cada hora real. Elas mesmas acreditam que estimam bem \[1].

\[Inf.] As marcações por mensagem de WhatsApp não são estimativa retrospectiva, porque marcam o instante. Mas elas só dão o início e o fim, e não separam o trabalho das pausas.

**Desenho de caso único.** Um antes e depois com uma pessoa é o desenho AB. Ele é fraco para estabelecer causa, porque a mudança pode vir de maturação, experiência, aprendizado ou prática. Recomenda-se ao menos cinco pontos por fase \[2]. As formas de fortalecer são duas:

- **replicar a comparação**, por reversão das fases ou entre participantes \[2];
- **sortear**, seja a ordem das condições em cada ponto de medida, seja o momento em que a intervenção começa \[2].

No desenho de tratamentos alternados, as condições se revezam em pontos próximos, o que controla a história e a maturação. O custo é o risco de uma condição contaminar a outra \[2]. A ameaça mais importante nos estudos de caso único é a maturação \[2].

**Experimento controlado contra observação.** O experimento controla as interrupções para isolar o efeito, ao custo da validade ecológica. A observação tem validade ecológica, mas não isola o efeito \[3]. As duas são complementares \[3].

## 5. Opções

### A. Tempo corrido de 5 a 10 cotações, antes e depois (direção de 06/12)

- **Prós:** quase nenhum peso na rotina dela; mede a cotação real, com validade ecológica \[3]; o banco já registra início e fim.
- **Contras:**
  - mede espera e trabalho em outros processos junto com o trabalho da cotação (seção 3);
  - é um desenho AB com o mínimo de pontos por fase, fraco contra história e maturação \[2];
  - cotações diferentes têm tamanhos e materiais diferentes, e o próprio relato tem a inconsistência entre 100 itens em 2 dias e 150 em uma semana;
  - não mede o que a Tabela 8 chama de R3, o tempo de decisão por item.
- **Custo:** baixo para ela; a fase "antes" precisa acontecer antes de ela usar o sistema, ou seja, em dezembro ou no começo de janeiro.

### B. R3 como está na Tabela 8: sessão, mesmos itens com e sem o sistema

- **Prós:** mede o tempo de decisão por item, numa sessão sem outras demandas; conta os candidatos examinados, que o texto já justificou como menos sensível a interrupção.
- **Contras:** decidir o mesmo item duas vezes cria efeito de ordem, porque na segunda vez ela já sabe o que procura \[Inf.]; validade ecológica menor \[3].
- **Custo:** uma sessão observada, de cerca de uma hora.

### C. R3 em sessão, com itens sorteados entre as condições, e o teste de janeiro como complemento de campo com a condição sorteada por cotação (recomendada)

- **R3, o resultado que decide:**
  - medido numa sessão observada;
  - os itens vêm de processos já encerrados, em listas menores, e são sorteados meio a meio entre "com o sistema" e "como hoje", dentro de cada processo. Cada item é decidido uma vez só (autor, 08/12);
  - a ordem das condições se alterna em blocos sorteados \[2];
  - mede-se, por item, o tempo de decisão e o número de candidatos examinados;
  - **o instrumento é o mesmo nas duas condições:** uma página de cronômetro que o autor opera, sentado ao lado dela, como na sessão de 06/12. Ele inicia o item, toca uma vez a cada candidato que ela abre e encerra quando ela decide. No sistema, o registro de cada decisão de triagem serve só de conferência. Instrumentos diferentes por condição poriam a diferença na medida, e não no sistema \[Inf.];
  - a sessão acontece fora do local de trabalho, num fim de semana na casa do autor. Ela já entrou no banco de preços de fora da prefeitura e pesquisa no notebook dela; o autor controla a página do cronômetro no Mac dele, ao lado, e não há gravação de tela (autor, 08/12).
- **O teste de janeiro, descritivo:**
  - mantém a direção do autor: tempo corrido marcado pelo registro do banco ou pela mensagem dela, sem pausar o relógio;
  - no lugar de "antes e depois", a condição alterna por processo inteiro, um no banco de preços e o seguinte no sistema, com só o primeiro sorteado, o que controla história e maturação melhor que o AB \[2]. A primeira versão sorteava a ordem dentro de cada par; o autor simplificou em 08/12, para não ter de avisá-la a cada par;
  - relata-se o tempo por item, o número de itens e o tipo de material de cada cotação;
  - não decide o R3. É declarado como observação em campo \[3], e não como teste de aceitação.
- **Prós:**
  - o R3 mede o que a Tabela 8 diz, sem o efeito de repetir o item;
  - o campo ganha um desenho mais forte que o AB, sem custo a mais para ela;
  - deixa de existir a fase "antes" em dezembro, que cairia no fim de ano.
- **Contras:**
  - duas medições em vez de uma;
  - cotação sorteada para "como hoje" fica sem o apoio do sistema;
  - pode haver contaminação, porque ela aprende com o sistema e muda o jeito manual \[2]. Isso é declarado.
- **Custo:**
  - a página de cronômetro, pequena e com teste, gravando em `dados-dominio/`;
  - o registro de cada decisão de triagem com o instante, para a conferência; hoje há só início e encerramento da composição (RF28);
  - o limiar do R3 é fixado antes da sessão, como o C11 previu para R3 a R8;
  - a sessão fica para o início de janeiro, antes de ela usar o sistema no dia a dia, para que o "como hoje" não saia contaminado (autor, 08/12);
  - com 30 a 40 itens, a sessão passa da hora prevista na opção B. Pela estimativa dela de 06/09, pode ocupar boa parte de um dia, e por isso o autor a marcou para um fim de semana.

## 6. Recomendação

> **Decidida em 08/12.** O autor escolheu C, com os itens tirados de processos já encerrados e a sessão num fim de semana na casa dele. O protocolo completo está na nota de decisão `TCC/decisões/2026-12-08-protocolo-do-teste-de-tempo.md`.

**C.** O motivo principal: com 2 a 3 processos abertos e mais espera do que trabalho, o tempo corrido de poucas cotações mede sobretudo a semana dela, e não o sistema. A Tabela 8 já tinha previsto isso ao escolher o tempo por item e a contagem de candidatos.

O teste de janeiro não se perde. Ele passa a ser a evidência de campo, com o sorteio por cotação no lugar do antes e depois, e deixa de carregar sozinho uma conclusão que ele não sustenta.

**O que mudaria a recomendação:**

- **Se o banco de preços registrar o instante de cada preço incluído, e ela puder exportar isso:** o campo passa a medir tempo ativo por item nas duas condições, como no registro por ações de \[1], e o teste de janeiro poderia decidir o R3 sozinho. É a primeira pergunta à servidora.
- **Se ela não puder ceder uma sessão de cerca de uma hora:** fica a opção A, com o R3 reescrito como descritivo e a limitação declarada junto do número.

## 7. Perguntas abertas

1. **À servidora:** o banco registra a hora de cada preço incluído, ou só o início e o fim? Dá para exportar? A parte sobre entrar de fora da prefeitura foi respondida em 08/12: dá, e ela já fez isso na casa do autor.
2. **À servidora:** quantas cotações ela espera fazer em janeiro, e de que tamanho?
3. ~~**Ao autor:** a sessão do R3 entra na mesma ida da observação de uso (C6) ou vem antes, em janeiro?~~ Respondida em 08/12: no início de janeiro.
4. **Fica fora desta nota:** o R4, a revisão do estudo técnico gerado, compara contra a linha de base que ela declarou (cerca de 1 hora) e depende da geração (A4).

## 8. Fontes

Lidas na íntegra, pelo Consensus:

1. HART, K.; WARREN, C. M.; EDWARDS, J. Time-on-task estimation for tasks lasting hours spread over multiple days. *PLoS ONE*, 2025. DOI: 10.1371/journal.pone.0330758.
2. LOBO, M. A.; MOEYAERT, M.; BARALDI CUNHA, A.; BABIK, I. Single-case design, analysis, and quality assessment for intervention research. 2017. DOI: 10.1097/npt.0000000000000187. O Consensus registra o periódico como "Neurology Report".
3. BRUMBY, D. P.; JANSSEN, C. P.; MARK, G. How do interruptions affect productivity? Capítulo 9 de livro da Apress, 2019. DOI: 10.1007/978-1-4842-4221-6_9.

Os metadados acima vêm do registro do Consensus e do cabeçalho do texto completo, e não foram conferidos na página do editor. O título do livro e o nome atual do periódico ficam para essa conferência, que é obrigatória antes de qualquer entrada em `refs.bib`.

Encontradas e não lidas, sem uso no argumento:

- Westbrook et al. (2010), sobre interrupção e tempo de tarefa em pronto-socorro, *BMJ Quality & Safety*;
- Eyrolle e Cellier (2000), sobre interrupção em estudo de campo e de laboratório, *Applied Ergonomics*;
- Pulido et al. (2017), revisão sistemática sobre a correção de durações de tarefa autodeclaradas;
- Kratochwill e Levin (2010), sobre sorteio em delineamentos de caso único, *Psychological Methods*.
