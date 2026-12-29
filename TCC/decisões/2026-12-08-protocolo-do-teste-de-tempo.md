---
tipo: decisão
data: 2026-12-08
status: aceita pelo autor; vai à orientação em 22/12, porque muda o que é medido
tags: [decisão-relevante, avaliação, r3, c19, esforço, caso-único, sessão, campo]
---

# O esforço é medido em duas partes: uma sessão que decide o R3 e um teste de campo que descreve

> **Revista em parte em 29/12:** a servidora treina no sistema antes da sessão, que deixa de vir
> antes de qualquer uso. Ver [[2026-12-29-treino-antes-da-sessao]].

## Contexto

A Tabela 8 do TCC I define o R3 como "o tempo de decisão por item cai em relação ao processo atual". Ele é verificado por cronometragem pareada sobre os mesmos itens, com e sem o sistema, contando os candidatos examinados. Na reunião de 01/12 e em 06/12, o autor descreveu outra coisa: de 5 a 10 cotações em janeiro, com o tempo corrido entre o início e o fim, antes e depois do sistema, sem pausar o relógio.

A pesquisa de 08/12 mostrou dois problemas no tempo corrido de poucas cotações:

- **Ele mede mais a semana do que o sistema.** A servidora toca 2 a 3 processos ao mesmo tempo, e a cotação tem "mais espera do que trabalho", pelo relato de 06/09. Interrupções aumentam o tempo da tarefa mesmo descontado o tempo fora dela.
- **O antes e depois com uma pessoa é o desenho mais fraco de caso único.** Ele não separa o sistema da maturação e do aprendizado.

Medir os mesmos itens duas vezes, como diz a Tabela 8, tem outro problema: na segunda vez ela já sabe o que procura.

A pesquisa está em `docs/pesquisas/protocolo-do-teste-de-tempo.md`.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Tempo corrido de 5 a 10 cotações, antes e depois, como R3 | Quase nenhum peso na rotina dela; mede a cotação real | Mede espera e outros processos; desenho antes e depois com o mínimo de pontos; não mede o tempo por item |
| B. A Tabela 8 como está: os mesmos itens com e sem o sistema | Mede o tempo por item, sem interrupção | Efeito de ordem ao repetir o item; não usa o teste de janeiro |
| C. Sessão com itens sorteados entre as condições, que decide o R3, mais o teste de campo com a condição sorteada por cotação, que descreve | Mede o que a Tabela 8 diz, sem repetir item; o campo ganha um desenho mais forte que o antes e depois; dispensa a fase "antes" em dezembro | Duas medições; cotações sem o sistema em janeiro; possível contaminação de uma condição pela outra |

## Decisão

**Escolhida: C**, decidida pelo autor em 08/12. Três ajustes vieram dele:

- a sessão usa processos já encerrados, em listas menores, refeitos num fim de semana na casa dele;
- a servidora já entrou no banco de preços de fora da prefeitura, então a sessão não depende do computador do trabalho;
- no teste de campo, a condição alterna por processo inteiro, com só o primeiro sorteado.

### Parte 1: a sessão que decide o R3

- **Quando e onde.** Um fim de semana no início de janeiro, antes de ela usar o sistema no dia a dia. Na casa do autor, com o banco de preços aberto no navegador.
- **Itens.**
  - Vêm de processos já encerrados, em listas menores, somando de 30 a 40 itens.
  - Ficam de fora os três relatórios do conjunto de avaliação e os itens que ela julgou em 06/12.
  - Usam-se os processos mais antigos disponíveis, para que ela lembre menos dos preços.
  - **Revisto em 16/12:** os itens passam a sair da partição de medição dos relatórios do conjunto de avaliação, sem os itens julgados e sem os do palpite. Ver [[2026-12-16-itens-da-sessao-do-r3]].
- **Proibido durante a sessão:** duplicar a cotação antiga no banco de preços e consultar o relatório antigo.
- **Sorteio**, feito antes da sessão, com semente gravada:
  - dentro de cada processo, metade dos itens vai para "com o sistema" e metade para "como hoje";
  - os itens se agrupam em blocos de cerca de cinco, da mesma condição; **desde 22/12, de até três** ([[2026-12-22-intervalo-blocos-e-amostra-do-r3]]);
  - a ordem dos blocos é sorteada aos pares, um de cada condição em ordem sorteada, para que cansaço e aprendizado ao longo do dia caiam igualmente nas duas.
- **Definições**, iguais nas duas condições:
  - **início:** quando a especificação do item aparece para ela;
  - **candidato examinado:** cada resultado que ela abre para ver o detalhe, ou que marca ou desmarca;
  - **fim:** quando ela diz que já tem os preços que usaria para o item, ou que desiste do item, o que é registrado como "sem preço";
  - **pausa:** se ela parar, o tempo parado sai da conta. Quem opera o relógio é o autor, e não ela.
- **Instrumento.**
  - Uma página que o autor opera no Mac dele, sentado ao lado dela, no formato da página do julgamento cego. Para cada item, ela mostra a descrição do item demandado e em qual ferramenta pesquisar, o banco de preços ou o sistema.
  - Tem o cronômetro embutido, com início, candidato, pausa, volta, pronto e sem preço. No fim, exporta um arquivo para `dados-dominio/`.
  - O instrumento é o mesmo nas duas condições. Instrumentos diferentes poriam a diferença na medida, e não no sistema.
  - O registro de cada decisão de triagem no sistema serve de conferência.
  - Sem gravação de tela: ela pesquisa no notebook dela, e o autor só controla a página (ajuste do autor em 08/12).
- **Também se registra,** por item: quantos preços ela escolheu, e se chegou a três.
- **Duração.** Pela estimativa dela de 06/09, 100 itens em cerca de 2 dias de atenção dedicada, cada item leva alguns minutos, e 30 a 40 itens podem ocupar boa parte de um dia. Há intervalo a cada dois pares de blocos. Se ela cansar, o resto fica para o dia seguinte, sem partir um par ao meio.
- **Ensaio.** Antes do fim de semana, o autor faz três ou quatro itens sozinho, só para testar a página. Esses itens não entram na conta.
- **Análise.**
  - Por item, o tempo de decisão e o número de candidatos examinados.
  - O contraste entre as condições é a razão das médias geométricas do tempo, com intervalo por reamostragem de itens dentro de cada processo. Até 14/12 era a razão das medianas; a troca veio com o limiar ([[2026-12-14-limiar-do-r3]]). Desde 22/12, o intervalo é o t sobre o logaritmo do tempo, e não por reamostragem ([[2026-12-22-intervalo-blocos-e-amostra-do-r3]]).
  - Todos os pontos aparecem num gráfico.
- **Limiar.** Fixado em 14/12, antes da sessão, como o C11 previu para R3 a R8: o R3 é aceito se o intervalo de 95% da razão ficar inteiro abaixo de 0,80, pela mesma regra de três desfechos do R1 ([[2026-12-14-limiar-do-r3]]).

### Parte 2: o teste de campo em janeiro, que descreve

- **Quais cotações.** As cotações reais que chegarem em janeiro, de 5 a 10.
- **Alternância por processo.** Um processo inteiro no banco de preços, o seguinte inteiro no sistema, e assim por diante. Só a condição do primeiro é sorteada, na moeda. Nunca se troca de ferramenta no meio de um processo. O autor ajustou assim em 08/12, para não ter de avisá-la a cada par; a primeira versão sorteava a ordem dentro de cada par.
- **Tempo.** O tempo corrido, pela datação automática do banco de preços. Se faltar, vale a mensagem dela no WhatsApp ao começar e ao terminar. O relógio não para nas interrupções, como o autor pediu.
- **Por cotação, registra-se** o número de itens e o tipo de material.
- **O que se relata.** O tempo corrido por item de cada cotação, ponto a ponto, sem teste de aceitação, com as limitações declaradas junto do número.

## Justificativa

- **A sessão mede o que a Tabela 8 chama de R3**, o tempo de decisão por item, sem a semana dela no meio. A contagem de candidatos, que o texto já justificava por ser menos sensível a interrupção, fica.
- **Cada item decidido uma vez** evita o efeito de ordem. O sorteio dentro do processo espalha igualmente entre as condições a memória que ela tenha dos preços antigos.
- **O campo alternado por processo, com o primeiro sorteado,** controla a história e a maturação melhor que o antes e depois. Por ser descrição, ele não carrega uma conclusão que poucos pontos e o tempo corrido não sustentam.
- **A sessão antes do uso diário** evita que o "como hoje" saia contaminado pelo que ela aprender com o sistema.

## Consequência

- **Texto do TCC I.** Muda a linha do R3 na Tabela 8: "itens sorteados entre as condições" no lugar de "os mesmos itens". A metodologia ganha a sessão e o teste de campo. A pendência da linha de base de R3, que exigia coleta em dezembro, é substituída pelo sorteio.
- **Ferramental**, num ticket:
  - a página de cronômetro;
  - o registro do instante de cada decisão de triagem;
  - o sorteio com semente gravada.
- **Dependências.** A sessão precisa do índice definitivo, que depende de A2 e A7. O teste de campo precisa do sistema acessível a ela, que depende de A8.
- **Fica aberto:** o limiar do R3, fixado antes da sessão.
- **O R4,** a revisão do estudo técnico gerado, fica fora desta decisão e depende da geração (A4).

## Critério de revisão

- **Se o banco de preços registrar o instante de cada preço incluído, e ela puder exportar,** o campo passa a medir tempo ativo por item, e a sessão pode deixar de ser necessária.
- **Se não houver processos encerrados com itens suficientes fora do conjunto de avaliação,** a sessão usa itens de uma demanda real ainda não cotada.
- **Depois da sessão,** nada muda no que decide o R3.

## Adendo de 22/12: a orientação e o resumo do campo

O autor explicou à orientação, na reunião de 22/12, as duas partes da medição:
a sessão e o teste de campo. Ela não fez objeção. O teste de campo ganhou um
resumo descritivo, a média geométrica do tempo por item em cada condição e a
razão entre as duas, ao lado dos pontos. A decisão está em
[[2026-12-22-media-geometrica-no-teste-de-campo]] (C40). A fundamentação da
margem do R3 segue aberta na C41 (adendo de 22/12 em
[[2026-12-14-limiar-do-r3]]).

## Backlinks

- [[2026-11-24-limiares-de-aceitacao-r1-r2]]
- [[../sessões/2026-12-01]]
