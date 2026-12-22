---
tipo: pesquisa
titulo: "O intervalo do R3 cobre menos do que diz, e o tamanho do bloco pesa mais que o método (C42)"
status: concluída em 22/12; decidida pelo autor no mesmo dia (só o intervalo t, blocos de três, 40 itens)
criado: 2026-12-22
autor: Rafael Nobre de Souza
relacionado:
  - TCC/decisões/2026-12-22-intervalo-blocos-e-amostra-do-r3.md
  - TCC/decisões/2026-12-14-limiar-do-r3.md
  - TCC/decisões/2026-12-08-protocolo-do-teste-de-tempo.md
  - TCC/decisões/2026-12-16-itens-da-sessao-do-r3.md
  - docs/pesquisas/limiar-do-r3.md
  - docs/pesquisas/margem-do-r3-na-literatura.md
  - docs/tasks/backlog.md
tags: [pesquisa, avaliação, r3, c42, intervalo, reamostragem, cobertura, bloco, dependência-serial, amostra-pequena]
---

# O intervalo do R3 cobre menos do que diz

> **Como ler.** \[Sim.] é resultado de simulação feita para esta nota; \[Inf.] é inferência; na seção 5, os números entre colchetes são as referências dela. Esta nota mede e recomenda; não decide.
>
> **Decidido em 22/12 pelo autor:** o intervalo t, sem a análise de sensibilidade; blocos de até três itens, e não de dois; e 40 itens na sessão. A recomendação da seção 4 fica como foi apresentada. Ver `TCC/decisões/2026-12-22-intervalo-blocos-e-amostra-do-r3.md`.
>
> **Correção no mesmo dia.** A primeira versão desta nota, de 22/12 às 17h30, dizia que o intervalo cobre de 84% a 89%. Ela herdou da simulação de 14/12 a suposição de 6 processos. Desde 16/12 a sessão sorteia dentro dos relatórios, e são dois na prática. Com o desenho verdadeiro, o defeito existe e é menor. Os números abaixo são os do desenho verdadeiro.

## 1. O desenho que foi simulado

- **Relatórios.** Os 121 itens elegíveis (`TCC/decisões/2026-12-16-itens-da-sessao-do-r3.md`) se dividem em 69, 51 e 1. Numa divisão proporcional, 35 itens dão 20 e 15, e o terceiro relatório fica sem nenhum.
- **Condição.** Metade dos itens de cada relatório vai para cada condição, por sorteio. Cada célula, isto é, um relatório numa condição, tem de 7 a 10 itens.
- **Ordem.** Blocos de até cinco itens da mesma condição, em pares de ordem sorteada, como o gerador da página faz. Com 35 itens, são quatro pares.

## 2. O intervalo atual

**Como apareceu.** Ao refazer a simulação de 14/12 com outras margens, para a C41, o R3 saiu *aceito* mais vezes do que devia quando a redução verdadeira é de exatamente 20%. Com um intervalo de 95%, o esperado é 2,5%.

**Hipótese.** A reamostragem é feita dentro da célula. Reamostrar *m* itens de uma célula de *m* reproduz a variância dela multiplicada por (*m* − 1)/*m*, e o percentil ainda usa o quantil da normal no lugar do t. O intervalo sai estreito.

**Teste.** Comparei quatro intervalos nos mesmos dados simulados \[Sim.]:

- **atual:** percentil da reamostragem dentro da célula, como a decisão de 14/12 e o código fazem;
- **t:** intervalo t sobre o logaritmo do tempo, com a variância conjunta de dentro das células;
- **t de Welch:** o mesmo, com a variância de cada condição separada;
- **inversão do teste de aleatorização:** sorteia de novo as condições dentro de cada relatório.

| Itens | Cobertura do intervalo "de 95%": atual | t | t de Welch | Inversão |
|---|---|---|---|---|
| 30 | 91% a 93% | 94% a 95% | 94% a 95% | 94% a 95% |
| 35 | 91% a 93% | 94% a 96% | 94% a 96% | 94% a 96% |
| 40 | 92% a 94% | 95% a 96% | 95% a 96% | 95% a 96% |

**O lado que decide.** O *aceito* olha só o limite superior do intervalo. Quantas vezes ele fica abaixo da redução verdadeira, com 35 itens, quando deveriam ser 2,5% \[Sim.]:

| Cenário do logaritmo do tempo | Atual | t | t de Welch | Inversão |
|---|---|---|---|---|
| Simétrico, σ de 0,5 ou 0,8 | 3% a 4% | 2% a 3% | 2% a 3% | 2% a 3% |
| Assimétrico | 4% | 2% a 3% | 2% a 3% | 3% |
| Assimétrico, mais variável **com** o sistema | 6% | 4% | 4% | 4% |
| Assimétrico, mais variável **sem** o sistema | 3% | 2% | 2% | 2% |
| Simétrico, com tendência ao longo da sessão | 3% | 2% | 2% | 2% |

A hipótese se confirmou: os três intervalos que corrigem o estreitamento chegam perto do nominal. Entre eles, a diferença não é de cobertura nem de poder, e sim do que cada um supõe.

**O que a troca custa.** Chance de o R3 sair *aceito*, com 35 itens \[Sim.]:

| Redução verdadeira | Atual, σ = 0,5 | t, σ = 0,5 | Atual, σ = 0,8 | t, σ = 0,8 |
|---|---|---|---|---|
| 20% (não deveria aceitar) | 3% | 2% | 4% | 2% |
| 30% | 15% | 11% | 9% | 7% |
| 40% | 46% | 39% | 24% | 18% |
| 50% | 84% | 79% | 47% | 40% |
| 60% | 99% | 98% | 77% | 71% |

A tabela de poder da decisão de 14/12 supunha 6 processos e está otimista: ela dava 91% e 55% para uma redução de 50%, e o desenho verdadeiro, com a mesma regra, dá 84% e 47%.

**Número de itens.** Com o intervalo t e uma redução de 50%, o R3 é aceito em 70% e 36% das vezes com 30 itens, em 79% e 40% com 35, e em 82% e 45% com 40 (σ de 0,5 e de 0,8).

O R1 não tem esse problema: o intervalo dele vem da reamostragem do conjunto inteiro de itens, sem dividir em células, e são 139.

## 3. O bloco de cinco itens pesa mais que o método

Todos os intervalos acima tratam os itens como independentes. Numa sessão longa isso pode falhar: cansaço, ritmo ou embalo fazem itens seguidos demorarem de modo parecido. Como cinco itens seguidos são da mesma condição, essa semelhança se confunde com o efeito do sistema.

Cobertura do intervalo t conforme a semelhança entre itens vizinhos (correlação ρ do erro de um item com o do seguinte) e o tamanho máximo do bloco, com 35 itens e σ = 0,5 \[Sim.]:

| Correlação entre vizinhos | Blocos de 5 (protocolo) | Blocos de 3 | Blocos de 2 | Item a item |
|---|---|---|---|---|
| 0 | 95% | — | — | — |
| 0,2 | 92% | 93% | 94% | 97% |
| 0,4 | 85% | 92% | 93% | 98% |
| 0,6 | 81% | 92% | 95% | 99% |

\[Inf.] Três leituras:

1. **Trocar o intervalo não resolve isso.** Com ρ = 0,4 e blocos de cinco, o atual cobre 81%; o t, 85%; e a inversão do teste, 85%.
2. **Blocos de dois resolvem quase tudo.** A cobertura fica entre 93% e 95% em todos os casos.
3. **Ninguém sabe o ρ da sessão.** Ele não foi medido, e só daria para medir com dados da própria sessão. O bloco menor protege sem precisar saber.

O custo é prático: com 35 itens, a servidora trocaria de ferramenta até 17 vezes, e não até 7. A troca acontece entre itens, com o cronômetro parado. Falta saber se trocar tanto a atrapalha. Se atrapalhar igual nas duas condições, o contraste não muda.

### 3.1 O desenho decidido, medido de novo na noite de 22/12

A tabela acima usa 35 itens. A revisão independente do código da C42 achou dois
pontos que ela não mostrava. Refiz a conta com o desenho decidido: 40 itens, 23
e 17, blocos de até três \[Sim.].

**1. Há até seis itens seguidos da mesma condição, e não três.** O bloco tem até
três, mas os blocos andam aos pares, e uma moeda por par decide qual vem
primeiro. Quando o fim de um par e o começo do seguinte são da mesma condição,
os dois se emendam. A revisão encontrou isso em 94,5% de 20.000 planos.

**2. A cobertura cai um pouco mais do que a tabela dizia.** Com uma moeda só
para a sessão inteira, os blocos se alternam sempre, e nunca há mais de três
itens seguidos:

| Correlação entre vizinhos | Uma moeda por par (protocolo) | Uma moeda para a sessão |
|---|---|---|
| 0 | 95% | 95% |
| 0,2 | 93% | 94% |
| 0,4 | 91% | 93% |
| 0,6 | 90% | 95% |
| Trocas de ferramenta, em média | 10 | 13 |
| Máximo de itens seguidos | 6 | 3 |

A alternância fixa não criou viés mensurável na razão, nem com uma tendência de
0,5 no logaritmo ao longo da sessão. O que ela perde é sorteio: a ordem dos
pares deixa de ser independente. A escolha é a C43, do autor.

**Os três desfechos da regra**, com itens independentes \[Sim.]:

| Redução verdadeira | Aceito, σ = 0,5 | Aceito, σ = 0,8 |
|---|---|---|
| nenhuma | 0% (empate em 0,6%, perda em 3%) | 0,2% (empate em 0%, perda em 2%) |
| 20% (não deveria aceitar) | 3% | 3% |
| 30% | 13% | 8% |
| 40% | 43% | 20% |
| 50% | 83% | 44% |
| 60% | 99% | 76% |

São esses os números do texto. Os da seção 2 para 40 itens (82% e 45%) diferem
deles dentro do erro de simulação. Sem efeito, o empate quase não aparece, porque
o intervalo de 90% com 40 itens é largo demais para caber entre 0,80 e 1,25.

Simulação de 20.000 repetições por linha para os desfechos (semente 20261228) e
de 8.000 para a ordem dos blocos (semente 20261229), erro normal, desvio de 0,3
entre relatórios.

## 4. Recomendação

**1. Intervalo: o t sobre o logaritmo**, com a variância de dentro das células, como decisivo, e a inversão do teste de aleatorização como análise de sensibilidade, registrada antes da coleta. Se as duas concordarem, o resultado fica mais forte. Se discordarem, o texto mostra as duas, e o desfecho segue o t.

**2. Blocos de dois itens** no lugar de cinco.

| Alternativa | A favor | Contra |
|---|---|---|
| **t sobre o logaritmo** (recomendada) | Cobre o que diz; combina com a média geométrica, que já é uma média de logaritmos; tem fonte lida (5.2); fácil de explicar | Troca o método que a orientação viu em 22/12; muda o texto e o código da análise; perde até 8 pontos de poder |
| Inversão do teste como principal | Mesma cobertura e mesmo poder; respeita o sorteio; não supõe forma de distribuição | A conclusão vale só para estes itens; mais difícil de explicar na banca |
| t de Welch | É a forma que as fontes preferem quando as variâncias diferem | Na simulação, igual ao t comum; nenhuma fonte lida o descreve com blocos |
| Manter o percentil e sortear *m* − 1 por célula | É o remédio que Hesterberg descreve para estratos (5.1); muda pouco o código | Corrige a variância, mas não o quantil. Não foi simulado no desenho verdadeiro |
| Manter o atual e declarar a cobertura | Nada muda | O texto chamaria de 95% um intervalo que cobre 92% |
| **Blocos de dois** (recomendada) | Protege contra a semelhança entre itens vizinhos sem precisar medi-la | Muda o protocolo de 08/12 e o parâmetro da página; mais trocas de ferramenta |
| Manter blocos de cinco e declarar a limitação | Menos trocas; o protocolo não muda | Se o ritmo variar ao longo da sessão, o resultado do R3 fica atacável, e não há conserto depois |

O que faria a recomendação mudar: o ensaio mostrar que trocar de ferramenta a cada dois itens atrapalha de verdade, ou o autor preferir a conclusão restrita aos itens da sessão, que pede a inversão do teste como principal.

As trocas só são legítimas **antes** do primeiro item cronometrado. Depois dele, seria escolher o método depois de ver o dado.

## 5. Literatura

Pesquisa feita em 22/12, com o Consensus (conta paga), em três buscas: o estreitamento da reamostragem em amostra e estrato pequenos; o intervalo para delineamento de caso único com tratamentos alternados; e a troca do plano de análise antes da coleta. Não usei busca na web. Só sustenta recomendação o que está marcado como **lido**, ou seja, lido por inteiro. O que vem só do resumo está marcado como **relato**. Os números entre colchetes remetem às referências do fim da seção.

### 5.1 O estreitamento e as correções (pergunta 1)

**O fenômeno está descrito, com o mesmo fator.** Hesterberg [1] mostra que a distribuição da reamostragem sai estreita demais, em média, pelo fator √((*n* − 1)/*n*) no desvio da média. A razão é que a reamostragem parte da variância da amostra com divisor *n*, e não *n* − 1. Ele chama isso de *narrowness bias*. Em amostra estratificada, diz, o estreitamento depende do tamanho de **cada** estrato e "pode resultar em viés severo". O exemplo dele tem dois sujeitos por estrato, o que deixa o erro padrão pequeno pelo fator √(1/2).

\[Inf.] Com oito itens por célula, o fator é √(7/8), cerca de 0,94 no desvio, que é o (*m* − 1)/*m* da hipótese da seção 2 escrito na variância.

O percentil tem ainda outros defeitos [1]:

- usa o quantil da normal no lugar do t;
- não compensa a variação da largura de uma amostra para outra;
- faz só um terço da correção de assimetria que um bom intervalo faria.

Por isso, em amostra pequena, o percentil é **menos exato que o intervalo t comum**. Para população exponencial, perde para o t até *n* = 34 [1]. O artigo resume assim: o percentil "não é uma boa alternativa ao t para a média de amostras pequenas".

**Correções que a fonte lida propõe, e onde cada uma falha [1]:**

| Correção | O que faz | Onde falha |
|---|---|---|
| Percentil expandido | Usa quantis ajustados, α′/2 = Φ(−√(*n*/(*n* − 1)) · *t*<sub>α/2, *n*−1</sub>). Corrige o estreitamento e dá uma folga para a incerteza da largura. Com 5% bilateral, o quantil de cada ponta passa a ser 0,0010 com *n* = 5 e 0,0086 com *n* = 10 | Não trata a assimetria, e com *n* = 5 ainda cobre mal. Está formulado para **uma** amostra: o artigo não diz que *n* usar quando a reamostragem é por estrato |
| t com erro padrão da reamostragem | Troca o z pelo t | Herda o estreitamento e continua cobrindo menos que o nominal |
| t da reamostragem (*bootstrap t*) | Estima a tabela do t pelos próprios dados | É a de melhor cobertura no artigo, exata até a segunda ordem, mas exige um erro padrão dentro de cada reamostra |
| Supor uma família de distribuições | "Para as menores amostras, pode ser melhor fazer suposições adicionais, como uma família paramétrica" | Vale o que a família suposta valer |

\[Inf.] A última linha é a do intervalo t sobre o logaritmo: supõe que o logaritmo do tempo é aproximadamente normal. A fonte não fala de célula de oito itens. A transposição para o R3 é minha.

**Relato, sem leitura inteira.** Owen [6] diz, no resumo, que o *bootstrap t* usual cobre bem a média em amostra pequena, mas dá intervalos longos e de largura muito variável. Ali também se lê que o BC<sub>a</sub> cobre muito menos que o nominal.

**O sorteio de *m* − 1** está na versão longa do artigo de Hesterberg, a do arXiv, seção 6.4 (p. 71): sortear *n* − 1 em vez de *n* e, com estratos, reduzir um em cada grupo. O artigo publicado não traz essa seção. O remédio acerta a variância da média, mas não troca o quantil da normal pelo do t, e por isso ainda deve cobrir um pouco menos que o nominal. O reescalonamento por estrato, da literatura de amostragem, não apareceu em fonte lida.

### 5.2 O intervalo t sobre o logaritmo, com 30 a 40 itens de uma participante (pergunta 2)

**O núcleo é defensável e tem fonte.** Motulsky e coautores [4] recomendam três coisas:

- resumir pela média geométrica;
- dar o efeito como razão;
- obter o intervalo pelo teste t sobre os logaritmos. Para dados pareados, o teste da razão pareada.

Sauro e Lewis [5] recomendam a média geométrica para o tempo de tarefa em amostra pequena. Hesterberg [1] mostra o t comum bem calibrado quando a população é normal, mesmo em amostras muito pequenas. Na escala do logaritmo, o R3 está perto desse caso.

**Ressalvas das fontes:**

1. **A assimetria que sobra erra de um lado só.** Com população assimétrica, o intervalo t erra mais de um lado e menos do outro. O erro converge devagar e não se compensa: errar menos de um lado não conserta o outro [1].
   - \[Inf.] Para o R3, isso pesa, porque a decisão de *aceito* olha só o limite superior do intervalo.
   - A seção 2 mede esse lado: 2% a 3% no caso simétrico, perto dos 2,5% nominais \[Sim.].
   - No cenário assimétrico, o erro do limite superior foi medido depois desta pesquisa e está na seção 2: 2% a 3%, e 4% no pior caso \[Sim.].
2. **Tempo nem sempre é lognormal.** Motulsky [4] diz que "é incomum que tempos ou durações tenham distribuição lognormal" e aponta a gama. A razão de médias geométricas é uma escolha de modelo. O gráfico de pontos, que o protocolo já prevê, é a conferência dela.
3. **Variâncias diferentes entre as condições.** As duas fontes que tratam disso preferem o t de Welch, que não junta as variâncias:
   - Motulsky [4] o recomenda sobre os logaritmos;
   - Lakens [3] dá como exemplo de desvio justificado trocar o t de Student pelo de Welch quando as variâncias diferem.

   \[Inf.] O intervalo da seção 2 junta as variâncias de dentro das células das duas condições. Na simulação, com variâncias diferentes, ele se manteve em 94% \[Sim.]. Uma variante com a variância de cada condição separada e os graus de liberdade de Welch-Satterthwaite seria a forma que as fontes preferem, mas nenhuma fonte lida a descreve com blocos. Ela entrou na simulação da seção 2 e deu quase o mesmo que o t comum \[Sim.].
4. **Dependência entre os itens de uma só pessoa.** Nenhuma fonte lida trata do intervalo t com itens repetidos de uma única participante. Michiels e coautores [2] dizem que, em caso único, as suposições de amostragem aleatória e de forma da distribuição são "implausíveis", e citam a correlação serial, a tendência e o efeito de história.

   \[Inf.] O t supõe itens independentes. O cansaço ao longo da sessão é exatamente esse tipo de dependência. Uma tendência constante ao longo da sessão não estragou o intervalo (seção 2). A correlação entre itens vizinhos estraga, e o tamanho do bloco é o que protege dela (seção 3).

**Veredito da pergunta 2.** É defensável com 30 a 40 itens. O texto precisa declarar três ressalvas: o modelo lognormal, a independência entre itens e o erro de um lado.

### 5.3 Um terceiro caminho: o intervalo por inversão do teste de aleatorização (pergunta 3)

**O que é [2].** O intervalo de 95% reúne todos os efeitos Δ que um teste de aleatorização bilateral a 5% não rejeita. O teste usa como distribuição de referência as atribuições que o sorteio real poderia ter produzido. O artigo aplica o método ao delineamento de tratamentos alternados e ao de blocos aleatorizados. Os autores dão o código em R.

\[Inf.] O caso do R3 é o de blocos: o processo é o bloco, e a condição é sorteada dentro dele.

**O que pede, e o que entrega [2]:**

1. **Sorteio real.** A validade só é garantida se a atribuição foi aleatória. O R3 tem esse sorteio.
2. **Um modelo de efeito.** O artigo usa a aditividade, em que o efeito é o mesmo em todas as unidades. A tendência ao longo do tempo e a mudança de variabilidade com o tratamento violam esse modelo e podem distorcer o intervalo. O valor-p contra o efeito nulo não depende dele.
   - \[Inf.] Sobre o logaritmo, a aditividade vira um efeito multiplicativo constante. É o mesmo pressuposto que a razão de médias geométricas já faz implicitamente.
3. **A inferência vale para estes itens.** O modelo é de atribuição, e não de amostragem. O intervalo diz quanto o sistema mudou o tempo destes itens, com esta servidora, e não com a população de itens.
4. **Custo em largura.** O intervalo sai "um pouco mais largo" que o paramétrico, com "pequena perda de poder".
5. **Número de atribuições.** O menor valor-p possível é 1 dividido pelo número de atribuições permitidas. Com menos de 20 atribuições, não há intervalo de 95%. O artigo diz que os delineamentos alternados "quase sempre" têm atribuições suficientes.
   - \[Inf.] Com 15 e 20 itens em dois relatórios, são mais de um bilhão de atribuições.

**Vale a pena aqui? \[Inf.]**

- **Não pede mais itens.**
- **Ganhos:** não supõe forma de distribuição e respeita o sorteio. Com o efeito nulo e a permutação igual ao sorteio real, a dependência serial não invalida o teste. \[Inf.] A versão simulada aqui permuta os itens um a um, e não os blocos na ordem da sessão, e por isso não ganha essa proteção (seção 3).
- **Cobertura no nosso caso:** a mesma do t, medida na seção 2 \[Sim.].
- **Custos:** um código novo em Python, com o `numpy` que já está no projeto e sem biblioteca nova. E a inferência mais estreita, só sobre estes itens. O enunciado do R3 fala do trabalho da servidora, e não destes 35 itens.
- **Recomendação:** o intervalo t como principal e o de inversão como **análise de sensibilidade registrada antes da coleta**. Se os dois concordarem, o resultado fica mais forte. Se discordarem, o texto mostra os dois e o desfecho segue o t, que é o pré-registrado. Isso é recomendação. A escolha é do autor.

### 5.4 Trocar o método antes da coleta, e como registrar (pergunta 4)

**Nenhuma fonte lida desaconselha a troca antes da coleta.** Lakens [3] diz o contrário: quando a mudança vem antes de o dado existir, "atualizar o pré-registro não tem consequência para a severidade do teste, desde que as mudanças independam dos dados".

A classificação dele põe este caso em **erro no pré-registro**. Quando um erro tem uma correção só, corrigir não pesa na severidade. Quando a correção tem flexibilidade, é preciso dizer como ela foi escolhida.

\[Inf.] Aqui há várias correções possíveis: t, *m* − 1, percentil expandido, *bootstrap t* e inversão do teste. Por isso a nota de decisão precisa dizer por que escolheu uma delas, com a simulação como critério, e que a escolha veio antes de qualquer item cronometrado.

**Como registrar, segundo [3]:**

1. o que estava previsto e o que mudou;
2. por que mudou;
3. a consequência para a severidade do teste e para a validade da inferência;
4. quando a mudança foi feita, com uma atualização datada.

Willroth e Atherton [7] (relato, pelo resumo e por trechos) propõem uma tabela de desvios. Mudar o relato do intervalo de confiança é uma das categorias dela. Os autores também dizem que, depois de conhecido o resultado, o pré-registro não se atualiza mais.

\[Inf.] No R3, o equivalente é uma nota em `TCC/decisões/` que revisa a de 14/12, com esses quatro itens e a data, e o aviso à orientação, que viu o método antigo em 22/12. Isso confirma a última frase da seção 4.

### 5.5 O que a literatura muda no resto desta nota

A recomendação do intervalo t se sustenta. A pesquisa pediu três medições, que entraram na seção 2 no mesmo dia: o erro de cada ponta no cenário assimétrico [1], a variante de Welch [3; 4] e a inversão do teste de aleatorização [2]. O percentil expandido [1] ficou fora da simulação, porque a forma dele para estratos não está descrita.

O alerta de Michiels e coautores sobre a correlação serial [2] levou à simulação da seção 3, que a primeira versão da nota não tinha.

### 5.6 Estado das fontes

| Ref. | Estado | PDF em `TCC/papers/` |
|---|---|---|
| [1] | Lido inteiro: o artigo publicado e trechos do suplemento, pelo Consensus | `hesterberg-2015-bootstrap-amostra-pequena.pdf`. É a versão longa do arXiv (1411.5279), de 83 páginas, da qual o artigo é o resumo publicado; dela foram lidas as partes citadas. O PDF da editora é pago e entra na lista da CAPES, se for citado no texto |
| [2] | Lido inteiro, menos a lista de referências | `michiels-2017-intervalo-por-inversao-do-teste.pdf`, versão da editora, acesso aberto. SHA-256 `63307ee2…` |
| [3] | Lido inteiro | `lakens-2024-desvio-do-pre-registro.pdf`. É a versão aceita, depositada no OSF. A da editora é aberta, mas a página da editora bloqueou o download automático: o autor pode baixá-la pelo navegador |
| [4], [5] | Lidos antes, com fichamento | já estavam na pasta |
| [6], [7] | Relato | não baixados |

Metadados de [1], [2], [3] e [7] conferidos no Crossref. O DOI de [6] não resolve no Crossref e fica marcado VERIFICAR. Nada foi gravado em `refs.bib`.

### Referências desta seção

1. HESTERBERG, Tim C. What teachers should know about the bootstrap: resampling in the undergraduate statistics curriculum. *The American Statistician*, v. 69, n. 4, p. 371-386, 2015. DOI: [10.1080/00031305.2015.1089789](https://doi.org/10.1080/00031305.2015.1089789).
2. MICHIELS, Bart; HEYVAERT, Mieke; MEULDERS, Ann; ONGHENA, Patrick. Confidence intervals for single-case effect size measures based on randomization test inversion. *Behavior Research Methods*, v. 49, n. 1, p. 363-381, 2017. DOI: [10.3758/s13428-016-0714-4](https://doi.org/10.3758/s13428-016-0714-4).
3. LAKENS, Daniël. When and how to deviate from a preregistration. *Collabra: Psychology*, v. 10, n. 1, 117094, 2024. DOI: [10.1525/collabra.117094](https://doi.org/10.1525/collabra.117094).
4. MOTULSKY, Harvey J.; HEAD, Trajen; CLARKE, Paul B. S. Analyzing lognormal data: a nonmathematical practical guide. *Pharmacological Reviews*, v. 77, n. 3, 100049, 2025. DOI: [10.1016/j.pharmr.2025.100049](https://doi.org/10.1016/j.pharmr.2025.100049). Fichamento: `TCC/papers/motulsky-2025-dados-lognormais.md`.
5. SAURO, Jeff; LEWIS, James R. Average task times in usability tests: what to report? In: CHI '10, 2010, Atlanta. *Proceedings* [...]. New York: ACM, 2010. p. 2347-2350. DOI: [10.1145/1753326.1753679](https://doi.org/10.1145/1753326.1753679). Fichamento: `TCC/papers/sauro-2010-tempo-medio-de-tarefa.md`.
6. OWEN, Art B. Better bootstrap t confidence intervals for the mean. Preprint, 2025. DOI informado pelo Consensus: 10.25740/gm567qd0428. **VERIFICAR**. Relato, pelo resumo.
7. WILLROTH, Emily C.; ATHERTON, Olivia E. Best laid plans: a guide to reporting preregistration deviations. *Advances in Methods and Practices in Psychological Science*, v. 7, n. 1, 2024. DOI: [10.1177/25152459231213802](https://doi.org/10.1177/25152459231213802). Relato, pelo resumo e por trechos.

## 6. Verificação feita

- Simulação escrita e rodada fora do repositório, com o Python do projeto. Desenho da seção 1; desvio entre relatórios de 0,3 no logaritmo; 4.000 repetições por célula, 1.000 reamostras e 999 permutações (semente 20261226). O tamanho do bloco usou 5.000 repetições (semente 20261227). Gerador `numpy.random.default_rng`. O erro de simulação é de até 1,6 ponto para mais ou para menos nas proporções perto de 50%, e de até 0,7 ponto na cobertura perto de 95%.
- A assimetria vem de uma gama de forma 2. A tendência soma 0,5 no logaritmo do começo ao fim da sessão. A correlação entre vizinhos é autorregressiva de primeira ordem, na ordem da sessão, sem quebra nos intervalos de descanso.
- **Conferência contra 14/12:** com os mesmos 6 processos daquela nota, a simulação reproduz os números dela a menos de dois pontos em 40% e 60% de redução, e dá 88% contra 91% em 50% com σ = 0,5. Essa diferença não foi explicada: a nota de 14/12 não diz como dividiu os itens.
- σ e ρ continuam sendo suposições, sem medida.
