# Backlog

Fonte única do que falta. Atualizado a cada sessão de trabalho.

As pendências **não** são repetidas em `docs/projeto.md` nem na especificação de
requisitos: os dois apontam para cá. Lista duplicada envelhece em um dos lados e
ninguém descobre qual.

Última revisão: 15/12/2026.

**Prazo e prioridade, pelo autor em 08/12.** O TCC I terminou no fim de 2026.2:
não tem entrega formal, e a orientação lança a nota no sistema acadêmico
(reunião de 01/12). O TCC inteiro, com o TCC II e a defesa, termina por volta
de julho ou agosto de 2027. A prioridade é o desenvolvimento, e o texto sai dele
à medida que as coisas ficam prontas. O cronograma serve para entregar no prazo
e para ter o conteúdo dos congressos e da revista visados.

**Desenvolvimento retomado em 14/12, pelo autor.** Ele esteve pausado de 08/12
a 14/12, por cota. O atrasado da pausa entra no cronograma até 22/12: a página
do cronômetro da sessão do R3 (C19), a comparação com busca por palavra (C31) e
as grafias da lista do tribunal (D19).

**Chave do julgamento aberta em 14/12**, logo depois que o autor terminou o
julgamento do *pool*, como decidido em 08/12. **O R1 saiu inconclusivo, com
sinal a favor do Arctic:** precisão no top-10 de 0,586 contra 0,501 do BM25,
diferença de +0,084, intervalo de 95% de [+0,040; +0,128], p = 0,0007. Para
aceitar, o limite inferior teria de passar de 0,05. Ver
`TCC/validações/2026-12-14-r1-julgado.md`. A orientação vê critério e
resultado juntos na reunião de 22/12.

## Como ler

Cada item diz **quem resolve**, porque isso determina o que pode andar em
paralelo e o que está bloqueado em outra pessoa.

| Dono | Significado |
|---|---|
| Autor | Trabalho técnico, sem dependência externa |
| Fonte de domínio | Depende da servidora do setor de licitações |
| Orientação | Depende da orientadora |
| Instituição | Depende de secretaria, colegiado ou calendário |
| Externo | Depende de terceiro sem compromisso conosco |

Estado: `aberto`, `em andamento`, `bloqueado`, `fechado`.

---

## Caminho crítico

O que destrava mais coisa adiante, em ordem.

| # | O que | Dono | Estado | Destrava |
|---|---|---|---|---|
| C1 | ~~Medir volume, ritmo de publicação e formato das descrições da base pública~~ | Autor | fechado em 05/11 — uma semana de pregão eletrônico no Pará: 5.116 itens, mediana de 77 caracteres, 94 unidades, 16,4% com orçamento sigiloso. Nota em `TCC/validações/2026-11-05-medicao-exploratoria-da-base-publica.md` | Decisão A3, e dimensiona o índice |
| C2 | ~~Montar o conjunto de avaliação a partir dos relatórios de cotação já recebidos~~ | Autor | **fechado em 24/11** — três relatórios lidos, gabarito resolvido no PNCP e partição congelada: 92 itens de ajuste e 139 de medição, com o resumo gravado em `TCC/decisões/2026-11-24-limiares-de-aceitacao-r1-r2.md`. O gabarito foi regerado em 04/12 com as chaves novas. Ver `TCC/sessões/2026-11-26.md` | Decisão A2, que é a que mais afeta o resultado |
| C3 | ~~Levantar candidatos a modelo de representação e rodar a bateria contra C2~~ | Autor | **fechado em 05/12** — a bateria rodou na partição de ajuste, com 92 itens. Recall\@10: Arctic 0,0861, E5 0,0461, EmbeddingGemma 0,0403, BM25 0,0326 e Serafim 0,0203. O Arctic é o finalista; a diferença dele para o BM25 foi 0,0535, com intervalo de 95% de 0,013 a 0,099. A medição rodou só com o Arctic e o BM25, para o R1 julgado (C23). **A tabela de comparação dos quatro modelos com intervalos saiu em 14/12**, do JSON gravado, sem rodar nada de novo. Só o Arctic se separa do BM25. Contra os outros três modelos, o Arctic fica acima em cada comparação, mas a separação do Gemma não resiste à correção de Bonferroni. A tabela está na validação de 05/12. Ver `TCC/validações/2026-12-05-rodada-de-ajuste-da-bateria.md`. Histórico: **modelos escolhidos pelo autor em 03/12:** o E5 contra o Arctic-M v2.0, o EmbeddingGemma-300m e o Serafim-100m-IR. O Arctic roda num ambiente separado, com o `transformers` 4.57. Ver `TCC/decisões/2026-12-03-modelos-da-bateria.md`. Falta rodar a bateria. **Escopo dado pela orientação em 01/12:** o E5 contra mais dois ou três modelos, "máximo três". A orientação vê a comparação como contribuição do artigo. Alvo do autor: meados de dezembro. O custo por modelo está em C20. **Vazão medida em 01/12 no Colab**, numa placa L4: E5 586 itens/s, Arctic 390, EmbeddingGemma 234, Serafim 601, e os reservas Granite-311m 705 e Granite-97m 2.137. Dois achados para a escolha: o Arctic só roda com o `transformers` 4.x, e não com o 5.x do sistema, o que foi provado por troca única; e o Serafim corta a entrada em 128 tokens. **Medido em 03/12:** passam disso 13% das descrições públicas, 7,7% dos itens do gabarito e 1 das 231 consultas. O corte foi mantido por decisão do autor. Detalhe em `TCC/sessões/2026-12-01.md` | Fecha A2 |
| C4 | ~~Escrever a seção de resultados esperados~~ | Autor | **fechado** | R1 a R8 escritos, um indicador cada; os limiares ficam em C11 |
| C5 | Sessão de julgamento às cegas com a fonte de domínio | Fonte de domínio | aberto — **adiada para o início do TCC II** (decisão do autor, 24/11), junto com a observação de uso. **Antecipada em parte em 05/12 (C23):** a servidora julga às cegas uma amostra de cerca de 100 pares do *pool* do R1 em 06/12, e fixa antes as três regras do guia de julgamento. **Sessão feita em 06/12**: 104 respostas de 105 pares, registradas em `dados-dominio/`. Em dois pares, uma pergunta do autor veio antes da resposta final dela, e as regras foram perguntadas depois do julgamento. Isso abriu a C28 e a C29. Relato em `TCC/requisitos/` | **Condição** para a medição ter conclusão nos dois sentidos |
| C6 | ~~Escrever o roteiro da sessão de observação do banco de preços~~ | Autor | **roteiro escrito em 14/12 e desenho decidido em 15/12 (C33)**. A observação acontece na sessão do R3, sem tocar no que é cronometrado: silêncio nos itens "como hoje", com o autor anotando entre um item e outro; o corte em dez relatado também nos itens "com o sistema", pela contagem da página; depois do último item, fora do relógio, o palpite de preço de cerca de 20 itens já cotados, para medir o erro na régua do R2; buscas de teste no banco e perguntas gerais no fim, com áudio só nelas. O roteiro, com o que ela já respondeu e o que está aberto, fica em `TCC/requisitos/`, que não é versionado. **Texto:** a observação entrou na metodologia em 15/12, no lugar da pendência. Ver `TCC/decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos.md` | Sessão de janeiro, junto com a do R3 (C19) |
| C7 | ~~Decidir a classificação da pesquisa~~ | Autor | **fechado 15/10** | DSR adotada. Abre C10 a C13 |
| C10 | ~~Escrever a subseção de classificação da pesquisa~~ | Autor | **fechado 15/10** | Classificação, ciclos, posicionamento e contribuição escritos |
| C11 | **Fixar limiar de aceitação de cada resultado esperado, antes de medir** | Autor | **fechado para R1 e R2 em 24/11**: Recall\@10, margem de 0,05 contra o BM25 ajustado, empate só em ±0,08, R2 como curva com linha de base só-preço. Ver `TCC/decisões/2026-11-24-limiares-de-aceitacao-r1-r2.md`. R3 a R8 vêm com as medições deles **Mudança de 05/12 (C23):** o R1 passa a ser decidido pela precisão no top-10 julgada, com a mesma margem e a mesma faixa de empate; o Recall\@10 fica como diagnóstico. Ver `TCC/decisões/2026-12-05-r1-por-precisao-julgada.md` | Exigência da classificação adotada; muda a ordem de trabalho |
| C15 | Fixar os limites de faixa de comparabilidade do RF23, hoje provisórios (0,80 e 0,60), num subconjunto de ajuste e antes de medir | Autor | aberto — a partição foi decidida em 24/11: 40% de ajuste e 60% de medição, por item, congelada por resumo antes de rodar. **Evidência de 01/12:** com o E5, os 20 candidatos de um item de teste ficaram entre 0,89 e 0,90, todos na faixa alta, e com preço esperado dois itens não comparáveis subiram para 8º e 9º. O cosseno do E5 se concentra entre 0,7 e 1,0 (página do modelo, pergunta 3): com ele, um limite fixo de 0,80 não separa nada | Parte de C11: limite escolhido olhando o resultado invalida a medição |
| C16 | Explicar no texto a decisão do RF23 e incorporar as emendas ao protocolo. Na arquitetura: a ordenação por faixa, a proximidade pelo logaritmo da razão e por que não um escore único. Na metodologia: P1, o R2 como curva; P2, o preço esperado antes dos candidatos na C5; P3, o preço visível ou oculto sorteado por item. **A justificativa é o que sustenta a escolha diante da orientação e da banca**, então cada afirmação aponta a fonte ou declara que é inferência Na exibição: o fator de proximidade com duas casas, e por que dois fatores iguais na tela podem diferir na ordem (nota de 03/11). | Autor | aberto | Texto e roteiro de C6. Decidido em 28/10. A orientação lê a decisão no texto, sem aviso à parte (autor, 08/12) |
| C17 | ~~Decidir como a bateria trata escores empatados~~ | Autor | **fechado em 26/11** — valor esperado sobre as ordens dos grupos empatados no R1; no R2, desempate sorteado de novo na lista inteira em cada sorteio de ruído, antes do corte nos 20; vale também para a linha de base só-preço e a partição fácil/difícil. Ver `TCC/decisões/2026-11-26-empates-na-avaliacao.md` | Parte de C11: o arnês muda antes da medição |
| C18 | **Decidir se item com descrição idêntica à de um preço escolhido conta como relevante** | Autor, com a orientação | aberto, **sem urgência desde 05/12**: não pesa no R1 que decide, porque o julgamento é por descrição; só o Recall\@10 diagnóstico depende dela, e até decidir ele segue a regra atual, com a descrição idêntica contada como distrator. Histórico: aberto desde 26/11 — hoje conta como distrator, e com grupos de até 1.796 descrições idênticas o Recall\@10 fica limitado por construção. É definição de relevância, e muda o gabarito; toca a contribuição declarada, que é o protocolo que corrige o viés do gabarito. Precisa de pesquisa própria antes de ir ao Rafael. **Medido em 04/12 na escala nacional, na partição de ajuste:** os grupos de descrição idêntica que contêm relevantes têm mediana 1 e máximo 256, e o teto do Recall\@10 é 0,94. O limite por construção existe, mas não é o que derruba o R1 (ver C23) **Desde 05/12, deixa de pesar no R1 que decide:** o julgamento é por descrição, e a descrição idêntica recebe o mesmo julgamento. Segue valendo para o Recall\@10 diagnóstico | Interpretação do R1; separado de C17 de propósito |
| C19 | ~~Conciliar o teste com a usuária com o R3 e o R4 da Tabela 8~~ | Autor | **decidido pelo autor em 08/12**, com a [pesquisa](../pesquisas/protocolo-do-teste-de-tempo.md); vai à orientação em 22/12, porque muda o que é medido. O esforço é medido em duas partes. **A sessão decide o R3:** num fim de semana do início de janeiro, fora da prefeitura, ela refaz de 30 a 40 itens de processos já encerrados, sorteados meio a meio entre "com o sistema" e "como hoje" dentro de cada processo, cada item decidido uma vez, com o tempo de decisão e os candidatos examinados marcados pelo autor numa página igual nas duas condições, que mostra a descrição de cada item e a ferramenta a usar, tem o cronômetro embutido e exporta os dados, como a página do julgamento; sem gravação de tela. **O teste de campo descreve:** de 5 a 10 cotações reais de janeiro, com a condição alternada por processo inteiro, só o primeiro sorteado na moeda, e o tempo corrido marcado pelo banco de preços ou pelo WhatsApp, sem pausar o relógio. O limiar do R3 foi fixado em 14/12 (C32). **A página de cronômetro e a análise foram integradas em 15/12**, depois de três revisões independentes com ensaio num navegador real: sorteio com semente gravada, tempo ativo sem as pausas, recarga e sono tratados como pausa só quando a página estava de fato fechada ou a máquina dormiu, export cumulativo e a regra de três desfechos da C32. Ficam antes da sessão: o sorteio, que espera a lista de itens pedida à servidora (C34); e duas conferências na máquina e no navegador da sessão, se o relógio monotônico para quando a máquina dorme e um ensaio de 8 minutos com outra janela por cima da página. **Texto:** a sessão, o teste de campo e o limiar entraram na metodologia em 14/12, e a linha do R3 na Tabela 8 passou a dizer itens sorteados entre as condições. A recomendação muda se o banco registrar o instante de cada preço incluído. Ver `TCC/decisões/2026-12-08-protocolo-do-teste-de-tempo.md` | Teste de janeiro; texto do capítulo 5 |
| C20 | ~~Desenho de execução da bateria nacional~~ | Autor | **fechado em 05/12** — os vetores dos quatro modelos foram calculados no Colab e conferidos; a busca exata em numpy e a réplica vetorizada do BM25 estão no arnês nacional; a rodada de ajuste e a medição do R1 rodaram em 05/12. Histórico: aberto desde 01/12. **A coleta terminou em 03/12:** 1.264.749 compras, 16.408.810 itens públicos e 9.929.946 descrições distintas, com a janela inteira conferida e completa (ver `TCC/sessões/2026-12-03.md`). Medido em 01/12, antes do fim: o espaço de busca deve chegar à ordem de 16 milhões de itens; o índice do E5 rodou a 68 itens/s, cerca de 65 h por modelo. **Diagnóstico da noite de 01/12:** o modelo ocupa 91% do tempo do índice, e a vazão dele cai de ~200 itens/s, com a máquina fria, para 40 a 70 itens/s em poucos minutos de carga contínua. A causa provável é térmica, num MacBook Air sem ventoinha, e não foi provada. 62% dos itens têm descrição distinta. No regime contínuo, ficam ~48 h por modelo, mesmo com um vetor por descrição. Com o Mac rodando quase sem parar, o E5 e mais três modelos levam ~8 dias de máquina, sem folga. Detalhe em `TCC/sessões/2026-12-01.md`. **Decidido em 01/12, depois de um piloto:** os vetores da bateria são calculados no Colab, numa placa L4, a 525 itens/s. São ~7 h e ~16 unidades de computação por modelo do porte do E5, contando o download. Os vetores saíram iguais aos do Mac, com os mesmos 10 vizinhos em 100% das consultas. Sobem só as descrições públicas distintas; as consultas reais e a avaliação ficam no Mac. Ver `TCC/decisões/2026-12-01-vetores-da-bateria-no-colab.md`. Isso resolve o ponto (2), um vetor por descrição distinta: 38% dos itens repetem a descrição de outro, contados em 01/12. Cada coleção ocuparia uns 50 GB em FP32 (A7). **Pontos (1) e (3) decididos pelo autor em 03/12:** busca exata em numpy, sobre os vetores por descrição gravados em disco; BM25 como réplica vetorizada do `BM25Okapi` atual, com contraprova contra o `rank_bm25`; e o Serafim fica em 128 tokens. Ver `TCC/decisões/2026-12-03-execucao-da-bateria.md` e `docs/pesquisas/execucao-da-bateria-busca-exata-e-bm25.md`. O ferramental dos vetores foi integrado em 03/12: exportação de 9.929.067 descrições, codificação em blocos com retomada, verificação e comparação. **Falta, antes de medir:** os vetores dos 4 modelos no Colab; o método de busca exata e o BM25 vetorizado no arnês; e regerar o gabarito resolvido, porque o arquivo de 24/11 usa as chaves antigas (`ano`, `sequencial`) e o `run_benchmark` atual o recusaria. **Andamento em 04/12:** o arnês nacional do R1 está integrado, com a busca exata e a réplica do BM25, e o gabarito foi regerado. Os vetores do E5 estão completos e conferidos, e o Serafim roda desde as 6h59. Um ensaio só com E5 e BM25, na partição de ajuste, levou 4 minutos e 3,6 GB de memória. **Estrato do Serafim decidido em 04/12:** por consulta, conforme algum relevante passe de 128 tokens. Ver `TCC/decisões/2026-12-04-estrato-do-corte-do-serafim.md` | C3 e A2 |
| C21 | ~~Decidir como o R2 é calculado na escala nacional~~ | Autor | **fechado em 04/12** — valor esperado exato sobre as ordens dos grupos de distância igual da linha de base só-preço, dentro de cada um dos 200 sorteios de ruído, como no R1. Ver `TCC/decisões/2026-12-04-r2-na-escala-nacional.md`. Implementado no arnês nacional e usado no ensaio de ajuste de 05/12. Contexto de abertura: A linha de base só por preço reordena o C(q) inteiro, cerca de 14,5 milhões de itens, em cada um dos 200 sorteios de cada item, e isso não roda nesse volume. As saídas possíveis mudam o estimador, embora não o que se estima: o valor esperado exato sob empates, ou o sorteio feito só dentro do grupo empatado na fronteira do 10º lugar. O lado do sistema, que reordena os 20 primeiros pela RF23, não muda. O R1 nacional segue sem esperar por esta decisão | Sem ela, o R2 da bateria nacional não sai |
| C22 | ~~Decidir o texto da consulta: só a especificação, ou nome e especificação~~ | Autor | **fechado em 04/12** — nome seguido da especificação, separados por espaço, quando o nome ainda não aparece nela. Ver `TCC/decisões/2026-12-04-texto-da-consulta.md`. Carregador mudado e consultas recodificadas antes da rodada de ajuste de 05/12. Contexto de abertura: No relatório de cotação, cada item tem um nome no título do bloco e a especificação na coluna "Descrição". A consulta usa só a especificação, e em 103 das 231 consultas o nome não aparece nela. Há consulta que ficou só com a cor do produto. Na partição de ajuste, com nome e especificação, o Recall\@10 do E5 passou de 0,017 para 0,046, e o do BM25 de 0,016 para 0,027. Os vetores das descrições públicas não mudam, só as 231 consultas de cada modelo | Medição do R1; as consultas da bateria |
| C23 | ~~Decidir o que o R1 conclui na escala nacional~~ | Autor, com a orientação | **fechado em 05/12** — o R1 passa a ser decidido pela precisão no top-10 julgada às cegas, sobre o *pool* do finalista e do BM25 na partição de medição, com os limiares do C11 e "não dá para saber" contado como "não". O autor julga o *pool* inteiro e a servidora, uma amostra de cerca de 100 pares em 06/12, com a concordância relatada. O Recall\@10 fica como diagnóstico, com a regra de chão. Ver `TCC/decisões/2026-12-05-r1-por-precisao-julgada.md`. A C26 fechou em 05/12: na P\@10 julgada, empate ou perda refutam o R1. Contexto de abertura: aberto desde 04/12. Na partição de ajuste, o Recall\@10 dos dois métodos fica abaixo de 0,05, menor que a própria margem do C11, mesmo com o C22 resolvido. Não é limite de construção: um oráculo que pusesse as descrições relevantes primeiro chegaria a 0,94, e a C18 pesa pouco, porque a mediana dos grupos de descrição idêntica dos relevantes é 1. Com as consultas atuais, o E5 põe o melhor relevante em torno da posição 1.500, na mediana, entre 14,6 milhões de itens, longe do acaso. Numa inspeção de quatro itens, três tinham entre os primeiros resultados o mesmo produto que ela escolheu, escrito de outro jeito; o quarto era uma consulta cortada (C22). É o viés do gabarito raso que a pesquisa de metodologia já previa, com o rótulo esparso de Arabzadeh e colegas (2022), agora medido. Com valores desse tamanho, o teste do R1 tende a dar empate ou inconclusivo; na partição de ajuste, deu empate. **Pesquisa feita em 04/12** ([nota](../pesquisas/r1-na-escala-nacional.md)): recomenda auditar os falsos negativos no topo, em cerca de 20 itens do ajuste, antes de tocar a partição de medição, e declarar uma regra de chão no C11. Aguarda quatro decisões do autor e da orientação, listadas no §10 da nota. **Posição do autor em 04/12, a levar à orientação na próxima reunião:** (1) regra de chão no C11, com piso igual à margem de empate: se o maior dos dois Recall\@10 ficar abaixo de 0,08, o resultado é "inconclusivo pelo instrumento", e não "empate"; (2) a auditoria começa já, no ajuste, julgada pelo autor às cegas, perguntando se a descrição é o mesmo produto, com os rotulados misturados como controle ([protocolo](../../TCC/validações/2026-12-04-auditoria-de-falsos-negativos-c23.md)); (3) se o julgamento raso passar a decidir, a métrica é a precisão no top-10 sobre o *pool* julgado; (4) Recall\@100, Recall\@1000 e o posto do primeiro relevante entram como diagnóstico pré-registrado. **Auditoria concluída em 04/12** ([nota](../../TCC/validações/2026-12-04-auditoria-de-falsos-negativos-c23.md)): das descrições sem rótulo no top-10, o autor julgou "mesmo produto" 68% no E5 e 60% no BM25. Há falso negativo no topo em 19 dos 20 itens no E5 e em 18 no BM25; na leitura mais estrita, 17 e 15. O critério era menos de 2. O chão vem do gabarito, e a proposta à orientação passa a ser o julgamento raso de um *pool* da partição de medição como o R1 que decide. O julgamento mostrou três situações sem regra (quantidade por embalagem, atributo ausente e medida aproximada), que a servidora precisa fixar antes (C5) | Interpretação do R1; peso do julgamento às cegas (C5) |
| C24 | ~~Decidir se o R2 nacional precisa testar a âncora de preço~~ | Autor, com a orientação | **fechado em 05/12** — o critério pré-registrado do R2 não muda. O TCC II declara que, na escala nacional, o R2 se reduz ao R1, e relata o G(σ) em todos os níveis como o resultado que discrimina. O R2 na partição de medição segue suspenso pela C15. Decidido pelo autor, e vai à orientação na reunião seguinte, como informação. Ver `TCC/decisões/2026-12-05-r2-se-reduz-ao-r1-na-escala-nacional.md`. Contexto de abertura: aberto desde 04/12. No ensaio da partição de ajuste, com três modelos e o Arctic como finalista, a linha de base só-preço teve Recall\@10 de cerca de 0,00001, e nenhum item saiu fácil: ordenar 14,5 milhões de itens só pelo preço não acha o produto. A segunda condição do R2 passa sem separar nada. A terceira, o ganho sobre o BM25 nos itens difíceis, vira o próprio R1 sobre todos os itens. Nessa escala, R2 aceito praticamente se reduz a R1 aceito. A pergunta do R2, se o ganho vem do texto ou só do preço, segue respondida, porque o preço sozinho não acha nada. Nenhuma condição testa se a âncora melhora a ordem. Isso quem mede é o G(σ) pré-registrado, que só é relatado, e o arnês calculava outra conta com esse nome. O conserto foi despachado em 04/12, antes de qualquer medição. No ensaio, o sistema deu o mesmo Recall\@10 em todos os σ, inclusive no oráculo, cerca de 0,005 acima do finalista no R1, com os limites de faixa ainda provisórios (C15). **Recomendação:** manter o critério pré-registrado e declarar no TCC II que, nessa escala, o R2 se reduz ao R1 e o G(σ) passa a ser o resultado que discrimina. Mudar a regra depois de ver o ajuste abriria espaço para escolher o critério pelo resultado. A recomendação muda se a orientação quiser que o R2 mostre que a âncora ajuda; aí entra, antes de medir, a condição G(0,25) com limite inferior acima de zero. Há também um meio-termo que não muda regra: relatar, como descritivo declarado antes de medir, o só-preço restrito aos mesmos 20 candidatos do finalista. **Achado de 04/12, que suspende a recomendação:** com o G(σ) já calculado como foi pré-registrado, o ensaio deu 0,0054 em todos os σ. A âncora não age porque só 3,5% dos 20 primeiros têm a proximidade de preço definida: 94% têm preço, mas só 3,7% têm a mesma unidade do item. A comparação de unidade só ignora maiúsculas e espaços, e "caixas", "caixa" e "cx" contam como unidades diferentes. Ver D11. Antes de resolvê-la, o R2 nacional mede o filtro de unidade quebrado, e não a âncora **05/12:** a D11 fechou com o manifesto de unidades. O R2 só é medido depois dele, com a cobertura relatada; até lá, a partição de medição roda só o R1. Com o vocabulário integrado, o G(σ) é refeito no ajuste com os quatro modelos, e o resultado volta a esta linha. **Resultado de 05/12:** com a unidade resolvida, 61,4% dos 20 primeiros do Arctic têm proximidade definida. O G(σ) foi 0,0036, 0,0038, 0,0037, 0,0015 e −0,0015 de σ = 0 a σ = 1,00. A âncora age e o ganho cai com o ruído, mas 0,0037 equivale a um terço de item em 92, mesmo com a âncora exata. O só-preço seguiu sem nenhum relevante entre os dez primeiros. A recomendação original volta a valer: manter o critério pré-registrado e declarar que, nessa escala, o R2 se reduz ao R1 e o G(σ) é o resultado que discrimina. Fica a hipótese, não medida, de que o efeito pequeno vem de o preço só reordenar dentro da faixa, com os limites provisórios da C15. Ver `TCC/validações/2026-12-05-rodada-de-ajuste-da-bateria.md`. | Interpretação do R2; texto do TCC II |
| C26 | ~~Decidir se a cláusula "empate ou perda não refutam" do C11 vale para a precisão julgada~~ | Autor | **fechado em 05/12** — a cláusula cai para a P\@10 julgada, que passa a ter três desfechos: R1 aceito, R1 refutado por empate ou perda, e inconclusivo. No Recall\@10 diagnóstico, ela continua. Decidido antes de qualquer julgamento do *pool* de medição. Ver `TCC/decisões/2026-12-05-empate-ou-perda-no-r1-julgado.md`. Contexto de abertura: aberto desde 05/12. O C11 diz que empate ou perda não refutam o R1 por causa do viés do gabarito a favor da busca por palavra. Com o julgamento do *pool*, esse viés sai do instrumento, e um empate ou uma perda passam a ser evidência contra o R1. Recomendação: a cláusula cai para o R1 que decide e fica para o Recall\@10 diagnóstico. Precisa estar decidida antes de abrir a chave do *pool* | Leitura do R1 |
| C27 | ~~Decidir como se relata a concordância entre o autor e a servidora no julgamento do R1~~ | Autor | **fechado em 05/12** — proporção de acordo, tabela de concordância das três respostas e κ de Cohen, com intervalo por reamostragem de itens. O κ é declarado como medida da confiança nos pares que os dois julgaram, sem estender ao procedimento. O cálculo já existia no `score_judged_pool`, com as duas tabelas, e não precisa de código novo. Ver `TCC/decisões/2026-12-05-relato-da-concordancia.md`. Contexto de abertura: aberto desde 05/12. O método diz proporção de acordo e kappa de Cohen, com intervalo por reamostragem de itens. A leitura de Artstein e Poesio (2008), fichada em `TCC/papers/`, levantou três pontos. Para inferir a confiabilidade do procedimento, eles preferem π ou α ao κ, que informa a confiança nos dados julgados; na prática, a diferença é pequena e diminui com o acordo e com mais julgadores (p. 571 e 590). Com "não" dominando, o κ pode sair baixo mesmo com acordo alto, e por isso pedem a tabela de concordância (p. 573 e 591). E medir a reprodutibilidade de um procedimento pede três ou mais julgadores independentes, sobre instruções escritas fixadas antes, enquanto aqui são dois (p. 575). Recomendação: manter proporção e κ, acrescentar a tabela de concordância e declarar que o κ mede a confiança nos pares em que os dois julgaram, sem estender ao procedimento. O que mudaria a recomendação: um terceiro julgador. Precisa estar decidida antes de calcular a concordância, não antes da sessão de 06/12 | Leitura do R1 |
| C28 | ~~Decidir sobre quais pares se mede a concordância, depois da sessão de 06/12~~ | Autor | **fechado em 06/12** — mantida a amostra de 06/12, sem os pares P0538 e P0551, em que uma pergunta do autor veio antes da resposta final da servidora; a concordância sai de 102 pares. O autor estava de fone com cancelamento de ruído, tirava só quando ela fazia sinal, escutou no máximo cinco pares e não leu a transcrição. O texto do TCC I não declara desvio de escuta; a exclusão dos dois pares entra numa frase junto do resultado, no TCC II. O autor julga o *pool* inteiro, inclusive os 105 pares, sem ler a transcrição nem o relato da sessão antes de terminar. Ver `TCC/decisões/2026-12-06-amostra-da-concordancia-mantida.md` | Concordância do R1 (C27) |
| C29 | ~~Fixar as regras do guia de julgamento com o que a servidora disse em 06/12~~ | Autor | **fechado em 06/12** — embalagem diferente é não, sempre; atributo omitido é sim, salvo a quantidade da embalagem, que vira "não dá para saber"; "aproximadamente" aceita valor próximo, porque ela aceitou 32 cm para "aproximadamente 30 cm", segundo o autor. O guia, com mais quatro regras tiradas do critério dela, está em `dados-dominio/avaliacao/julgamento/guia-julgamento-r1.txt` e entra na página do autor (139 itens, 2.056 pares). Ver `TCC/decisões/2026-12-06-regras-do-guia-de-julgamento.md`. Contexto de abertura: as três regras foram perguntadas depois do julgamento. **Embalagem:** quantidade diferente não serve; ela aceitou uma unidade a menos "por falta de outro preço", contexto que o julgador cego não tem. **Atributo ausente:** se a demanda não fixa o atributo, ele não pesa; se fixa e o candidato omite, ela aceita, exceto quando o que falta é a quantidade da embalagem, porque aí não se sabe a que o preço se refere. **Medida aproximada:** sem resposta direta; ela disse que, quando quer tolerância, escreve a faixa na demanda. Além das três, ela recusou formato e classe de capacidade diferentes | Julgamento do *pool* do R1 |
| C30 | ~~Tirar do disco local os vetores dos modelos não finalistas~~ | Autor | **fechado em 15/12** — os blocos locais do E5, do EmbeddingGemma e do Serafim foram apagados por ok do autor, depois da C31 nas duas partições e de nova conferência por MD5 contra o Drive (100 arquivos por modelo, nenhuma diferença). Os manifestos ficam no Mac, e o disco livre passou de 79 para 164 GiB. Histórico: cópia no Drive concluída em 08/12 — **direção do autor em 06/12:** os vetores das descrições públicas dos três não finalistas vão para o Google Drive, e só os do finalista ficam no Mac. Cada modelo ocupa 28 GB em FP32, e os três somam cerca de 84 GB num disco de 460 GiB. **Antecipado pelo autor na mesma noite.** Nada que ainda dependa deles fica para trás: o finalista saiu do ajuste em 05/12 (Arctic), a comparação dos quatro modelos está gravada na validação de 05/12, e a medição rodou só com o Arctic e o BM25. Os vetores vão inteiros, sem conversão, para a pasta `TCC-vetores-nao-finalistas` do Drive, com o MD5 de cada bloco conferido contra o Drive. **A cópia local fica, por decisão do autor na mesma noite**, até ele decidir se Recall\@100, Recall\@1000 e o posto do primeiro relevante entram como diagnóstico dos quatro modelos. Era o item (4) da posição do autor na C23, que a decisão de 05/12 não adotou, e é o único uso previsto que ainda precisaria dos vetores. Depois dessa decisão, os blocos locais saem e os manifestos ficam no Mac, para conferir um download futuro, que leva cerca de 1,5 h por modelo. **O envio parou em 06/12, com 1 bloco no Drive.** O Drive recusou os pedidos com `403 rateLimitExceeded`, porque a cota é do projeto do identificador de cliente compartilhado do rclone, e não da conta do autor. **Retomado em 08/12** com identificador de cliente próprio, num projeto do Google Cloud do autor, para a pasta `TCC-vetores-nao-finalistas` do Drive. O bloco da tentativa de 06/12 foi para a lixeira. O script `enviar-nao-finalistas.sh`, na pasta da bateria, continua de onde parar. **E5 conferido no Drive em 08/12**: 102 blocos, nenhuma diferença de MD5. A pasta antiga do Colab, `TCC-bateria-vetores`, que guardava só os blocos 0 a 9 do E5, foi para a lixeira do Drive no mesmo dia, por pedido do autor. **EmbeddingGemma e Serafim conferidos no Drive na mesma noite**: 103 e 102 blocos, nenhuma diferença de MD5 em nenhum dos dois. Os três modelos estão inteiros no Drive. **Os blocos locais só saem do Mac depois de terminado o uso**, pelo autor em 08/12: a C31 mede a posição do primeiro e do último preço escolhido na lista inteira dos quatro modelos, o que precisa dos vetores, e responde em parte à pergunta dos cortes fundos. A cópia local fica até a C31 ser calculada nas duas partições | Espaço em disco para a A7 e para o TCC II |
| C31 | ~~Comparar os modelos com uma busca por palavra exata, como a do banco de preços, sem julgamento cego~~ | Autor | **decidido pelo autor em 08/12**, com a [pesquisa](../pesquisas/busca-exata-como-linha-de-base.md); vai à orientação em 22/12, por acrescentar uma medida ao texto. A busca por palavra entra como linha de base descritiva, sem teste de aceitação. A consulta principal é o nome do item, com todas as palavras, casando a palavra contida, sem acento e sem caixa; a do C22 entra como o outro extremo. Por item: o tamanho do conjunto, a cobertura do gabarito, a fração de itens sem nenhum preço escolhido no conjunto, à parte, e a posição esperada do primeiro e do último preço escolhido, com melhor e pior caso. Para o BM25 e os modelos: a posição do primeiro e do último na lista inteira e o recall no corte igual ao tamanho do conjunto da busca exata. A unidade é a linha de preço, por decisão do autor em 14/12: a de 08/12, a descrição distinta, partia da premissa errada de que o BM25 e os modelos contam posição por descrição, e no arnês eles contam por linha, como o R1. A contagem em descrições distintas sai ao lado, como descritivo. A direção do viés do gabarito, que saiu de buscas por palavra no próprio banco, vai junto de cada número. A chave foi aberta em 14/12, e a comparação roda nas duas partições. **Texto:** o método entrou na metodologia em 14/12, com a citação de Cooper pendente até a leitura da fonte. **Código integrado em 15/12**, depois de duas revisões independentes, com um oráculo que confere a unidade, as fórmulas e o casamento por substring. A execução real exige a contraprova contra o Recall\@10 gravado e lê os parâmetros do BM25 do ajuste. Na partição de ajuste entram o BM25 e os quatro modelos; na de medição, o BM25 e o Arctic, os dois que a medição nacional rodou. **Rodou em 15/12 nas duas partições**, com a contraprova aprovada (diferença máxima 0,0 contra o Recall\@10 gravado). A busca pelo nome, com todas as palavras, acha algum preço escolhido em só 26% dos itens no ajuste e 29% na medição; a consulta completa, em 7%. Quando devolve algo, lendo o mesmo número de linhas ela cobre mais do que qualquer método; o Arctic fica à frente dos outros métodos. Ver `TCC/validações/2026-12-15-busca-por-palavra-simulada.md`. Falta o texto. As perguntas sobre a busca do banco (todas as palavras, acento, palavra contida, ordem) vão como sondas na sessão de janeiro (C33). Ver `TCC/decisões/2026-12-08-busca-exata-como-linha-de-base.md` | Texto do TCC II; cortes fundos (C30) |
| C32 | ~~Fixar o limiar do R3 antes da sessão de janeiro~~ | Autor | **fechado em 14/12** — o R3 é aceito se o intervalo de 95% da razão das médias geométricas do tempo por item, com o sistema sobre como hoje, ficar inteiro abaixo de 0,80, isto é, 20% menos tempo. A regra de três desfechos é a do R1: empate se o intervalo de 90% couber entre 0,80 e 1,25, e perda se o de 95% ficar acima de 1,00. O "sem preço" entra com o tempo até a desistência. A margem é escolha do autor, por custo e benefício, porque a pesquisa não achou número na literatura. A C19 passou da razão das medianas para a das médias geométricas. Com cerca de 35 itens, o R3 só confirma efeito grande, e a simulação está sendo refeita com a regra escolhida. Ver `TCC/decisões/2026-12-14-limiar-do-r3.md`. Contexto de abertura: aberto em 08/12. O limiar é quanto o tempo de decisão por item precisa cair, com o sistema, para o R3 ser aceito, e com que folga no intervalo. A C11 deixou os limiares de R3 a R8 para quando cada medição fosse desenhada, e o desenho do R3 saiu na C19. Precisa estar fixado antes da sessão, como os do R1, para não ser escolhido depois de ver o resultado. Decide o autor, pela ferramenta de perguntas, depois de uma pesquisa curta no Consensus sobre diferença mínima relevante em tempo de tarefa; a orientação vê na reunião de 22/12 ou na seguinte. Não depende de desenvolvimento | Sessão do R3 (C19) |
| C33 | ~~Decidir como a observação do banco de preços convive com a sessão do R3~~ | Autor | **decidido pelo autor em 15/12**; vai à orientação em 22/12, porque diz como se confere o corte em dez do R1 e o nível de referência do R2. Silêncio nos itens cronometrados, nas duas condições, porque falar em voz alta alonga a tarefa e alongaria só os itens "como hoje". Palpite de preço de cerca de 20 itens já cotados, fora do relógio e depois do último item; o erro medido é um limite inferior, porque ela conhece essas cotações. O critério do R2 não muda com o valor observado. **Escolha dos itens do palpite, decidida pelo autor em 15/12:** sorteio com semente gravada entre os 231 itens do conjunto de avaliação, estratificado por relatório, sem os 7 itens que ela julgou em 06/12. A semente foi gravada antes do sorteio, e o **sorteio foi feito em 15/12**: 20 itens, 8 de um relatório e 12 do outro, nenhum do relatório de um item só. A folha da sessão e a âncora da pontuação ficam em `dados-dominio/`, fora do versionamento, e o comando `draw_price_guess_items` as refaz idênticas. Ver `TCC/decisões/2026-12-15-desenho-da-observacao-do-banco-de-precos.md` | Sessão de janeiro (C6, C19) |
| C34 | Pedir à servidora a hora de cada preço no banco e a lista de itens da sessão do R3 | Autor envia; fonte de domínio responde | aberto — decidido em 15/12 que a mensagem vai antes de janeiro, com duas perguntas: se o banco guarda e exporta a data e a hora de cada preço incluído, que é o critério de revisão da C19; e a lista de 30 a 40 itens de processos encerrados mais antigos, fora dos três relatórios do conjunto de avaliação e dos itens julgados em 06/12, com o nome do item e a descrição completa como aparecem no banco, mais unidade e quantidade, sem preços, separados por processo. O nome separado foi pedido pelo autor em 15/12, para a consulta do R3 ser montada como a do R1 (C22). A lista vai para `dados-dominio/` | **Bloqueia o sorteio da sessão do R3**, que precisa de semente gravada antes dela |
| C12 | ~~Declarar o artefato que é a contribuição e o tipo dela~~ | Autor | **fechado 15/10** | Dois níveis declarados; o protocolo de avaliação é a contribuição principal |
| C13 | ~~Declarar a classe de problemas~~ | Autor | **fechado 15/10** | Escrita na metodologia |
| C14 | Conferir a política de declaração de ferramenta de geração em cada veículo | Autor | aberto | Obrigação do veículo; precisa ser verificada antes de submeter |
| C8 | ~~Modelar o processo de licitação em BPMN~~ | Autor | **fechado 18/10** | Raias verticais, página retrato, desenho em TikZ gerado do modelo; geometria e tamanho verificados por teste |
| C9 | ~~Conferir o prazo do simpósio de sistemas de informação~~ | Autor | **fechado 14/10** | Não houve prorrogação; apareceu a trilha de indústria, com prazo em 11/12/2026 |

Sobre C2: foi confirmado em 06/10/2026 que o gabarito pode ser montado do
material já entregue. Os relatórios de cotação trazem, por item, a descrição do
que foi pedido e as descrições dos preços escolhidos com procedência. Medido:
271 itens no total, 231 deles com ao menos um preço reencontrável na base
pública — 85%. **A antiga pendência "planilha de entrada de cotações encerradas"
deixou de existir**, e com ela a afirmação de que sem esse par a avaliação não
existiria.

### Sobre C6: o roteiro que ainda não existe

A sessão de C5 não é entrevista, é **observação de uso** com uma tarefa de
julgamento ao fim. São dois momentos distintos, e o roteiro precisa separá-los.

**Primeiro momento — observar.** Ela abre o banco de preços e cota alguns itens
enquanto narra o que está fazendo. O que se registra é o que hoje não existe em
documento nenhum: que termo ela digitou, quantos candidatos voltaram, quais ela
olhou, **quais descartou e por quê**, e em que ordem aplicou os filtros. O
registro do descarte é o que falta no gabarito atual, e é o produto principal.

**Segundo momento — julgar às cegas.** Apresentar a ela uma lista de candidatos
para alguns itens, misturando resultados de métodos diferentes, embaralhados e
sem indicar a origem de cada um, e pedir que diga quais aceitaria. É o que
corrige o viés descrito em C5 — e precisa ser cego, senão repete o viés com o
sinal trocado.

O que o roteiro precisa resolver antes de ser escrito:

| Questão | Por quê |
|---|---|
| Quantos itens cabem na sessão | Observação é lenta; o número realista define o tamanho da amostra |
| Como registrar sem atrapalhar | Gravar tela, anotar, ou as duas. Interromper a cada descarte muda o comportamento observado |
| Que itens escolher | Precisam cobrir o fácil e o difícil — o item de consumo cotidiano e o de dezoito atributos técnicos |
| Como formular a pergunta do descarte | "Por que não esse?" sugere que havia razão. Pergunta aberta descobre quando não havia |
| De onde vêm os candidatos do segundo momento | Antes da bateria rodar, só há a busca por palavra. Pode ser necessário dividir em duas sessões |

Observação sobre a última linha, que é a que mais pesa: o segundo momento só tem
sentido completo depois que houver pelo menos dois métodos a comparar. O primeiro
momento pode acontecer **agora** e já entrega o registro dos descartes.

### Sobre C5: por que virou condição, e não complemento

Levantado em 06/10/2026, antes de qualquer medição.

Os preços que formam o gabarito foram escolhidos pela servidora **dentro de uma
ferramenta que busca por palavra**. Os relevantes anotados são, por construção,
os que uma busca por palavra alcança. Um método por significado que encontre
item comparável descrito com outras palavras será contado como erro.

| Desfecho na medição | Leitura permitida |
|---|---|
| Busca por significado ganha | Resultado conservador — ganhou em desvantagem |
| Empata ou perde | **Não refuta.** Não se distingue "é pior" de "achou comparáveis que o gabarito não registra" |
| Dois modelos diferem por pouco | Não se lê: com poucos relevantes por consulta, só diferença grande sobrevive |

**Forma que a sessão precisa ter:** reunir os primeiros resultados de todos os
métodos comparados, inclusive a busca por palavra; embaralhar; pedir o julgamento
sem indicar a origem. Julgar os resultados de um método só repetiria o viés com
o sinal trocado.

Decorre daí mais quatro exigências de desenho: busca por palavra é linha de base
obrigatória, sabendo-se que parte em vantagem; a lista curta que ela marca antes
de filtrar deve ser guardada, porque cada relevante a mais estabiliza a
comparação; o teste é pareado sobre os itens, com intervalo, declarando empate
quando for empate; e qualquer limiar é ajustado em subconjunto separado daquele
em que se mede.

~~A avaliação em duas condições, com e sem o preço esperado, não é afetada: ela
compara cada método consigo mesmo.~~ **Corrigido em 28/10/2026.** Isso vale para o
viés da busca por palavra, mas não para o viés de **seleção por preço**. O gabarito
foi montado por quem descarta pelo preço antes de ler a descrição, então o
candidato perto do preço dela está super-representado, e a condição com
estimativa o favorece. As emendas P1, P2 e P3, adotadas na decisão de ordenação
do RF23 (`TCC/decisões/2026-10-28-ordenacao-rf23.md`), tratam disso. A
explicação do viés é inferência, e é testável.

### Sobre C7, C8 e C9: o que a reunião de 09/10/2026 mudou

A orientação leu o texto e não pediu alteração nele. O foco sai da redação e vai
para três coisas.

**C7 — classificação da pesquisa.** O texto não declara a classificação, e a
orientação sugeriu Design Science Research, com estudo de caso como alternativa
mais simples. A razão dada: o trabalho gera um artefato para intervir num
problema real, e DSR descreve exatamente isso; além disso, dá mais força para
aceitação em evento.

Antes de adotar, é preciso saber **o que DSR cobra**: que seções, que rigor de
avaliação, que forma de relatar a contribuição. Adotar uma metodologia é assumir
as exigências dela, e o custo precisa ser conhecido antes da escolha.

**C8 — BPMN.** O argumento da orientação é de público: administração pública e
governo digital falam em "processos", e o diagrama do processo de compras
valoriza o artigo nos dois destinos. A ferramenta indicada foi o Bizagi; o
diagrama precisa ser versionável, então o formato de saída importa.

**C9 — divergência de prazo, fechada em 14/10/2026.** Não houve prorrogação: a
trilha principal venceu em 30/09, com prazo marcado como rígido na própria
chamada. O "até fevereiro" lido na reunião vem do resumo da página inicial, que
diverge da chamada da trilha de novas ideias — ali 22/02/2027 é a **notificação**,
e o prazo de arquivos é 18/12/2026. Essa trilha também exclui graduação em
andamento.

Em compensação apareceu a **trilha de indústria e inovação**, que não estava no
levantamento: submissão em **11/12/2026**, texto de duas a quatro páginas sobre
experiência prática, com estudantes de graduação no público declarado. É o único
formato aberto do evento que acolhe o estágio atual.

**A decisão não é só de prazo.** Pela própria descrição, aquela trilha é vitrine
de experiência e não de contribuição científica — o oposto do que a orientação
recomendou buscar, com o caso concreto de um trabalho recusado por apresentar
sistema. Levar a ela, junto da pergunta sobre o estrato valer para anais
estendidos, que é a mesma dúvida do workshop do simpósio de banco de dados.

### A lacuna da tabela de verificação

Apontada na mesma reunião, e distinta das três acima porque é conserto de texto,
não trabalho novo.

A pergunta de pesquisa promete reduzir esforço sem comprometer conformidade, e o
objetivo específico 5 fala em esforço de triagem, conformidade e usabilidade. A
tabela de verificação **não mede nenhum dos três diretamente** — mede
recuperação, estrutura do documento, valor estimado, desempenho, esforço
residual e trilha.

O argumento de que a melhora é implícita não se sustenta num texto avaliado:
implícito não é medido. Conserta-se acrescentando linhas à tabela.

### Contribuição científica, e por que ela precisa ficar explícita

A orientação foi enfática: evento científico recusa trabalho que apresenta
sistema. Citou um TCC recusado por isso, com os pareceristas perguntando qual
era a contribuição científica.

As três candidatas deste trabalho, nenhuma dependente de o sistema existir:

| Candidata | Por que é científica |
|---|---|
| O viés do gabarito e o protocolo de julgamento às cegas que o corrige | Achado metodológico sobre avaliação de recuperação, não implementação |
| Recuperação sob filtro restritivo em descrição curta e ruidosa | Mediana de seis palavras sobre doze milhões de itens |
| Avaliação em duas condições, com e sem a âncora de preço | Separa compreender o item de já conhecer o preço |

---

## Texto

| O que | Dono | Estado |
|---|---|---|
| ~~Seção de resultados esperados~~ | Autor | fechado — R1 a R8; falta o instrumento de usabilidade |
| Trabalhos relacionados: escrever o quadro com quatro referências citadas | Autor | em andamento |
| ~~Figuras dos diagramas~~ | Autor | fechado — exportadas e guardadas por teste de frescor |
| ~~Reduzir a subseção da pilha tecnológica a uma declaração~~: a orientação dispensou justificar a linguagem (24/10) | Autor | fechado em 06/11 — fica a razão do banco relacional. O teto de 25 páginas deixou de barrar: `TCC/decisões/2026-11-06-sem-teto-de-paginas.md` |
| ~~Diagrama geral de casos de uso no texto; os demais por link ao repositório (orientação, 24/10)~~ | Autor | fechado em 06/11 — o diagrama está na seção de desenvolvimento, e a relação completa em `docs/casos-de-uso/README.md` |
| Resultados no TCC II com teste de aceitação com usuário e estatística descritiva (orientação, 24/10) | Autor | TCC II |
| Fonte publicada para a afirmação sobre municípios de pequeno porte | Autor | bloqueado em pesquisa |
| Reescrever "domínio pouco explorado" como observação até o quadro fechar | Autor | aberto |
| Organização do trabalho, na introdução — escrever por último | Autor | aberto |
| Resumo, palavras-chave e versão em inglês | Autor | aberto |
| Protocolo da medição de persistência da iniciação científica, em detalhe | Autor | aberto |
| Referência primária do modelo de arquitetura em níveis, antes de citá-lo | Autor | aberto |
| Teste de espaçamento vertical no PDF. O `.sty` põe as referências em espaço simples, com uma linha em branco entre elas (guia da UFOPA, §2.4; NBR 6023), mas o conserto entrou sem teste, e nenhum teste de conformidade mede espaçamento vertical, nem o 1,5 do corpo. Uma edição futura do `.sty` pode desfazer a regra sem nenhum aviso | Autor | aberto desde 03/11 |
| Lista de abreviaturas e siglas (elemento opcional da NBR 14724, previsto no guia da UFOPA), com fonte única: as siglas declaradas uma vez, a lista gerada, a expansão automática na primeira menção e um teste que falha se aparecer sigla sem definição ou código sem glosa | Autor | aberto — decidido em 01/12 fazer depois; até lá, a regra da primeira menção é conferida a cada mudança no texto |

### Ritmo de citação, decidido em 06/10/2026

A bibliografia tem catorze entradas; o texto cita duas. O `biblatex` só imprime
o que é citado, então a base pode crescer sem inflar a lista de referências.

A decisão é citar **quatro** nesta semana, e crescer semanalmente. O motivo é
que cada referência citada precisa ser defensável diante da banca, e saltar de
três para catorze de uma vez não é sustentável — nem honesto quanto ao que foi
de fato lido no período.

---

## Desenvolvimento

Aberto pela reunião de 24/10, quando a orientação deu a metodologia por
concluída. Cada item aqui é **o quê**; a ordem e as datas são do plano do ciclo,
não deste arquivo.

| # | O que | Dono | Estado |
|---|---|---|---|
| D1 | ~~Diagrama geral de casos de uso, com cada caso ligado aos requisitos que cobre~~ | Autor | fechado — diagrama e cobertura dos requisitos em `docs/casos-de-uso/`, com teste; no texto desde 06/11 |
| D2 | Documentar cada caso de uso no repositório **quando ele for implementado**, não antes nem depois | Autor | permanente |
| D3 | ~~Protótipo navegável das telas principais, com dados fictícios e layout pronto, antes do modelo de dados~~ | Autor | fechado em 06/11 — da página inicial à triagem e de volta só por links, com o painel do valor estimado |
| D4 | ~~Ambiente local: banco relacional e banco vetorial em contêiner, com a aplicação apontando para eles~~ | Autor | fechado — `code/compose.yaml` e `make up`; a aplicação lê a conexão do `.env` |
| D5 | Conferir que os modelos `.bpmn` abrem na ferramenta indicada pela orientação. Foi afirmado na reunião e não testado: ela não roda no sistema da máquina de trabalho, e raia vertical é o recurso menos uniforme entre editores | Autor | aberto — exige outra máquina |
| D6 | Repositório acessível na entrega: a orientação conta com o link para código e casos de uso | Autor | fechado em 28/10 — repositório público por decisão do autor, depois da auditoria do histórico e da correção do `code/README.md`, conferida num clone novo |
| D7 | Fuso de referência da data de uma pesquisa de preços. O sistema guarda o instante em UTC, mas "a data em que a pesquisa foi realizada", que a RN08 exige reproduzir, depende do fuso em que a data é lida. É **decisão relevante**, porque afeta a trilha de auditoria. Levantada na revisão do dia 03 | Autor | aberto — decidir ao implementar a trilha, pelo protocolo de decisões relevantes |
| D8 | A integração contínua roda só a suíte do texto. A de `code/` precisa entrar como portão obrigatório. Até 28/10 ela não rodava nada: o workflow disparava em `main`, e a branch do repositório é `master` | Autor | aberto — fase 6 do ciclo de desenvolvimento. O disparo foi corrigido em 28/10 |
| D9 | Endurecimento para implantação: `check --deploy` aponta envio de e-mail, HSTS, SSL e cookies, e não há `STATIC_ROOT`, de modo que os arquivos estáticos só são servidos pelo servidor de desenvolvimento. Precisa de dono **antes** de qualquer implantação, nunca depois | Autor | absorvido pela A8 em 15/12 — o teste de campo expõe o sistema, e o endurecimento decidido para ele cobre estes pontos |
| D10 | ~~Sessão do protótipo em cookie assinado: as decisões de triagem ficam no navegador, assinadas mas **não cifradas**. Serve para dado fictício; antes de qualquer dado real, voltar para sessão no banco, que chega no dia 07~~ | Autor | fechado — a sessão está no PostgreSQL desde que ele entrou; constatado na auditoria da A8, em 15/12 |
| D11 | Conversão de unidade na proximidade de valor do RF23. O protótipo compara a unidade do candidato com a do item por igualdade exata, e unidade diferente deixa a proximidade indefinida. A nota da decisão fala em unidade que "não converte", mas não define conversão: os dados de demonstração só têm pares sem fator, como pacote e unidade. É decisão relevante, porque muda quais candidatos têm proximidade e, com isso, a ordem que o R1 e o R2 medem | Autor | **fechado em 05/12** — manifesto único de grafias por unidade, com as chaves canônicas geradas do catálogo do Compras.gov.br e teste de frescor; a embalagem é unidade própria, e caixa só casa com caixa; grafia não reconhecida é contada e relatada antes do R2; pares de medida pura (grama e quilo, mililitro e litro) ficam abertos até serem contados na base. A RN16 foi reescrita como unidade de fornecimento. Ver `TCC/decisões/2026-12-05-vocabulario-de-unidades.md`. **Código integrado em 05/12**, com revisão independente: o vocabulário reconhece 50,37% das grafias distintas e 96,85% da massa de itens da base, e a proximidade definida nos 20 primeiros do ensaio de ajuste passou de 3,5% para 61,3%. Quatro grafias curtas ambíguas ("lt", "ser", "pte", "tb") ficam não reconhecidas. **Pares de medida pura contados:** 2 entre os 1.840 pares do ensaio, ambos dúzia e unidade, e nenhum de grama e quilo ou mililitro e litro. **Conversão de medida descartada em 05/12**, por decisão do autor: os pares de medida pura quase não aparecem, e a proximidade segue indefinida entre unidades diferentes. Contexto de abertura: aberto — os dados reais já existem; falta medir que pares de unidade aparecem e se há fator na descrição. Em 01/12, a orientação sugeriu guardar, para cada unidade, todas as variações com que ela aparece escrita. No mesmo dia, num item de teste, os grampeadores com a unidade escrita "UN" ficaram sem proximidade e foram para o fim da faixa, abaixo de itens não comparáveis escritos "UNIDADE". **Medido em 04/12 na escala nacional:** a comparação ignora só maiúsculas e espaços, e a RN16, que pede vocabulário fechado, nunca foi implementada. A base pública tem 29.403 grafias distintas de unidade. No ensaio do R2 na partição de ajuste, 94% dos 20 primeiros candidatos do finalista têm preço, mas só 3,7% têm a mesma unidade do item, e só 3,5% ficam com proximidade definida; por isso o G(σ) deu 0,0054 em todos os σ (C24). Uma canonização ingênua, só de plural, abreviatura e acento, levaria a cerca de 57%, numa estimativa exploratória. O R1 não é afetado. Pesquisa em fonte primária pedida em 04/12: se o PNCP ou o catálogo do Compras.gov.br têm vocabulário oficial de unidade de fornecimento. **Ponto de partida da recomendação:** canonizar as grafias da mesma unidade num manifesto único, com teste de cobertura; a embalagem segue como unidade própria, e caixa só casa com caixa, porque converter o conteúdo exigiria ler a descrição. A conversão fica para depois |
| D12 | ~~Formato do preço esperado digitado na triagem~~. Hoje vírgula ou ponto são separador decimal, e qualquer outra forma conta como sem preço, com aviso na tela. Um preço com separador de milhar, como `1.234,50`, é ignorado, e `1.500` vira 1,5 para o sistema e 1500 para quem digitou. É decisão relevante se a servidora digitar o preço esperado no sistema durante a sessão C5, porque um erro de leitura muda a condição "com estimativa" do R2 Achado de 06/11, na mesma linha: depois de atualizar, o campo devolve o valor com ponto, e quem digitou `27,00` passa a ver `27.00` | Autor | **decidido pelo autor em 15/12:** formato brasileiro, com ponto de milhar e vírgula decimal; o que não fecha com o formato, como `1.5` ou `27.00`, é recusado com mensagem. Uma só função lê o preço esperado da triagem e a quantidade do cadastro, e a tela devolve o valor com vírgula. Entra no trabalho do D20, porque a revisão do cadastro achou o mesmo defeito na quantidade. **Integrado em 15/12** com o D20; um milhar com zero à esquerda, como `0.500`, também é recusado. Ver `TCC/decisões/2026-12-15-formato-dos-numeros-digitados.md`. Histórico: aberto — aguardava o roteiro da C5 (emenda P2), que define como o preço esperado é pedido e registrado |
| D13 | Critério de preço discrepante (RF24, RN10) e, com ele, a média saneada da RN09. O § 3º do art. 6º da IN 65/2021 exige critério fundamentado e descrito no processo, mas não diz qual. A média saneada depende desse critério, e por isso não entra no cálculo do dia 06, que implementa só os três métodos do caput. É decisão relevante: muda um requisito e uma regra de negócio | Autor | aberto — aguarda pesquisa do critério, com o Consensus, e a prática da fonte de domínio |
| D14 | Arredondamento do valor estimado. A IN 65/2021 não fixa casas decimais nem regra. Como o valor estimado é teto (RN05), arredondar para cima ou para baixo muda quais propostas ficam abaixo dele. As funções do dia 06 devolvem o valor exato em `Decimal` **Estado do protótipo (03/11):** a tela da triagem exibe os três métodos com duas casas, arredondando meio para cima (`floatformat:2`). Assim, `10,005` aparece como `R$ 10,01` e um valor abaixo de um centavo aparece como `R$ 0,00`, que é o que a RN05 diz que o valor estimado nunca pode ser. As funções e o contexto continuam exatos. | Autor | aberto — aguarda a memória de cálculo do RF25 e a prática da fonte de domínio |
| D15 | Carência para pacotes novos em `code/pyproject.toml` (`[tool.uv] exclude-newer`), hoje em 28/10/2026. A data é um retrato, não uma janela: pacote publicado depois dela não entra, nem por `uv add`. Rotina: toda segunda-feira, mover a data para a segunda anterior, refazer o lock e rodar a suíte. Exceção imediata, por `exclude-newer-package`, só para versão de segurança do Django que toque o que o projeto usa (admin roteado, upload, GIS, cache, sessão ou template) | Autor | rotina parada — a data segue em 28/10, e a atualização de 09/11 não aconteceu. Adiada pelo autor em 08/12 |
| D16 | A tabela de candidatos da triagem tem doze colunas e fica mais larga que a tela de um notebook. Numa janela de 1.470 px, a página só cabe com o navegador em 75%. Resolver junto com a forma final da tela, que a sessão C5 vai exercitar | Autor | aberto |
| D17 | Coletar o preço homologado dos itens (`/itens/{n}/resultados`). A coleta de hoje traz os itens com o preço **estimado** de cada compra; o preço que a IN 65/2021 aceita como referência é o **homologado**, que vem de outro endereço da API (ver `docs/pesquisas/api-pncp-viabilidade-pesquisa-de-precos.md`, §5.2). Pede uma requisição por item, e por isso o tempo de ingestão medido em 05/11 não vale para ela | Autor | aberto |
| D18 | Frequência de indisponibilidade do serviço de consulta do PNCP. A nota `docs/pesquisas/api-pncp-viabilidade-pesquisa-de-precos.md` (§5.1 e item 3 das questões abertas) tem duas observações, de 17 e 18/08, e diz que elas não estabelecem frequência, duração típica nem horário. O texto precisa disso para justificar a coleta assíncrona com cache. A coleta nacional, de novembro a 03/12, registrou tempos esgotados e respostas de erro por hora; se os registros guardarem data, hora e código, eles substituem a medição diária planejada em agosto | Autor | aberto — conferir primeiro o que os registros da coleta guardam |
| D19 | Lista de unidades do tribunal de contas, enviada pela servidora em 08/12, com 78 unidades. **A lista está atual**, pelo autor em 08/12. **O uso, pelo autor:** reconhecer as grafias de unidade que vêm do PNCP, para que um candidato com a mesma unidade escrita de outro jeito não fique sem proximidade de valor. No sistema, unidade diferente não descarta o candidato; só deixa a proximidade indefinida (RF23, D11). Pelo manifesto da D11, 45 das 78 já são reconhecidas. Das 33 restantes, só hora-homem tem chave no catálogo do Compras.gov.br (HOMEM/HORA); as outras são, em sua maioria, grandezas físicas, e algumas podem aparecer no PNCP (semana, hectare, pessoa, quilowatt-hora). Falta contar quantos itens da base usam essas grafias e acrescentá-las ao manifesto, como grafia ou chave do projeto, com teste. É implementação dentro da D11. **Feito em 15/12 e integrado, depois de revisão independente:** as 78 unidades da lista têm chave, sendo a hora-homem a do catálogo e 32 chaves novas do projeto. A regra ficou escrita no manifesto: grafia que nomeia a unidade sem ambiguidade é reconhecida; forma curta com colisão medida fica ambígua, com a medição no motivo (ha, sem, hm, h/m, pes, dl, cub, dh, h/d e s); nenhum mapeamento existente muda. Efeito medido na base: mais 184 grafias reconhecidas, cerca de 5,2 mil itens, e a massa reconhecida passou de 96,86% para 96,89%; nenhuma grafia já reconhecida mudou de chave. Um teste derivado do catálogo do Compras.gov.br acusa quando uma grafia já reconhecida deixa de ser. **Fica aberto, de menor prioridade, o sentido da exportação do RF41:** das 47 unidades de embalagem do manifesto, só 12 estão na lista, e a planilha que veio junto usa cartela em 2 de 150 itens, fora da lista. Perguntar à servidora se o tribunal aceitou cartela e o que ela põe quando a unidade não está na lista. A cópia recebida fica em `dados-dominio/unidades-tcm/` | Autor, com a fonte de domínio | aberto só na pergunta do RF41, que aguarda a servidora; a contagem e o manifesto foram feitos em 15/12 |
| D20 | Tela de cadastro de processo e itens (RF42): descrição resumida, descrição completa, quantidade e unidade de fornecimento do vocabulário fechado. A triagem passa a compor a consulta como a avaliação (C22), com o nome do item seguido da especificação | Autor | decidido pelo autor em 15/12 — **precisa estar pronta antes da sessão do R3**, no início de janeiro, e serve também ao teste de campo. Se não ficar pronta, os itens da sessão entram por um comando de carga. **Implementada e integrada em 15/12**, com o D21 e a D12, depois de duas rodadas de revisão independente. Os processos de demonstração entram pelo comando `load_demo_procurements` e ficam só de leitura. **Falta:** o ok do autor para aplicar no banco do Mac as duas migrações, que só criam tabelas novas, e carregar a demonstração. Ver `TCC/decisões/2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo.md` |
| D21 | Reescrever a busca na triagem (RF43): a primeira busca de cada item usa o texto do item, como no R1; depois a servidora pode reescrever a consulta e buscar de novo, e cada consulta usada fica registrada no item | Autor | decidido pelo autor em 15/12 — entra no mesmo trabalho do D20, porque os dois mexem na mesma função de busca; **precisa estar pronto antes da sessão do R3**. As consultas registradas viram diagnóstico do R3, sem mudar o limiar da C32. **Remover um item não apaga as consultas**, pelo autor em 15/12: elas ficam com uma cópia do texto do item. **Integrado em 15/12** com o D20: nas 231 consultas da bateria, a primeira busca da tela saiu idêntica à da avaliação. Ver `TCC/decisões/2026-12-15-reescrita-da-busca.md` |
| D22 | Guardar as decisões da triagem no banco (RF40): hoje o aceito e o rejeitado de cada candidato ficam na sessão do navegador e se perdem quando ela expira | Autor | decidido pelo autor em 15/12 — com a sessão de 4 h sem uso do endurecimento (A8), um processo triado em vários dias no teste de campo perderia as decisões a cada pausa longa, o que fere o RF40, essencial. As decisões passam ao banco, ligadas ao item cadastrado do D20, em trabalho próprio **depois da integração do D20 e antes do teste de campo**. Resolve também a corrida entre abas achada na revisão do endurecimento. A sessão do R3 não depende disso, porque é feita de uma vez |

**Convenção de citação daqui em diante**, fixada em 24/10: biblioteca usada é
mencionada no texto com link para a documentação técnica dela. Não exige a
leitura integral que vale para artigo — é referência de uso, não de argumento.

---

## Sistema

| # | O que | Dono | Estado |
|---|---|---|---|
| A1 | ~~Linguagem, arcabouço e banco relacional~~ | Autor | **fechado 18/10** — Python, Django, HTMX e PostgreSQL |
| A2 | ~~Modelo de representação das descrições~~ | Autor | **decidido pelo autor em 15/12:** o sistema adota o Arctic, com `transformers==4.57.1` e `sentence-transformers>=5.1,<6`, mais quatro ajustes na classe do modelo (prefixo `query: `, `trust_remote_code`, `config_kwargs`, comprimento máximo de 8.192). A troca é feita com TDD, com a suíte inteira antes de integrar, e um teste confere os vetores contra os da bateria. **Integrada em 15/12**, depois de revisão independente e da correção dos seis achados: o modelo do sistema tem fonte única, com uma guarda que acusa identificador de modelo escrito fora dela, e as 231 consultas da bateria saem com cosseno mínimo de 0,99999988 contra os vetores gravados. O teste falha se o prefixo da consulta estiver errado: com prefixo vazio, o cosseno mínimo cai para 0,69. A coleção da A7 foi construída no mesmo dia, e a tela de pesquisa já busca nela. Ver `TCC/decisões/2026-12-15-modelo-do-sistema.md` e `docs/pesquisas/modelo-do-sistema-arctic.md`. Histórico: **a bateria escolheu o Arctic como finalista em 05/12** (C3). Falta decidir se o sistema em uso adota o Arctic, que só roda com o `transformers` 4.x (o sistema usa o 5.x), e onde isso entra no texto. O índice definitivo depende desta decisão e da A7. **Provisório desde 24/11:** multilingual-E5, com pesos abertos e revisão fixada. Ver `TCC/decisões/2026-11-24-modelo-provisorio-da-busca.md` |
| A3 | Estratégia de atualização da ingestão | Autor | aberto — C1 fechado em 05/11: uma semana do Pará coletada em 49,6 s, sem falha. Falta decidir, e a coleta do preço homologado (D17) muda esse tempo. **Para o corpus da avaliação, decidido em 27/11:** o índice definitivo é construído uma vez, depois da coleta nacional e da A7; durante a coleta, só fatias por data quando for preciso. Ver `TCC/decisões/2026-11-27-indexacao-apos-a-coleta.md`. **Direção do autor para o uso real (29/11):** uma rotina diária, agendada no servidor, coleta o dia anterior, reconstrói e indexa só essa fatia, de modo que os dias novos já estejam no índice quando a servidora usar. Pela média medida, são uns 3 mil compras por dia: dezenas de minutos de coleta e de indexação por noite. Fecha junto com a A8. **A8 decidida em 15/12:** o teste de campo roda no Mac. A A3 está madura e espera o autor: rotina diária no Mac, índice congelado em 03/12 ou atualização manual semanal |
| A4 | Onde reside a geração dos documentos | Autor | aberto — **direção do autor em 01/12**, com a orientação de acordo quanto ao custo: API externa de modelo de linguagem, com modelo barato o bastante para um órgão público, porque modelo local não dá conta da qualidade do texto. Falta pesquisa de custo e de qualidade, e a política de dados, porque o que é enviado sai da máquina. **A escolha do modelo e do custo fica para janeiro ou fevereiro** (decisão do autor, 01/12) |
| A5 | ~~Mecanismo concreto de autenticação~~ | Autor | **fechado 18/10** — o do próprio arcabouço, com o perfil único de 22/09 |
| A7 | ~~Armazenamento da coleção nacional no Qdrant (cerca de 20 milhões de pontos; só os vetores em FP32 somam cerca de 61 GB, e a máquina tem 16 GiB)~~ | Autor | **Revisto pelo autor em 15/12: quantização binária de 1,5 bit com rescore**, `memory: pinned` e sobreamostragem 3 na consulta, medida na própria coleção. Nas 231 consultas da bateria, o Recall\@10 ficou em 0,9957, igual ao do FP32, e a mediana da consulta inédita caiu de 3,2 s para 43 ms. O processo do Qdrant ocupa cerca de 6 GiB entre memória e swap, e a memória disponível da VM não caiu abaixo de 1,8 GiB. O de 2 bits teve recall um pouco maior, com a mesma latência e 0,8 GiB a mais. A coleção já está quantizada. **Levada ao código e integrada em 15/12**, depois de revisão independente: a fonte única declara a quantização, a busca pede o rescore com sobreamostragem 3, e a guarda do código aceita a coleção real, que antes ela recusava. Pelo caminho da tela, que pede 40 candidatos ao Qdrant, a mediana de 20 consultas inéditas ficou em 74 ms. Ver a seção 12 de `docs/pesquisas/armazenamento-da-colecao-nacional.md` e a revisão em `TCC/decisões/2026-12-15-armazenamento-da-colecao-nacional.md`. Histórico: **decidido pelo autor em 15/12:** um ponto por item, vetores FP32 em disco, HNSW padrão com `hnsw_ef` = 200, sem quantização. A medição recomendava um ponto por descrição; o autor escolheu por item, pelo filtro exato no próprio índice e pela unidade da avaliação. O disco foi liberado pela C30 na mesma data. **Construído em 15/12**, a partir dos vetores da bateria, sem recalculá-los: 16.407.644 itens herdaram o vetor da sua descrição, 204 itens com descrição vazia receberam o vetor da passagem vazia, também da bateria, e os 962 itens das modalidades 9 e 12, que ficaram fora da bateria, foram codificados na hora. A carga levou 1 h 49 min, a 2.498 pontos por segundo, e a indexação mais 25 min. A coleção ficou verde, com 16.408.810 pontos, o mesmo total do banco, e ocupa 55 GiB em disco, contra 53,5 GiB previstos pela medição. Antes da carga, 1.000 descrições do banco bateram com as da bateria, e 200 itens recodificados pelo modelo do sistema deram cosseno de pelo menos 0,9999 contra os vetores gravados; depois, uma amostra de 50 itens sorteados do banco conferiu vetor e campos de filtro. Pelo caminho da tela de pesquisa, uma consulta inédita leva 1,8 s de mediana, e uma repetida logo depois, cerca de 0,1 s. **Critério de revisão disparado em 15/12.** A nota de decisão manda passar ao binário de 2 bits com rescore se a mediana sob filtro passar de 100 ms, e a do servidor, na consulta inédita, ficou em 1,5 s, limitada pelo disco: 458 MiB lidos por consulta. O binário de 2 bits pode não caber na VM de 8 GiB, que também roda o PostgreSQL. **O autor autorizou em 15/12 medir** a quantização de 1,5 e de 2 bits na própria coleção, de forma reversível, antes da sessão do R3: RAM, latência e recall contra a busca exata em numpy. Adota-se só se couber na VM e o recall der pelo menos 0,99; senão, a quantização é desligada e a coleção fica como está. Ver a seção 11 de `docs/pesquisas/armazenamento-da-colecao-nacional.md` e `TCC/decisões/2026-12-15-armazenamento-da-colecao-nacional.md` e `docs/pesquisas/armazenamento-da-colecao-nacional.md`. Histórico: aberto desde 26/11 — decidir em dezembro, **por medição**, antes de criar a coleção: busca exata com vetores em disco em FP32 contra quantização int8 com rescore. A quantização pode mudar a busca exata da avaliação, então precisa de pesquisa e número. Em 26/11 o autor manteve a precisão FP32 e o limite de 512 tokens do modelo: o índice é o instrumento do R1, e meia precisão ou truncamento mudariam os vetores |
| A8 | ~~Hospedagem para uso remoto: onde o sistema roda para a servidora usá-lo do computador dela, só pelo navegador~~ | Autor | **decidido pelo autor em 15/12: o Mac com Tailscale Funnel**, a R$ 0, com o TLS terminando no Mac. O teste de campo pode receber orçamento sigiloso real, que fica só no banco do Mac, e o Mac fica ligado o tempo todo durante o teste. **O endurecimento foi decidido pelo autor em 15/12**, em oito pontos: o servidor passa a ser o `waitress` com o `whitenoise`; o preço esperado continua no endereço, com o log de acesso desligado e sem cache; o Funnel fica aberto o tempo todo; o limite de tentativas de login é um atraso crescente por IP, sem trancar a conta; o autor define a senha; a sessão expira com 4 h sem uso; o admin continua sem rota, e não há segundo fator. Ver `TCC/decisões/2026-12-15-endurecimento-e-cadastro-para-o-teste-de-campo.md`. **Falta, antes do teste de campo:** implementar o endurecimento, a começar por exigir login em todas as telas, porque em 15/12 nenhuma tela do sistema pede login; a conta da Tailscale, com o Funnel ligado, que é do autor; e um ensaio de um dia da rede da servidora. A orientação é informada em 22/12, porque é política de dados. Ver `TCC/decisões/2026-12-15-hospedagem-do-teste-de-campo.md`. **Endurecimento implementado e integrado em 15/12**, depois de duas rodadas de revisão independente: login em todas as telas, `waitress` com `whitenoise` (`make serve`, que exige `check-deploy` antes), atraso por IP no login, sessão de 4 h sem uso, senha de pelo menos 12 caracteres e os cabeçalhos de segurança. **Falta agora:** criar a conta do autor com `createsuperuser`; a conta da Tailscale, com o Funnel ligado; e o ensaio da rede da servidora, que precisa conferir pela URL do Funnel que o atraso do login conta o IP do cliente e que um `X-Forwarded-For` mandado pelo cliente não muda a conta. Histórico: **em 15/12 o autor descartou pagar:** a solução tem de ser gratuita ou quase. Se nenhuma opção gratuita servir, o teste de campo roda no Mac do autor, exposto pela Cloudflare. A sessão do R3 é na casa do autor e roda no Mac, sem hospedagem; a A8 serve ao teste de campo de janeiro. Requisitos recalculados com a A7 e preços pagos no complemento 3 de `docs/pesquisas/hospedagem-para-uso-remoto.md`. **Caminhos gratuitos pesquisados em 15/12 (complemento 4):** a recomendação para janeiro é o Mac com Tailscale Funnel, a R$ 0, com o TLS terminando no próprio Mac e sem domínio, mas sem portão de acesso além do login. A alternativa é o Mac com Cloudflare Tunnel e Access, também a R$ 0, que exige cartão no cadastro, a mudança do DNS do domínio para a Cloudflare e abre o tráfego na Cloudflare. O plano B é o teste gratuito do Google Cloud, que cobre cerca de 7 semanas de uma VM de 16 GiB em São Paulo, com cartão. Nenhuma opção gratuita sustenta o servidor de fevereiro a agosto. **Faltavam quatro respostas do autor, dadas em 15/12:** se o teste digita orçamento sigiloso real (política de dados); se o DNS do domínio está na Cloudflare; se aceita cartão sem cobrança prevista; e se o Mac fica ligado nas janelas de uso. Histórico: aberto desde 26/11 — **precisa estar decidido antes das sessões do início do TCC II**. Separar o instrumento de medição (local, FP32 exato, reprodutível) do serviço em uso (hospedado, índice compacto). Perguntas: tamanho do índice nacional em produção (depende de A7: quantização ou disco); onde fazer a carga inicial pesada (máquina local, enviada como *snapshot*) e a atualização diária (servidor); custo (gratuito, VPS barata ou serviço gerenciado), com preço conferido na fonte; e política de dados, porque o que a prefeitura digita pode incluir orçamento sigiloso (Lei 14.133, art. 24) e dados de login (LGPD). Precisa de pesquisa de custo e de uma medição do índice compacto |
| A6 | Proporção entre tipos de processo no setor | Fonte de domínio | aberto — limita o alcance do que se pode afirmar |

**A1 e A5, fechadas em 18/10.** Nota em `TCC/decisões/2026-10-18-pilha-tecnologica.md`.
A escolha não foi precedida de pesquisa comparativa, e isso é deliberado: o que a
metodologia cobra é o registro das alternativas descartadas naquilo que **muda o
resultado medido**. Linguagem e arcabouço não mudam — o mesmo experimento daria o
mesmo número em qualquer um deles. Só o banco relacional tem razão técnica ligada
ao problema, e ela está declarada no texto. A5 cai junto porque autenticação
passa a ser recurso do arcabouço.

### A2 e A3 não bloqueiam o TCC I

Para a qualificação basta o desenho e o método de decisão declarado, que a seção
de arquitetura já faz ao registrar cada decisão como aberta e dizer o que ela
aguarda. Fechar A2 com número é resultado de TCC II.

---

## Questões em aberto que não são tarefas

Decisões que alguém precisa tomar, e que mudam desenho.

### Q1 — Que sentido de "reproduzir uma pesquisa passada" o trabalho entrega?

Há dois, e custam coisas diferentes:

1. **Guardar o resultado.** Salvar o que foi apresentado — candidatos, ordem,
   dados do momento, escolhas. Reconstituir é abrir o registro. Barato.
2. **Reexecutar a consulta sobre o estado antigo do índice.** Exige o índice
   versionado no tempo. Caro, e a literatura resolve isso para busca por palavra,
   declarando a busca por significado como trabalho futuro.

**DECIDIDO em 06/10/2026: forma 1**, guardar o resultado. Decisão do autor, com
dois motivos. O que o órgão de controle cobra — que o preço existia, veio de onde
se diz e estava válido — é inteiramente respondido por ela. E a orientação
recomendou não ampliar escopo, por o trabalho já ser complexo.

A forma 2 fica como **trabalho futuro**, declarada no texto como limite conhecido
do que foi entregue. Não é omissão: a literatura resolve a reexecução no tempo
apenas para busca por palavra, e declara a busca por significado como problema
em aberto. Dizer isso no texto é mais forte que silenciar.

### Q2 — Critério de avaliação da recuperação

Um trabalho correlato brasileiro avalia pela proximidade ao preço homologado.
A prática observada preserva margem acima dele de propósito, porque o valor
estimado é teto. Adotar aquele critério mediria o sistema contra um alvo que o
domínio diz estar errado. **Decidido: não adotar**, e explicar a diferença no
texto.

---

## Dependências externas

| O que | Dono | Estado | Observação |
|---|---|---|---|
| Titulação da orientadora, para a folha de rosto | Orientação | aberto | Pedido mais de uma vez |
| ~~Parecer sobre o texto atualizado, em especial a classificação da pesquisa~~ | Orientação | **fechado em 08/12** — a reunião prevista para 07/11 aconteceu em 10/11, e na de 01/12 a orientação viu o texto atualizado, aprovou o caminho e disse considerar o trabalho de nota máxima. Não houve parecer escrito à parte, e as notas das duas reuniões não registram objeção à classificação da pesquisa | Prometido até 07/11 |
| ~~Informar a orientação da decisão de ordenação do RF23 e das emendas P1 a P3 ao protocolo de avaliação~~ | Autor | **fechado em 08/12, por decisão do autor** — não há registro de aviso à parte, e não haverá: a orientação lê a decisão no texto, que a C16 cobre | Reunião de 07/11 |
| Texto da natureza do trabalho conforme o colegiado | Instituição | aberto | |
| **Datas do calendário acadêmico de 2026.2 e 2027.1** | Instituição | aberto — o TCC I terminou no fim de 2026.2, sem entrega formal: na reunião de 01/12, a orientação disse que lança a nota no sistema acadêmico. Estimativa do autor em 08/12: o TCC inteiro, com o TCC II e a defesa, termina por volta de julho ou agosto de 2027 | Trava o cronograma do texto **e decide quais prazos de publicação servem**: para substituir o TCC, o aceite precisa sair antes da defesa |
| Modelo de TCC usado por orientando anterior | Orientação | em andamento | Pedido de novo em 06/10. Até chegar, segue o alvo atual |
| Designação exata do órgão de controle externo competente | Autor | aberto | Conferir em fonte oficial. Nunca preencher de memória |
| ~~Texto da instrução normativa que ampara a pesquisa de preços~~ | Autor | **fechado 03/11** | Art. 6º da IN SEGES/ME nº 65/2021 lido no DOU; nota em `docs/pesquisas/in-65-2021-metodos-do-valor-estimado.md` |
| Acesso ao artigo correlato de acesso fechado | Externo | bloqueado | Pedido em 24/08, sem resposta. A orientação autorizou usar o resumo, declarando a limitação |
| Modelo em branco de estudo técnico e termo de referência, com marcação do que é fixo | Fonte de domínio | aberto | Incluir o cabeçalho e o brasão em uso: a geração vai usar layout pronto com esses campos (orientação, 24/10) |
| Documento de formalização de demanda ainda não visto em alguma modalidade | Fonte de domínio | aberto | |

---

## Pesquisa

| O que | Dono | Estado |
|---|---|---|
| Quadro dos sistemas existentes que não são literatura | Autor | em andamento |
| Teses e dissertações brasileiras | Autor | em andamento |
| Anais de eventos brasileiros não varridos | Autor | em andamento |
| Ler o artigo de modelo de linguagem para licitação em português | Autor | em andamento — pesa em A2 |
| Oito entradas da bibliografia com verificação pendente | Autor | aberto — cada uma declara o campo que falta |
| Cinco perguntas sobre veículos de publicação | Orientação | aberto — decidem mais que as tabelas de prazo |

---

## Fechados recentemente

Mantidos por um ciclo, para que não voltem por engano.

| O que | Quando | Como fechou |
|---|---|---|
| Versão para celular | 24/10/2026 | Não: só interface web. O setor não usaria |
| Justificar a escolha da linguagem no texto | 24/10/2026 | Não é preciso, segundo a orientação |
| Planilha de entrada de cotações encerradas | 06/10/2026 | Deixou de ser necessária: o gabarito está nos relatórios já recebidos |
| Perfil de usuário: um ou dois | 22/09/2026 | Um só, com autenticação mantida. Decisão registrada |
| O município usa catálogo federal de materiais? | 21/09/2026 | Não |
| Escolha entre persistência vetorial dedicada e extensão do relacional | setembro/2026 | Dedicada, por medição própria sob filtro restritivo |
