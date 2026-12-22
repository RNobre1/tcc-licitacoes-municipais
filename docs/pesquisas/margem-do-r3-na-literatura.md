---
tipo: pesquisa
titulo: "A margem de 20% do R3 na literatura: há fonte que fixe a redução mínima relevante do tempo de decisão por item, e, se não houver, como perguntar a especialistas (C41)"
status: completed
metodologia_tier: L1
source_diversity: 9
primary_source_ratio: 0.90
citation_density: 0.85
triangulation_coverage: 0.60
latency_min: 75
evidence_grades:
  primary_claim: B
  secondary_claim: B
autor: Rafael Nobre de Souza
criado: 2026-12-22
relacionado:
  - TCC/decisões/2026-12-14-limiar-do-r3.md
  - docs/pesquisas/limiar-do-r3.md
  - docs/pesquisas/intervalo-do-r3.md
  - docs/tasks/backlog.md
tags: [pesquisa, avaliação, r3, c41, limiar, margem, tempo-de-tarefa, consulta-a-especialistas]
---

# A margem de 20% do R3 na literatura

> **Como ler.** \[n] é o que a fonte da seção 13 diz; \[Inf.] é inferência minha; \[Sim.] é resultado de simulação: a da nota anterior (`docs/pesquisas/limiar-do-r3.md`) ou a que foi feita em 22/12 para as margens acima de 20%, descrita na seção 6.4. Ao lado de cada fonte, a seção 5 diz o quanto foi lido. Só entram no argumento as fontes lidas inteiras; as lidas pelo resumo ou por trechos aparecem como **relato**, marcadas assim, e não sustentam recomendação. Esta nota pesquisa e recomenda; não decide.
>
> **Busca na web: nenhuma.** Tudo veio do Consensus, na conta paga (plano Pro, 19% do uso do período antes de começar). Os metadados de Anvari e Lakens e de Hemming et al. foram conferidos no registro do DOI (Crossref); o de Fitzpatrick et al., no cabeçalho do PDF do arXiv. Os demais vêm do registro do Consensus e **não foram conferidos** na editora: ficam VERIFICAR.

---

## 1. Contexto

O R3 é aceito se o intervalo de 95% da razão das médias geométricas do tempo de decisão por item (com o sistema / como hoje) ficar inteiro abaixo de 0,80, ou seja, pelo menos 20% menos tempo (`TCC/decisões/2026-12-14-limiar-do-r3.md`). A busca de 14/12 não achou número na literatura, e o texto hoje apresenta a margem como escolha do autor, por custo e benefício (`docs/pesquisas/limiar-do-r3.md`, seção 3.1).

Na reunião de 22/12 a orientação sugeriu dois passos: uma nova busca, com o vocabulário de quem executa a licitação, e, se nada servir, a justificativa por consulta a especialistas com contato direto com o processo. O autor decidiu buscar primeiro trabalhos que reforcem os 20% ou que deem outro número. Só se nada servir vem a consulta, com pergunta aberta e sem citar os 20%. Esta é a primeira passada. As palavras-chave da servidora vêm depois.

Custo de errar: a margem é o que separa *aceito* de *inconclusivo*. Uma margem maior torna o R3 bem mais difícil de aceitar com 35 itens (seção 6.4); uma margem sem justificativa é o ponto mais fácil de atacar na banca.

## 2. Pergunta central

Há fonte que fixe, ou sustente, a menor redução relevante do tempo de decisão por item numa tarefa como a pesquisa de preços do servidor municipal? Se não houver, como perguntar a especialistas para fixá-la antes da sessão, sem ancorar a resposta?

## 3. Subperguntas

| # | Subpergunta | Escopo da busca |
|---|---|---|
| 3.1 | Há fonte que fixe uma redução mínima relevante de tempo para pesquisa de preços, cotação, compras públicas, triagem ou apoio à decisão do servidor? | Consensus: "e-procurement time savings procurement cycle time reduction public sector"; "pesquisa de preços compras públicas licitação tempo da fase preparatória"; "banco de preços pesquisa de preços administração pública estimativa do valor da contratação"; "automated price research tool public procurement time reduction" |
| 3.2 | Há fonte sobre o ganho mínimo que faz alguém trocar a ferramenta que já usa? | Consensus: "minimum time savings required for users to switch software tools status quo bias switching costs"; "Gourville eager sellers stony buyers…"; "how much time saving do users require before adopting a new work tool…" |
| 3.3 | Que reduções de tempo os estudos de compras eletrônicas e de apoio ao servidor relatam? | As buscas de 3.1, mais "generative AI assistance civil servants public administration task time savings field experiment"; "meaningful reduction in task completion time usability…" |
| 3.4 | Se nada fixar o número, como perguntar a especialistas (formato, quantos, agregação, ancoragem)? | Consensus: "eliciting the smallest effect size of interest from experts anchor-based minimal important difference"; "expert elicitation open question anchoring bias…" |

## 4. Metodologia

- **Tier:** L1. Pesquisa de um agente só, para alimentar uma decisão que volta ao autor.
- **Ferramentas:** MCP do Consensus: 10 buscas, cerca de 230 registros triados pelo título e pelo resumo; 3 textos lidos inteiros e 3 lidos por trechos. A busca na web não foi usada.
- **Subagentes:** nenhum.
- **Tempo:** cerca de 75 minutos (aproximado).
- **Revisão adversarial:** não rodou.
- **Critério de leitura.** Li inteiras as fontes que sustentam a recomendação: a da abordagem ancorada \[1], a do protocolo de consulta \[2] e o único experimento com servidores públicos que tinha texto aberto \[3]. O resto entra como relato, pelo resumo.

## 5. Fontes consultadas

| # | Fonte | Tipo | Qualidade | Quanto foi lido |
|---|---|---|---|---|
| 1 | Anvari e Lakens (2021), JESP | primária | alta | **Inteira**: os 65.760 caracteres da versão aceita (PsyArXiv), da introdução à conclusão. PDF em `TCC/papers/anvari-2021-ancora-menor-efeito-de-interesse.pdf` |
| 2 | Hemming et al. (2018), *Methods Ecol Evol* | primária | alta | **Inteira**: os 53.503 caracteres, sem o material suplementar. PDF **não baixado**: a editora barra o download automático (página "Um momento…"); o texto é aberto, e o autor pode baixá-lo pelo navegador |
| 3 | Fitzpatrick et al. (2025), arXiv | primária, preprint | média | **Corpo inteiro** (seções 1 a 5); dos apêndices A a E, só as tabelas de tempo do C.2, por busca de trechos. PDF em `TCC/papers/fitzpatrick-2025-ia-generativa-setor-publico.pdf` |
| 4 | Yu et al. (2026), arXiv | primária, preprint | média | **Trechos**: 4 passagens (seções 2.2 e 3), por busca |
| 5–20 | As demais da seção 13 | primária | variável | **Só o resumo** do registro do Consensus |

## 6. Síntese

### 6.1 Há fonte que fixe o número? (3.1)

**Não encontrei.** Os 60 registros das duas buscas sobre compras eletrônicas e celeridade, os 20 sobre banco e pesquisa de preços e os 20 sobre ferramentas automáticas de preço tratam de três coisas: **determinantes** do prazo, como os do pregão eletrônico na Fiocruz \[14] e os da fase interna no Ministério da Justiça \[15]; **resultados relatados** depois de adotar um sistema (seção 6.3); e **estimativa do preço**, que não é o tempo. Nenhum fixa uma redução mínima relevante de tempo. Também nenhum justifica por que um ganho de tempo de x% seria o ponto a partir do qual vale a pena.

O mais próximo é uma análise de custo e benefício da compra eletrônica para países de renda baixa e média \[16]. Ela mede o benefício pela queda do preço pago, e não pelo tempo do servidor, e só li o resumo. Serve como exemplo do método, e não como número.

\[Inf.] Isso confirma o achado de 14/12 com outro vocabulário. A literatura de compras públicas mede o tempo do processo, em dias entre o edital e o contrato, e não o tempo de decisão por item do servidor na fase preparatória. A escala é outra, e o problema também.

### 6.2 Há fonte sobre o ganho mínimo para trocar de ferramenta? (3.2)

**Há teoria, e não há número para tempo.** A literatura de viés do status quo e de custo de troca explica por que as pessoas resistem a um sistema melhor: custo de transição, incerteza, custo afundado e hábito com o sistema que já usam \[9] \[10] \[11]. Ela mede essas coisas como construtos de questionário, com coeficientes de caminho, e não como um ganho mínimo em minutos ou em porcentagem. Li só os resumos dessas três.

Dois números aparecem, e nenhum serve como margem:

- **"9x"** \[12]. Gourville fala de um descompasso de nove para um entre o que o inovador acha que o consumidor quer e o que ele quer, porque o consumidor supervaloriza o que já tem. É um ensaio na *Harvard Business Review*, sobre produtos de consumo, que não mede tempo. Li só o resumo.
- **Aversão à perda de cerca de 2** \[13]. A meta-análise de 607 estimativas acha coeficiente médio de 1,955, com intervalo de 95% de 1,820 a 2,102. Li só o resumo.

\[Inf.] Os dois apontam na mesma direção: quem já tem uma ferramenta exige um ganho bem maior que o custo de trocar. Converter isso numa porcentagem de tempo por item exige supor quanto "custa" trocar para a servidora, e nenhuma das fontes faz isso. O argumento qualitativo cabe no texto, desde que lido o texto inteiro de \[12] ou de \[13]; o número, não.

\[Inf.] **A margem e a troca de ferramenta não são a mesma coisa.** O R3 mede o tempo de decisão por item na sessão. A troca da ferramenta pesa também o banco de preços comercial que o município já paga, o aprendizado e a confiança jurídica. Uma margem tirada da literatura de troca mediria outra pergunta. A pergunta proposta na seção 6.4 resolve isso porque pergunta pela troca, e não por uma porcentagem abstrata.

### 6.3 Que reduções os estudos relatam? (3.3) — resultado, não limiar

**Resultado relatado não é limiar.** Um estudo que achou 34% diz quanto aquela ferramenta reduziu naquela tarefa, e não quanto precisaria reduzir para importar. A tabela só mostra onde os 20% caem no que outros mediram.

| Contexto | Redução de tempo relatada | Fonte | Leitura |
|---|---|---|---|
| Banco central irlandês, 143 servidores, compreensão de documentos com IA generativa, ensaio pré-registrado | **34%** (50 para 33 minutos, tempo declarado pelo participante, limite de 60) | \[3] | corpo inteiro |
| A mesma instituição, tarefa de análise de dados | **nenhuma diferença** (32,5 contra 33,5 minutos, p = 0,70) e qualidade 12% menor | \[3] | corpo inteiro |
| Escrita profissional com ChatGPT, 453 pessoas, on-line | 40% | \[5] | resumo |
| Atendimento ao cliente, 5.172 agentes | 15% mais casos por hora (produtividade, não tempo por tarefa) | \[6] | resumo |
| M365 Copilot, 6.000 trabalhadores, 56 empresas | documentos 12% mais rápidos | \[7] | resumo |
| Programação com Copilot, tarefa única | 55,8% | \[8] | resumo |
| Compra eletrônica em Bangladesh, 2011–2016 | 15,6 a 19,2 dias a menos no processo inteiro | \[17] | resumo |
| Controle interno no Distrito Federal, indicador do SEI, antes e depois de um método de treino em IA | 18,2% e 50% no tempo médio de tramitação | \[18] | resumo; preprint, estudo de caso |
| 20 órgãos públicos do Peru, IA | 8,7% no tempo de processamento, **percebido** em escala Likert | \[19] | resumo |
| Dispensa por valor numa instituição federal de ensino | 80%, **estimado**, não medido | \[20] | resumo |

\[Inf.] Três leituras:

1. **As reduções variam de zero a cerca de 56%, conforme a tarefa.** No mesmo órgão e com a mesma ferramenta, uma tarefa caiu 34% e a outra não mudou \[3]. Os 20% ficam na faixa baixa e média do que se mediu, e não são um alvo extravagante. Isso não é justificativa: nenhum desses estudos diz que 20% importa.
2. **Tempo declarado e tempo percebido não valem como medida.** Em \[3] o próprio participante anotou o tempo, e os autores dizem que ele pode estar subestimado porque as pessoas exploravam a ferramenta. Em \[19] o ganho é percebido. Em \[4] (trechos) as pessoas previram que a IA economizaria 55,7 s numa tarefa simples, e ela economizou 7,5 s. O protocolo do R3 cronometra o tempo, e esse é um ponto a favor dele.
3. **\[3] é o caso mais próximo**: servidores públicos, uma tarefa de ler e decidir, ensaio sorteado. Mesmo assim, o desenho é entre grupos, com 143 pessoas, e não de caso único.

### 6.4 Como perguntar a especialistas (3.4)

**O que a abordagem ancorada pede, e por que não cabe aqui como foi desenhada.** Pela abordagem ancorada \[1], mede-se o desfecho antes e depois e pergunta-se a cada pessoa se ela mudou "um pouco" ou "muito". A diferença média do grupo que diz "um pouco" é a menor diferença subjetivamente percebida. Isso exige muitas pessoas: os autores dimensionaram 500 participantes só no grupo de "pouca mudança" \[1]. Eles também dizem que a estimativa não se transporta de um contexto para outro: cada pesquisa deve medir a sua \[1]. Quando o efeito que importa não é o que a pessoa sente, mas o que compensa, o próprio texto aponta outra via: custo e benefício, comparando com a mudança esperada sem a intervenção, com a lacuna que se quer fechar e com o custo \[1].

\[Inf.] Com duas pessoas, a servidora e o gestor que coordena equipes de licitação em vários municípios, não há como estimar uma diferença mínima importante no sentido de \[1]. O que se faz é uma **consulta estruturada a especialistas** sobre um ponto de custo e benefício: a partir de quanto a troca compensa. O texto deve chamá-la assim, e não de "diferença mínima importante".

\[Inf.] Uma variante do mesmo artigo, o desenho comparativo, em que a pessoa julga se um objeto é "um pouco" ou "muito" diferente de outro \[1], caberia **depois** da sessão, item a item ("este foi um pouco ou muito mais rápido?"). Serviria como descrição, e nunca como margem, porque viria depois dos dados.

**O que o protocolo de consulta recomenda** \[2]:

- **Quantos.** De 10 a 20 especialistas. A evidência citada mostra ganho pequeno acima de 6 a 12 \[2]. O melhor preditor de bom julgamento é o desempenho anterior em tarefa parecida, e não a experiência ou o cargo, e por isso um grupo diverso costuma igualar ou superar o especialista mais respeitado \[2].
- **Primeira resposta individual e privada.** Ninguém conversa com os outros consultados antes de responder \[2].
- **Formato de quatro passos para quantidades**: o menor valor plausível, o maior plausível, o melhor palpite e o grau de confiança de que o intervalo contém o valor, entre 50% e 100%. Os extremos vêm **antes** do melhor palpite, para não ancorar no palpite \[2].
- **Contra a ancoragem.** Os especialistas ancoram na informação de contexto, até num número irrelevante. O contexto com números só deve ser mostrado **depois** da primeira rodada \[2].
- **Pergunta precisa.** A pergunta diz a unidade, o recorte e as ressalvas, em formato de frequência quando possível. Pelo menos duas pessoas de fora do grupo revisam o texto antes \[2].
- **Discussão e segunda rodada.** A discussão serve para desfazer diferenças de interpretação, e não para chegar a consenso. Depois dela vem uma segunda estimativa, privada \[2].
- **Agregação.** Média aritmética dos limites e dos melhores palpites; um valor extremo só sai se estiver claramente errado. A estimativa de cada especialista é relatada junto com a agregada \[2].
- **Anonimato.** Códigos no lugar dos nomes \[2].

\[Inf.] **Aplicado ao R3**, com as limitações à vista:

- Dois especialistas ficam muito abaixo dos 6 a 12. A consulta justifica a margem pelo juízo de quem faz o processo, mas não dá uma estimativa precisa. O texto deve dizer isso.
- **A independência é parcial.** A servidora participa do estudo e conhece o projeto. Se ela já tiver visto os 20%, a resposta dela está ancorada, e isso deve ser perguntado e registrado. O gestor é a resposta mais independente.
- **O que se pergunta é o ponto de indiferença.** É a pergunta da decisão de 22/12, "a menor redução que faria valer a pena trocar", em minutos, que é a unidade da rotina. A porcentagem sai da conta do autor, e não da cabeça do especialista.
- **A regra de agregação é fixada antes das respostas**, pela mesma razão por que a margem é fixada antes da sessão.

**A consequência que pesa \[Sim.].** A simulação da nota anterior só tinha as margens de 20% e 30%, a de 30% com outra regra, e supunha 6 processos. Por isso ela foi refeita em 22/12, com a regra decidida e o desenho verdadeiro da sessão, 35 itens em dois relatórios. Chance de o R3 sair *aceito*, com σ de 0,5 / 0,8:

| Redução verdadeira | Margem 20% | Margem 25% | Margem 30% | Margem 40% |
|---|---|---|---|---|
| 40% | 46% / 24% | 33% / 17% | 20% / 12% | 4% / 4% |
| 50% | 84% / 47% | 73% / 39% | 57% / 29% | 23% / 14% |
| 60% | 99% / 77% | 97% / 70% | 93% / 60% | 71% / 39% |
| 70% | 100% / 96% | 100% / 93% | 100% / 90% | 99% / 77% |

Com margem de 30%, o R3 ainda é aceito na maior parte das vezes se o sistema cortar o tempo em 60%. Com margem de 40%, só se cortar em cerca de 70%, ou em 60% com pouca variação entre os itens. Isso não é motivo para recusar a resposta, mas o autor precisa saber antes de perguntar. O texto deve trazer o número junto com o que ele significa em poder.

Esses valores usam o intervalo da decisão de 14/12, que sai um pouco estreito. Com o intervalo corrigido, caem até 8 pontos em qualquer das margens. O desenho, as sementes e o intervalo estão em `docs/pesquisas/intervalo-do-r3.md` (C42).

## 7. Afirmações e a sustentação delas

| Afirmação | Fontes | Status | Grau |
|---|---|---|---|
| Nenhuma fonte achada fixa a redução mínima relevante de tempo para esta tarefa | 10 buscas, cerca de 230 registros; [14]–[20] como exemplos | ausência de achado, não prova de inexistência | B |
| A abordagem ancorada exige amostra grande e estimativa própria de cada contexto | [1] | [single], lido inteiro | B |
| Na consulta, os extremos vêm antes do palpite, o contexto com números vem depois da primeira rodada, e a agregação é pela média | [2] | [single], lido inteiro; o artigo cita os testes originais | B |
| As reduções relatadas variam de zero a cerca de 56% conforme a tarefa | [3] lido; [5]–[8], [17]–[19] pelos resumos | [partial] | C |
| A literatura de troca explica a resistência, mas não dá ganho mínimo em tempo | [9]–[13] | [partial], só resumos | C |
| Pessoas superestimam o tempo que a IA economiza | [4] | [single], trechos de preprint | D |

## 8. Alternativas consideradas

| Alternativa | Por que não |
|---|---|
| Usar como margem um resultado relatado, como os 34% de [3] | Resultado não é limiar. Também custaria poder: já com margem de 30%, uma redução verdadeira de 50% é aceita em 57% (σ = 0,5) e 29% (σ = 0,8) das vezes \[Sim.] |
| Usar o "9x" de [12] ou a aversão à perda de cerca de 2 de [13] | Não medem tempo. A conversão exige supor o custo da troca. Só os resumos foram lidos |
| Diferença mínima importante pelo método ancorado de [1] | Exige centenas de pessoas e medidas antes e depois |
| Consulta a 10–20 especialistas, como em [2] | É o ideal do protocolo, mas não cabe no prazo nem no acesso do projeto. Fica como limitação declarada |
| Manter 20% como escolha do autor, sem consulta | É o que vale se a consulta não fechar antes do primeiro item cronometrado. É a justificativa mais fraca, segundo a nota anterior |

## 9. Limitações

- Primeira passada, com o vocabulário do autor e do agente. As palavras-chave da servidora podem achar literatura técnica brasileira, como a do TCU, da Enap ou de revistas de controle, que o Consensus cobre pouco. Os registros brasileiros achados ([14], [15]) não tinham texto pesquisável no Consensus.
- Só três fontes foram lidas inteiras. Toda a parte de "resultados relatados" e de "troca de ferramenta" se apoia em resumos.
- A revisão adversarial não rodou.
- O artigo de Hemming et al. vem da gestão ambiental. O protocolo é geral, segundo os próprios autores \[2], mas não foi testado em compras públicas.
- Ausência de achado em 10 buscas não prova que a fonte não exista.

## 10. Recomendação

**Fazer a consulta (M3 da nota anterior), com a pergunta e a regra abaixo, fixadas antes de qualquer resposta.** Manter os 20% como margem provisória até lá, como já decidido. Nenhuma fonte lida fixa o número, e a literatura indica dois caminhos aceitáveis: custo e benefício, ou o juízo de quem é afetado \[1] \[2]. A consulta dá a segunda justificativa com o custo de duas conversas. No texto, os resultados relatados (seção 6.3) entram só como contexto do tamanho dos ganhos medidos, com a ressalva de que não são limiares.

**A pergunta proposta**, para cada um, em separado, por escrito ou em conversa sem outros presentes, sem mostrar nenhum número antes:

> Pense em um item comum de uma pesquisa de preços que você faz hoje, do momento em que começa a procurar preço para ele até decidir quais preços vão para o mapa.
>
> 1. Hoje, quanto tempo leva um item desses, em minutos? Diga o menor tempo realista, o maior tempo realista e o tempo mais comum.
> 2. Agora imagine uma ferramenta nova que faz o mesmo trabalho, com a mesma segurança para o processo, mas que exige aprender algo novo e deixar o jeito atual. Para trocar de vez, quanto tempo esse mesmo item teria de levar com ela, no máximo?
>    - Abaixo de quantos minutos você **certamente** trocaria?
>    - Acima de quantos minutos você **certamente não** trocaria?
>    - Qual é o seu melhor palpite do ponto em que passa a valer a pena?
>    - De 50% a 100%, quanto você tem certeza de que esse ponto está entre os dois números que você deu?
> 3. Por que esse número? O que pesou?
>
> Depois de responder: você já tinha ouvido algum número de meta para este projeto?

A pergunta 2 traz os extremos antes do palpite e não sugere número \[2]. A pergunta 3 registra o porquê, que é o que o texto vai citar. A última pergunta registra uma ancoragem que já tenha acontecido.

**A regra de agregação** \[Inf.], para o autor fixar antes:

1. Para cada pessoa, a razão de indiferença é o melhor palpite da pergunta 2 dividido pelo tempo mais comum da pergunta 1. A margem individual é 1 menos essa razão.
2. Para combinar as duas, a média geométrica das duas razões, porque são razões, como no estimador do R3. Com duas pessoas, o resultado é igual à média aritmética dos logaritmos, a escala em que \[2] mandaria tirar a média. A margem é arredondada para o múltiplo de 5 pontos mais próximo.
3. Se as duas margens individuais ficarem a mais de 15 pontos uma da outra, há uma conversa só para esclarecer o que cada um entendeu, e depois uma segunda resposta privada \[2]. Se a divergência persistir, vale a média, e as duas respostas são relatadas.
4. As duas respostas individuais vão para o texto ao lado da agregada \[2], sem nome, só com a função de cada um.
5. Se a consulta não fechar antes do primeiro item cronometrado, ficam os 20%, declarados como escolha do autor por custo e benefício, junto com a faixa da seção 6.3 como contexto.

**O que mudaria a recomendação:**

- uma fonte lida inteira que fixe o número para pesquisa de preços ou tarefa equivalente, por exemplo uma vinda das palavras-chave da servidora;
- conseguir pelo menos 6 especialistas, o que permitiria aplicar \[2] quase por inteiro, com duas rodadas e a média dos quantis;
- se a orientação preferir a via do custo e benefício a da consulta, seria preciso estimar em minutos o custo da troca para a servidora;
- se o autor não quiser arriscar uma margem acima de 20%, por causa do poder (seção 6.4), isso precisa ser decidido **antes** de perguntar. Ignorar a resposta depois de recebê-la seria escolher a margem depois de ver o dado.

## 11. Desdobramentos

- [ ] Segunda passada com as palavras-chave da servidora. Candidatas a confirmar com ela: "pesquisa mercadológica", "mapa de preços", "preço de referência", "valor estimado da contratação", "instrução processual", "Painel de Preços", "IN 65/2021".
- [ ] O autor decide a pergunta e a regra de agregação antes de enviar a consulta.
- [ ] Levar a pergunta ao artefato `perguntas-servidora`, se a decisão sair.
- [ ] Baixar pelo navegador o PDF de Hemming et al. (seção 5).
- [ ] Ler inteiros [12] e [13], se o argumento qualitativo da troca de ferramenta entrar no texto.

## 12. Revisão adversarial

Não aplicável: tier L1, sem revisão adversarial.

## 13. Referências

Lidas inteiras ou por trechos (metadados conferidos onde indicado):

1. ANVARI, F.; LAKENS, D. Using anchor-based methods to determine the smallest effect size of interest. *Journal of Experimental Social Psychology*, v. 96, art. 104159, 2021. DOI: [10.1016/j.jesp.2021.104159](https://doi.org/10.1016/j.jesp.2021.104159). Metadado conferido no Crossref. Lido inteiro, na versão aceita do PsyArXiv.
2. HEMMING, V.; BURGMAN, M. A.; HANEA, A. M.; McBRIDE, M. F.; WINTLE, B. C. A practical guide to structured expert elicitation using the IDEA protocol. *Methods in Ecology and Evolution*, v. 9, n. 1, p. 169–180, 2018 (publicado on-line em 2017). DOI: [10.1111/2041-210X.12857](https://doi.org/10.1111/2041-210X.12857). Metadado conferido no Crossref e na forma de citação do próprio artigo. Lido inteiro.
3. FITZPATRICK, T.; KELLY, S.; CAREY, P.; WALSH, D.; NUGENT, R. Assessing Generative AI value in a public sector context: evidence from a field experiment. arXiv:2502.09479, 2025. DOI: [10.48550/arXiv.2502.09479](https://doi.org/10.48550/arXiv.2502.09479). Preprint, sem revisão por pares. Metadado conferido no PDF. Corpo lido inteiro.
4. YU, S.; CHENG, M. et al. The efficiency-gain illusion: people underestimate the rate of AI use and overestimate its benefits on simple tasks. arXiv, 2026. DOI: [10.48550/arXiv.2605.22687](https://doi.org/10.48550/arXiv.2605.22687). Preprint. VERIFICAR. Trechos.

Só pelo resumo (metadado do Consensus, VERIFICAR):

5. NOY, S.; ZHANG, W. Experimental evidence on the productivity effects of generative artificial intelligence. *Science*, 2023. DOI: [10.1126/science.adh2586](https://doi.org/10.1126/science.adh2586).
6. BRYNJOLFSSON, E.; LI, D.; RAYMOND, L. Generative AI at work. *The Quarterly Journal of Economics*, 2025. DOI: [10.1093/qje/qjae044](https://doi.org/10.1093/qje/qjae044).
7. DILLON, E. W.; JAFFE, S. et al. Early impacts of M365 Copilot. SSRN, 2025. DOI: [10.2139/ssrn.5216968](https://doi.org/10.2139/ssrn.5216968). Preprint.
8. PENG, S.; KALLIAMVAKOU, E. et al. The impact of AI on developer productivity: evidence from GitHub Copilot. arXiv, 2023. DOI: [10.48550/arXiv.2302.06590](https://doi.org/10.48550/arXiv.2302.06590). Preprint.
9. KIM, H.-W.; KANKANHALLI, A. Investigating user resistance to information systems implementation: a status quo bias perspective. *MIS Quarterly*, 2009. DOI: [10.2307/20650309](https://doi.org/10.2307/20650309).
10. POLITES, G. L.; KARAHANNA, E. Shackled to the status quo: the inhibiting effects of incumbent system habit, switching costs, and inertia on new system acceptance. *MIS Quarterly*, 2012. DOI: [10.25300/MISQ/2012/36.1.02](https://doi.org/10.25300/MISQ/2012/36.1.02).
11. BURNHAM, T. A.; FRELS, J. K.; MAHAJAN, V. Consumer switching costs: a typology, antecedents, and consequences. *Journal of the Academy of Marketing Science*, 2003. DOI: [10.1177/0092070302250897](https://doi.org/10.1177/0092070302250897).
12. GOURVILLE, J. T. Eager sellers and stony buyers: understanding the psychology of new-product adoption. *Harvard Business Review*, 2006. Sem DOI no registro. VERIFICAR.
13. BROWN, A. L.; IMAI, T. et al. Meta-analysis of empirical estimates of loss aversion. *Journal of Economic Literature*, 2024. DOI: [10.1257/jel.20221698](https://doi.org/10.1257/jel.20221698).
14. GONÇALVES, M. de S.; FIGUEIREDO, P. S. Determinantes dos prazos das compras públicas por meio de pregão eletrônico. *Cadernos Gestão Pública e Cidadania*, 2023. DOI: [10.12660/cgpc.v28.85792](https://doi.org/10.12660/cgpc.v28.85792).
15. MACIEL, G. H. C. de P.; DEL GROSSI, M. E. et al. A eficiência e celeridade nas compras públicas: um estudo sobre os principais fatores de influência. *Revista Controle — Doutrina e Artigos*, 2024. DOI: [10.32586/rcda.v22i2.923](https://doi.org/10.32586/rcda.v22i2.923).
16. BOSIO, E.; HAYMAN, G.; DUBOSSE, N. The investment case for e-government procurement: a cost–benefit analysis. *Journal of Benefit-Cost Analysis*, 2023. DOI: [10.1017/bca.2023.10](https://doi.org/10.1017/bca.2023.10).
17. BLUM, J. R.; DATTA, A. et al. Introducing e-procurement in Bangladesh: the promise of efficiency and openness. World Bank Policy Research Working Paper, 2023. DOI: [10.1596/1813-9450-10390](https://doi.org/10.1596/1813-9450-10390).
18. GOMES, V. S. The main barrier to AI adoption in the public sector is lack of training: how a structured method accompanied productivity gains in two Brazilian government cases. arXiv, 2026. DOI: [10.48550/arXiv.2606.01517](https://doi.org/10.48550/arXiv.2606.01517). Preprint.
19. RODRÍGUEZ SAAVEDRA, M. O. et al. Machine learning and generative AI in administrative processes in Peru: administrative efficiency in the national public sector. *Informatics*, 2026. DOI: [10.3390/informatics13030044](https://doi.org/10.3390/informatics13030044).
20. GALDINO, R. I. dos S. Procedimento gerencial para redução do desperdício de recursos em contratações públicas em uma instituição de ensino. Dissertação, Universidade Federal Fluminense, 2019. Sem DOI no registro. VERIFICAR.

Encontradas e não lidas, sem uso no argumento: O'Hagan (2019), *The American Statistician*, DOI 10.1080/00031305.2018.1518265, sobre protocolos de consulta (texto aberto, não lido por custo); Bojke et al. (2021), *Health Technology Assessment*, DOI 10.3310/hta25370, protocolo de referência para consulta em saúde; Wang et al. (2023), *BMJ*, DOI 10.1136/bmj-2022-073822, escolha da diferença mínima importante; Croom e Brandon-Jones (2007), *Journal of Purchasing and Supply Management*, DOI 10.1016/j.pursup.2007.09.015, compra eletrônica no setor público britânico.

**Lista CAPES**, o que é pago e só entra se o argumento da troca de ferramenta for ao texto: [9] (*MIS Quarterly*), [10] (*MIS Quarterly*), [12] (*Harvard Business Review*), [5] (*Science*).

---

## Registro de versões

| Data | Versão | Mudança | Autor |
|---|---|---|---|
| 2026-12-22 | 0.1 | Primeira passada da C41, sem as palavras-chave da servidora. | Rafael Nobre de Souza |
| 2026-12-22 | 0.2 | Simulação refeita para margens de 25% a 40%; a versão 0.1 afirmava o efeito da margem de 40% sem tê-la simulado. No mesmo dia, refeita com o desenho verdadeiro da sessão, dois relatórios no lugar de 6 processos. | Rafael Nobre de Souza |
