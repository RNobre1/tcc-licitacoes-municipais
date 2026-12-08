---
tipo: pesquisa
titulo: "A busca exata por palavra como linha de base: como medir quantos resultados ela devolve, se o gabarito está nele e quanto a servidora olharia até o primeiro preço escolhido (C31)"
status: decidida pelo autor em 08/12, com a recomendação da seção 5; vai à orientação em 22/12, por acrescentar uma medida ao texto (C31 do backlog)
criado: 2026-12-08
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - docs/projeto.md
  - code/evaluation/benchmark.py
tags: [pesquisa, avaliação, busca-exata, empates, comprimento-esperado, viés-do-gabarito, c31, r1]
---

# A busca exata por palavra como linha de base

> **Como ler.** O que vem das fontes está marcado \[n]; o que é inferência minha está marcado \[Inf.]. Fonte só entra no argumento se o texto foi lido; o quanto de cada texto foi lido está na seção 8, e é menos que o texto inteiro em cinco casos. Esta nota pesquisa e recomenda. Não roda a medida, não escreve código e não decide. Nada aqui usa a partição de medição nem a chave do julgamento cego.

## 1. Contexto

O banco de preços comercial que a servidora usa busca por palavra (`docs/projeto.md`). O autor quer, para enriquecer o texto e não para escolher o modelo, comparar o BM25 e os modelos de representação com uma simulação dessa busca, item a item:

- quantos resultados a busca exata devolve;
- se os preços que a servidora escolheu (o gabarito) estão no conjunto;
- quantos resultados ela teria de olhar, em média, até o primeiro preço escolhido.

A saída de uma busca exata não tem ordem. É um conjunto: um documento casa com a consulta ou não casa.

## 2. Pergunta

Que desenho de medida (texto da consulta, ordem suposta dentro do conjunto, métricas) responde às três perguntas sem favorecer nenhum dos lados, e o que a literatura diz do viés de um gabarito que saiu de buscas do próprio sistema comparado?

## 3. O que as fontes dizem

### 3.1 Saída sem ordem é uma ordem fraca, e a medida de esforço é o comprimento esperado de busca

**Ordem fraca.** Quando vários documentos têm o mesmo valor de status de recuperação, a saída é uma ordem fraca, e é preciso uma noção probabilística de precisão \[1]. As alternativas da literatura (precisão esperada, probabilidade de relevância e a prática antiga do PRECALL) dão valores diferentes para a mesma saída e podem se contradizer: nos exemplos do artigo, o sistema A' vence A pelo PRECALL e perde pelas outras duas \[1]. \[Inf.] A consequência é escolher a definição e o critério de parada, e declará-los.

**Comprimento esperado de busca.** Cooper, segundo \[1], define o comprimento esperado de busca como o número de documentos não relevantes que o usuário espera recuperar para obter NR relevantes. Para o nível final, em que há `r` relevantes e `i` não relevantes, e faltam `s` relevantes, \[1] diz que Cooper manda imaginar os `r` relevantes formando `r + 1` intervalos. O texto de \[1] que li não traz a equação (as fórmulas estão em imagem); só a frase sobre os `r + 1` intervalos. Cooper (1968) não foi lido (seção 9).

**Comparação com a ordem aleatória.** Segundo \[6], a versão original de Cooper dividia o comprimento calculado pelo de uma amostra aleatória do acervo, e \[6] abandona essa normalização por fazer pouco sentido em acervos grandes. \[6] define, para cada relevante, o número de não relevantes acima dele, com os demais relevantes removidos da fila; a versão `@g1-1`, pensada para substituir o MRR, é o caso do primeiro relevante \[6].

\[Inf.] **A fórmula.** Para um conjunto de `N` documentos sem ordem, `r` deles no gabarito, em ordem uniformemente aleatória:

- posição esperada do primeiro gabarito: `(N + 1) / (r + 1)`;
- melhor caso: 1; pior caso: `N − r + 1`;
- posição esperada do `s`-ésimo gabarito (`s ≤ r`): `s·(N + 1) / (r + 1)`.

É a leitura de \[1] (`r + 1` intervalos) em termos de posição, e não uma fórmula de \[1]. Conferi por enumeração de todas as colocações em casos pequenos (por exemplo `N = 10, r = 3` dá 11/4, e `N = 9, r = 3, s = 2` dá 5); coincide. Dentro de um grupo empatado de tamanho `m` que começa depois de `p` documentos, a posição esperada do primeiro gabarito é `p + (m + 1)/(r + 1)`.

### 3.2 Métricas com empate: valor esperado, mínimo e máximo

\[2] propõe, para evitar o resultado instável de um desempate arbitrário, reportar três coisas: o valor esperado da métrica sobre todas as ordens possíveis dentro dos grupos empatados, o intervalo entre o máximo (relevantes o mais cedo possível) e o mínimo (o mais tarde possível), e o viés da avaliação ingênua em relação ao esperado \[2]. Segue McSherry e Najork (2008) para a forma fechada do esperado \[2]; esse artigo não foi lido (seção 9). Em \[2], o desempate pela ordem de entrada superestimou a métrica em até 9,08 pontos percentuais, e inverteu a ordem de dois modelos (75,04 contra 74,48 na avaliação ingênua; 68,38 contra 74,22 no esperado) \[2]. Os autores atribuem o viés positivo, como provável, ao fato de os positivos virem mais cedo no conjunto de dados \[2].

\[Inf.] **O mesmo risco aqui.** Se a ordem de leitura do conjunto devolvido pela busca exata for a do identificador, e o gabarito tiver sido incluído numa ordem correlata, o desempate pelo identificador favorece a busca exata sem aviso. O desempate aleatório esperado, mais o melhor e o pior caso, evita isso.

O que o código do projeto já faz (`code/evaluation/benchmark.py`, lido):

- `compute_expected_recall_at_k_from_groups`, `compute_expected_success_at_k_from_groups` e `compute_expected_mrr_at_k_from_groups` recebem uma lista de pares `(tamanho do grupo, relevantes no grupo)` em ordem decrescente de escore, mais o total de relevantes e `k`.
- Dentro de um grupo, a ordem é suposta uniformemente aleatória: o recall esperado soma `r · t/m` quando só `t` dos `m` documentos do grupo cabem no corte.

\[Inf.] **A busca exata como um único grupo empatado.** A saída é uma ordem fraca com duas classes, "casa" e "não casa" (seção 3.1). Os itens que não casam não são lidos. Portanto:

- a lista de grupos é `[(N, r)]`, com `total_relevant` igual ao tamanho **inteiro** do gabarito do item, inclusive os preços que ficaram fora do conjunto;
- com `N ≤ k`, o recall esperado vira `r / R`, o que está certo: ela leria o conjunto todo;
- o recall esperado em `k = 10` com `N > 10` é `r · 10 / (N · R)`.

Esse uso segue \[2], que trata cada grupo de escores iguais como um grupo empatado, e \[1], que trata a saída de mesmo valor como ordem fraca.

Duas limitações das funções atuais, que são fato do código e não da literatura:

1. O MRR esperado é `E[1/posição]`, que não é `1 / E[posição]`. Para o "quanto olharia até o primeiro" falta uma função da posição esperada, a fórmula da seção 3.1. As atuais não a calculam.
2. As funções tratam grupos de **documentos**. A unidade que a servidora lê (uma linha de preço ou uma descrição distinta) precisa ser definida antes, porque a bateria foi montada com um vetor por descrição distinta (C20, `docs/projeto.md`).

### 3.3 Busca booleana contra ranqueada: o que se mede e que cuidado se toma

**Em \[3] (revisões sistemáticas):**

- A saída booleana é um conjunto sem ordem e sem escore, de modo que é difícil dizer se o conjunto é "final" \[3].
- A força do booleano é o conjunto restrito e reproduzível \[3]. A fraqueza: o tamanho da resposta é difícil de controlar, porque o `AND` é exclusivo, um erro de digitação pode remover boa parte do conjunto, e o `OR` pode devolver milhares \[3].
- **O recorte do gabarito:** o gabarito é o conjunto de estudos incluídos na revisão, e os autores avisam que "recall" ali é a fração dos incluídos, e não de todos os relevantes do acervo \[3]. Eles chamam isso de potencialmente enganoso \[3].
- **Comparação com esforço igualado:** a precisão e o recall do ranqueado são medidos em cortes `N` escolhidos para casar com o tamanho típico dos conjuntos booleanos (1.000 e 10.000), simulando o leitor que para depois de ver certo número \[3].
- **Desempate:** a saída booleana foi ordenada aleatoriamente, "para evitar qualquer viés que a ordenação padrão do Ovid possa introduzir" \[3].
- **Sensibilidade à formulação:** simplificar as consultas (trocar `AND` por `OR` e retirar limites) fez o recall médio no nível 2 subir de 28% para 82%. O preço foi conjuntos muito maiores: por exemplo, uma consulta foi de 276 para 153.121 documentos únicos \[3]. Os autores descrevem a precisão do conjunto como comparável \[3].
- **Um híbrido:** ranquear dentro do conjunto booleano trouxe os relevantes para a metade de cima da lista, e deu uma indicação antecipada da qualidade do conjunto \[3].

**Em \[4]:**

- O ponto de comparação "sem ranqueamento" foi uma ordem arbitrária, pela posição no banco, "representativa do que se espera de um sistema booleano tradicional" \[4].
- A queda da precisão no corte 100 se deve ao número pequeno de consultas que devolvem 100 documentos ou mais: só 18 das 49 \[4]. \[Inf.] Cortes maiores que o tamanho do conjunto precisam ser tratados à parte.
- \[4] diz que ranquear conjuntos pequenos tem valor limitado, e que o ranqueamento vale mais quando a consulta casa muitos documentos, poucos relevantes \[4].

### 3.4 Viés do gabarito que favorece o sistema que o gerou

**Pool de um tipo só, avaliado em outro tipo \[5].**

- Um *pool* montado só com sistemas lexicais tende a subestimar o sistema de outro tipo, os neurais, e a inverter comparações entre os tipos \[5].
- Nos números de \[5], com *pool* tradicional a correlação de Kendall para MRR entre a medida real e a estimada ficou em −0,12 para os sistemas neurais; com *pool* neural, 0,635 \[5].
- O *pool* tradicional foi pior até para avaliar sistemas tradicionais que não contribuíram para ele \[5].
- \[5] cita, como já descrito, um viés dos *pools* pequenos a favor de sistemas que recuperam documentos com as palavras do título do tópico \[5]. Essa é uma descrição de segunda mão; o artigo original (Buckley et al.) não foi lido.

**Quem contribui para o *pool* leva vantagem \[7].**

- Em \[7], tirar do *pool* os documentos contribuídos só por uma rodada reduziu a medida dessa rodada em 0,5% em média no TREC 5, 3,5% no máximo (descontadas as piores), 7% nas dez consultas com mais respostas, e 19% nessas dez no TREC 3.
- Com *pool* raso (profundidade 10), a vantagem foi de 2,3% no TREC 5 e 14% no TREC 3 \[7].
- \[7] ressalva que o número de sistemas contribuintes cresceu (61 rodadas no TREC 5) e que o problema pode não ser importante na prática \[7].
- \[7] mostra o método: recalcular a medida com o *pool* sem o que só aquele sistema contribuiu.
- Também lembra que "supor que o não julgado é não relevante" não se sustenta: estima que, no melhor caso, de 50% a 70% dos relevantes foram achados \[7].

\[Inf.] **O que isso significa aqui.** A situação do projeto é o extremo desses dois resultados:

- o gabarito saiu de **um único** sistema, o banco de preços, que busca por palavra;
- a servidora só escolheu entre o que as palavras que ela digitou trouxeram;
- não há "muitos sistemas" que diluam a vantagem, como no TREC \[7].

As consequências:

1. **A cobertura da busca exata está inflada** em relação a um gabarito justo. Todo preço do gabarito é, por construção, achável por *alguma* consulta por palavra naquele banco.
2. **Um modelo semântico que traz um preço comparável que ela nunca viu** conta como erro, e isso o penaliza \[5].
3. **A direção do viés é conhecida:** favorece a busca exata e o BM25, e desfavorece os modelos.
4. O que a literatura pode dizer de **quanto** é o viés neste caso é pouco. \[7] e \[5] mostram a direção e a ordem de grandeza em outro cenário; não medem este.

Isso conversa com a contribuição declarada do projeto, o protocolo que corrige o viés do gabarito. O julgamento cego do pool do R1 é exatamente a correção para os modelos. A medida desta nota **não** passa por essa correção enquanto usar o gabarito original, e por isso deve ser descrita como medida sobre o gabarito original, com a direção do viés dita junto do número.

### 3.5 O que já se sabe da busca do banco de preços

Das sessões com a servidora, sem documento real:

- **06/09:** a busca é por palavra. Digitada a palavra, o banco "traz tudo que contenha aquela palavra". Os exemplos dela: cotando maço de alface, veio o preço de um sanduíche natural, porque o sanduíche tem alface na descrição; a busca por "funerário" trouxe urnas e também serviços funerários. O banco tem ainda uma opção rotulada como busca por IA, e permite marcar quantos candidatos ela quiser e decidir depois.
- **06/12:** ela pesquisa com termos curtos, como o nome do item e um atributo, abre várias abas e percorre o resultado página por página.

\[Inf.] Duas consequências para as opções abaixo:

- a consulta longa do C22 (A2), com todas as palavras exigidas, não reproduz o que ela digita. Tende a esvaziar o conjunto, ao contrário do que ela relata, que é o excesso de resultados. A consulta curta (A1) é a mais próxima do uso real;
- o exemplo de "funerário", que trouxe "funerários", sugere que o banco casa a palavra contida, e não só a palavra inteira. A simulação deve casar por palavra contida, sem acento e sem caixa, que é a leitura mais permissiva. Ela dá o maior conjunto possível e a maior cobertura, e por isso é a mais favorável à busca exata.

## 4. Opções

### (a) Texto da consulta exata

| | Descrição | Prós | Contras | Custo |
|---|---|---|---|---|
| **A1** | Só o nome do item, todas as palavras exigidas (`AND`), sem acento e sem caixa | Simples; é o que um usuário apressado digita | Conjunto grande para nomes genéricos \[3]; ignora a especificação, que carrega o que decide a comparabilidade | Baixo |
| **A2** | O texto da consulta já fixado no C22 (nome seguido da especificação, se o nome ainda não está nela), todas as palavras exigidas | Mesmas palavras do BM25 e dos modelos: a diferença é só o modo de busca \[Inf.]; sem escolha nova de "quantos termos da especificação" | `AND` de muitas palavras esvazia o conjunto \[3]; muito sensível à grafia | Baixo |
| **A3** | Uma família: A1, A2, e variantes relaxadas (por exemplo, `OR` das palavras da especificação) | Mostra a curva tamanho do conjunto contra cobertura, que \[3] mostra ser a natureza do booleano (28% para 82% de recall, com conjuntos centenas de vezes maiores) | Mais números, mais coisas a defender na banca; cada variante é uma escolha | Médio |

### (b) Ordem suposta dentro do conjunto

| | Descrição | Prós | Contras | Custo |
|---|---|---|---|---|
| **B1** | Uma ordem arbitrária (por identificador, por data) | Uma só execução | É o desempate que \[2] mostra superestimar em até 9 pontos; depende de como o gabarito foi inserido | Zero, e é a pior |
| **B2** | Aleatória, em valor esperado (fórmula da seção 3.1) | Determinística, sem sorteio; confere com \[1], \[2] e a forma de ordenar de \[3] | Supõe que a servidora lê em ordem aleatória | Baixo |
| **B3** | B2 mais o melhor e o pior caso | Mostra o quanto a ordem importa \[2]; o pior caso responde "e se o banco ordenar contra ela" | Três números por item | Baixo |

### (c) Métricas

**Para a busca exata (um conjunto):**

- tamanho `N`, como distribuição (mediana e quantis) e não só média;
- cobertura: a fração do gabarito no conjunto, `r / R`, e a fração de itens com pelo menos um preço do gabarito (`r ≥ 1`);
- posição esperada do primeiro preço do gabarito, `(N + 1)/(r + 1)`, com melhor e pior caso, **só para os itens com `r ≥ 1`**, porque nos outros a medida não existe;
- Recall@10 esperado, `r · min(10, N) / (N · R)`, que usa as funções já existentes com um grupo só.

**Para o BM25 e os modelos (uma lista inteira):**

- a posição do primeiro preço do gabarito na lista inteira, com o valor esperado dentro de grupos empatados \[Inf.];
- o recall no corte `k = N`, onde `N` é o tamanho do conjunto da busca exata para aquele item. É a comparação com esforço igualado de \[3]: a lista ranqueada lida até o mesmo ponto em que a servidora leria o conjunto da busca exata \[Inf.].

| | Descrição | Prós | Contras | Custo |
|---|---|---|---|---|
| **C1** | As quatro métricas da busca exata e a posição do primeiro na lista inteira, lado a lado, sem fundir | Responde às três perguntas do autor; coerente com a decisão do RF23 de não fundir em um escore | A posição esperada do primeiro precisa de função nova | Baixo a médio |
| **C2** | C1 mais o recall em `k = N` e o `s`-ésimo gabarito (`s = 3`) | Esforço igualado; `s` maior reflete que o mapa de cotação exige várias cotações | Define `s` sem que o projeto tenha decidido | Médio |
| **C3** | Fundir tudo num escore único | Um número | Os dois lados medem coisas diferentes: com `r = 0` a posição não existe \[Inf.]; \[1] mostra que definições diferentes de precisão chegam a conclusões opostas | Baixo, e desaconselhado |

## 5. Recomendação

> **Decidida em 08/12**, como recomendada, com o primeiro e o último preço escolhido (questão 2 da seção 6), a descrição distinta como unidade (questão 3) e os itens sem acerto relatados à parte (questão 4). Ver `TCC/decisões/2026-12-08-busca-exata-como-linha-de-base.md`.

**A1 como consulta principal e A2 como o outro extremo; B3 para a ordem; C1, com o recall em `k = N` do C2.**

1. **A consulta principal é o nome do item, com todas as palavras exigidas, casando por palavra contida, sem acento e sem caixa (A1). A consulta do C22 com todas as palavras (A2) entra como o outro extremo.** A primeira versão desta nota recomendava o contrário, porque com A2 a única diferença entre a busca exata e o BM25 seria o operador. O que a servidora relata (seção 3.5) inverte a escolha: ela digita termos curtos e reclama de excesso de resultados, e A2 tenderia a esvaziar o conjunto. Os dois juntos dão a faixa entre a consulta mais curta e a mais longa \[Inf.]. A família do A3 fica como extensão, só se a servidora ou o manual do banco indicarem outro comportamento.
2. **Ordem: aleatória em valor esperado, mais o melhor e o pior caso (B3).** O motivo é que o desempate arbitrário é um viés conhecido e mensurável \[2], e que a fórmula do esperado é exata \[Inf.]. Custo: uma função nova para a posição esperada do primeiro e do `s`-ésimo (a seção 3.2 mostra que as atuais não a calculam). Não escrevo essa função.
3. **Métricas: C1 mais o recall em `k = N`, sem fundir.** A cobertura e a posição esperada são reportadas separadas, e a posição só para os itens com `r ≥ 1`, com a fração de itens com `r = 0` ao lado. O motivo é que a posição esperada do primeiro não existe quando o gabarito está fora do conjunto, e fundir os dois números esconde a falha mais importante da busca exata: o preço comparável que a palavra não acha.
4. **Dizer a direção do viés junto de cada número.** A cobertura da busca exata é um teto otimista, e a dos modelos, um piso, pelo que a seção 3.4 mostra. Isso é coerente com o objetivo do autor de enriquecer o texto, e não de escolher o modelo.
5. **Só a partição de ajuste, até a chave do julgamento ser aberta** (condição do C31).

**O que mudaria a recomendação:**

- Se o banco de preços ordenar o resultado por um critério conhecido (preço, data, nome), a ordem aleatória deixa de ser a suposição certa. Passa-se a medir a posição naquela ordem, e o preço do gabarito pode correlacionar com a ordem de leitura.
- Se o banco usar radical (*stemming*), sinônimos ou tolerância a erro, A2 e A1 subestimam a busca exata, e o A3 passa a ser necessário.
- Se a unidade que a servidora lê for uma linha de preço e não uma descrição distinta, o tamanho `N` e as posições mudam de escala. Deve-se contar linhas.
- Se, depois da abertura da chave, houver rótulos de julgamento cego para os itens do pool, a cobertura da busca exata pode ser recalculada contra os preços julgados comparáveis, e não contra o gabarito original. Essa é a versão que corrige o viés da seção 3.4.

## 6. Perguntas abertas

1. **À servidora, ou ao manual do banco:** com duas palavras, a busca exige as duas (`AND`)? Ignora acento e caixa? Casa a palavra contida, como "funerário" em "funerários"? Como ordena o resultado (por preço, por data, por nome)? Ela reordena na tela? E o que faz a opção rotulada como busca por IA?
2. **Ao autor:** o que o texto vai chamar de "primeiro preço escolhido": `s = 1`, como no pedido, ou `s = 3`, que é o que o mapa de cotação costuma exigir? (A fórmula serve aos dois, mas o número muda.)
3. **Ao autor:** a unidade de esforço é a linha de preço ou a descrição distinta?
4. **Ao autor:** os itens com `r = 0` entram na média da posição com alguma penalidade, ou ficam fora? A convenção de \[6] para relevante fora da lista é contar todos os não relevantes devolvidos \[6]; a recomendação acima é reportá-los à parte.
5. **Fica fora desta nota:** como a medida entra no texto do TCC II (C30, cortes fundos), e se vai à orientação junto com a mudança do que é medido.

## 7. Verificação feita

- A fórmula `(N + 1)/(r + 1)` e a do `s`-ésimo (`s·(N + 1)/(r + 1)`) foram conferidas por enumeração de todas as colocações em nove casos pequenos; todos coincidem.
- O uso de um grupo único nas funções `compute_expected_*_from_groups` foi conferido **só pela leitura do código**. Não rodei as funções.

## 8. Fontes lidas, e o quanto de cada uma

Pelo Consensus (`get_full_text`). Os metadados vêm do registro do Consensus e do cabeçalho do texto, e **não foram conferidos na página do editor**; essa conferência é obrigatória antes de qualquer entrada em `refs.bib`.

1. RAGHAVAN, V. V.; JUNG, G. S.; BOLLMANN, P. A critical investigation of recall and precision as measures of retrieval system performance. *ACM Transactions on Information Systems*, v. 7, n. 3, jul. 1989. DOI: 10.1145/65943.65945. Lido: caracteres 0 a 39.925 de 80.455 (até o início da seção 4). Não lido: resultados dos experimentos e conclusões. As equações estão em imagem e não vieram no texto. **Ordem dos autores a conferir:** o cabeçalho do texto traz Raghavan, Jung, Bollmann; o registro do Consensus traz Raghavan, Bollmann, Jung.
2. YANG, K. et al. Reliable evaluation protocol for low-precision retrieval. *Proceedings of the Association for Computational Linguistics*, 2026 (ACL, artigo curto). DOI: 10.18653/v1/2026.acl-short.33. Lido: 0 a 39.620 de 51.333 (protocolo, experimentos, apêndices A a D e início do E). Não lido: o fim do apêndice E e os apêndices F e G. As fórmulas do apêndice D estão em imagem. Edição e nome do evento a conferir.
3. KARIMI, S.; POHL, S.; SCHOLER, F.; CAVEDON, L.; ZOBEL, J. Boolean versus ranked querying for biomedical systematic reviews. *BMC Medical Informatics and Decision Making*, 2010. DOI: 10.1186/1472-6947-10-58. **Lido inteiro** (78.873 caracteres).
4. CLARKE, C. L. A.; CORMACK, G. V. Shortest-substring retrieval and ranking. *ACM Transactions on Information Systems*, v. 18, n. 1, jan. 2000. DOI: 10.1145/333135.333137. Lido: caracteres 39.209 a 73.741 de 73.741 (seção 3 em diante); a parte inicial (introdução e seção 2, teoria) só foi varrida. **Aviso:** o extrato dessa leitura não ficou guardado em arquivo; as afirmações atribuídas a \[4] nas seções 3.3 e 4 devem ser reconferidas na fonte antes de entrarem no texto.
5. YILMAZ, E.; CRASWELL, N.; MITRA, B.; CAMPOS, D. On the reliability of test collections for evaluating systems of different types. SIGIR 2020, Xi'an, 25–30 jul. 2020. **Lido inteiro** (21.684 caracteres). O DOI que aparece no texto (10.1145/1122445.1122456) é o do modelo do editor, não do artigo; o DOI real fica a obter.
6. ALEX, J.; HALL, K.; METZLER, D. Atomized search length: beyond user models. *arXiv*, 2022. DOI: 10.48550/arxiv.2201.01745. **Preprint, sem revisão por pares.** Lido em parte: resumo, introdução, trabalhos relacionados e seção 3 (definição). Não lido: resultados e apêndices. Uso só a definição.
7. ZOBEL, J. How reliable are the results of large-scale information retrieval experiments? SIGIR '98, Melbourne, 1998. Lido: 0 a 39.286 de 46.093 (até o início da seção 6). Não lido: o fim da seção 6 e as conclusões. DOI não obtido do registro.

## 9. Encontradas e não lidas, sem uso no argumento

- **Cooper (1968)**, *American Documentation*, DOI: 10.1002/asi.5090190108: o Consensus não tem texto completo. A definição de Cooper entra só como relatada em \[1] e \[6].
- **Bollmann e Raghavan (1988)**, SIGIR, DOI: 10.1145/62437.62457: acesso aberto, mas o Consensus não guarda o texto.
- **McSherry e Najork (2008)**, ECIR, DOI: 10.1007/978-3-540-78646-7_38: o OpenAlex indica que não há cópia aberta. As métricas com empate entram como relatadas em \[2].
- **Buckley, Dimmick, Soboroff e Voorhees (2007)**, *Bias and the limits of pooling for large collections*, DOI: 10.1007/s10791-007-9032-x: o Consensus não guarda o texto. O que se sabe dele nesta nota vem de \[5].
- **Moffat (2022)**, *IEEE Access*, DOI: 10.1109/access.2022.3211668: lido de 0 a 39.182 de 100.989 caracteres; essa parte é sobre escalas de medida e não trouxe o comprimento esperado. Não usado.
- Não lidos, de acesso aberto no Consensus: Agata et al. (1998), sobre o comprimento esperado em motores de busca; de Vries et al. (2004); Lipani et al. (2016), sobre os relevantes solitários no *pool*; Arabzadeh et al. (2022), *Shallow pooling for sparse labels*; Voorhees, Soboroff e Lin (2022), sobre coleções antigas e modelos neurais; Guo et al. (2026), sobre o desempate como parte do protocolo (*preprint*); Hersh et al. (2001), sobre o booleano com usuários reais.

**Busca web, em complemento:** só a consulta ao OpenAlex para saber se há cópia aberta de McSherry e Najork. Nenhuma fonte do argumento veio da web.
