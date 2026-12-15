---
tipo: pesquisa
titulo: "O limiar do R3: como fixar, antes da sessão, a redução de tempo de decisão por item que aceita o resultado (C32)"
status: decidida pelo autor em 14/12 — margem de 20%, médias geométricas, a mesma regra do R1 e o "sem preço" na conta; ver TCC/decisões/2026-12-14-limiar-do-r3.md
criado: 2026-12-14
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - TCC/decisões/2026-12-08-protocolo-do-teste-de-tempo.md
  - docs/pesquisas/protocolo-do-teste-de-tempo.md
tags: [pesquisa, avaliação, r3, c32, limiar, tempo-de-tarefa, caso-único, equivalência]
---

# O limiar do R3

> **Como ler.** \[n] é o que a fonte diz; \[Inf.] é inferência minha; \[Sim.] é resultado de simulação minha, feita fora do repositório. O quanto de cada fonte foi lido está na seção 8, e **nenhuma foi lida inteira**. Esta nota pesquisa e recomenda; não decide.

## 1. Contexto

O R3 é "o sistema reduz o tempo de decisão por item". A sessão de janeiro (C19) tem uma participante, a servidora, e de 30 a 40 itens de processos encerrados. Dentro de cada processo o item é sorteado entre "com o sistema" e "como hoje"; os itens vão em blocos de cerca de cinco, em pares de blocos de ordem sorteada. O tempo é marcado numa página com cronômetro. O limiar precisa existir **antes** da sessão, como os do R1, para não ser escolhido depois do resultado.

## 2. Pergunta

(a) Que diferença mínima relevante a literatura usa para tempo de tarefa? (b) Como tratar a assimetria do tempo e o item "sem preço"? (c) Que intervalo e que regra de três desfechos? (d) Que efeito 35 itens permitem detectar?

## 3. O que as fontes dizem

### 3.1 Diferença mínima relevante (a)

- \[1] \[2] O menor efeito de interesse (SESOI) é definido **antes** de olhar os dados, independe do resultado e deve responder uma pergunta que importe. A justificativa mais forte é objetiva (por exemplo, a menor diferença perceptível); na falta dela, uma análise de custo e benefício. Referência-padrão (Cohen) é a justificativa mais fraca \[1] e favorece "SESOI-hacking" \[2].
- \[2] Em medidas com unidade interpretável, o SESOI deve ser fixado na unidade. Tempo em minutos é interpretável. Outra via é consultar as pessoas afetadas, de fonte independente de quem conduz o estudo (abordagem ancorada, do tipo "diferença mínima importante").
- \[Inf.] **Não encontrei fonte que fixe uma diferença mínima relevante para tempo de decisão por item neste tipo de tarefa.** As buscas devolveram estudos de produtividade com reduções relatadas (por exemplo 21% em ensaio com engenheiros), mas só li o resumo, e o resultado de um estudo não é um limiar. A literatura de diferença mínima importante vem da clínica (por exemplo, melhora mínima de 20% como "vale a pena" em fisioterapia, só pelo resumo). Nenhuma serve de número para este caso.
- \[Inf.] Consequência: o número tem de ser justificado por **custo e benefício** e **declarado como escolha do autor** (e da servidora, se ela responder), com o motivo, e não atribuído à literatura.

### 3.2 Assimetria do tempo e item sem preço (b)

- \[3] Tempos de tarefa e variáveis multiplicativas são assimétricos e se comportam como lognormais; o resumo adequado é a média geométrica, estimativa da mediana, e o efeito entre condições é uma **razão**, e não uma diferença. A razão pareada de lognormais é uma comparação que o texto recomenda para dados pareados.
- \[Inf.] A razão de médias geométricas combina com o enunciado do R3: "reduz em x%" é uma razão. Também faz o efeito depender menos do tamanho do item.
- \[Inf.] **Item "sem preço".** O tempo até a desistência é um tempo observado, mas mede outra coisa (desistir) e é fruto de uma regra dela. Descartá-lo favorece quem desiste mais. Duas saídas: (i) incluí-lo como tempo observado e relatar à parte a proporção de "sem preço" por condição; (ii) excluí-lo e relatar a análise sensível. Prefiro (i) como principal, com (ii) como sensibilidade. Não encontrei fonte sobre isto.

### 3.3 Intervalo e três desfechos (c)

- \[2] Três conclusões a partir do mesmo estudo: o efeito está abaixo do limite inferior do SESOI, dentro dele, ou acima do limite superior; se nenhuma vale, é inconclusivo. A regra usa dois intervalos de confiança de um nível α: o de nível 1−2α (90%, para α = 5%) para a equivalência, e o de 1−α (95%) para a inferioridade e a superioridade. Não há perda de poder para a equivalência por acrescentar os outros dois testes.
- \[1] A equivalência exige rejeitar efeitos tão extremos quanto o limite; se não se rejeita nem a nulidade nem a equivalência, os dados não bastam.
- \[Inf.] **Mapeamento para o R1.** O R3 pode reproduzir os três desfechos do R1: *aceito* quando o intervalo exclui uma redução menor que a margem; *refutado por empate ou perda* quando o intervalo exclui uma redução tão grande quanto a margem; *inconclusivo* nos demais. É o mesmo desenho em termos de razão.
- \[Inf.] **Intervalo.** A unidade é o item e o sorteio é dentro do processo; portanto o intervalo por reamostragem deve respeitar a estratificação (reamostrar itens dentro de cada processo e condição), e o teste de permutação deve trocar o rótulo da condição **dentro de cada processo**, que é o que o sorteio permite \[Inf.]. A literatura de testes de aleatorização em caso único exige que a condição tenha sido sorteada, o que é o caso aqui; não li as fontes (seção 9).

### 3.4 Poder com cerca de 35 itens (d)

Nenhuma fonte lida dá o poder deste desenho. Simulei \[Sim.]:

- tempo lognormal, com desvio-padrão do logaritmo σ de 0,5 e de 0,8; diferença entre processos com desvio de 0,3 no logaritmo; 35 itens em 6 processos, sorteio metade e metade dentro de cada processo;
- intervalo percentil de 90% (95% unilateral), por reamostragem dentro de processo e condição, com 200 reamostragens e 400 repetições por célula (erro de simulação de cerca de ±2 a 3 pontos);
- σ não é dado: não há medida. Por isso as duas colunas.

Resultados, em proporção das 400 repetições (aceito / refutado / inconclusivo):

| Redução verdadeira | Margem 20%, σ=0,5 | Margem 20%, σ=0,8 | Margem 30%, σ=0,5 | Margem 30%, σ=0,8 |
|---|---|---|---|---|
| 0% | 0,01 / 0,55 / 0,44 | 0,02 / 0,34 / 0,64 | 0,00 / 0,80 / 0,21 | 0,01 / 0,51 / 0,48 |
| 20% | 0,13 / 0,09 / 0,78 | 0,11 / 0,09 / 0,81 | 0,04 / 0,31 / 0,65 | 0,05 / 0,24 / 0,72 |
| 30% | 0,34 / 0,03 / 0,63 | 0,21 / 0,04 / 0,76 | 0,12 / 0,12 / 0,77 | 0,11 / 0,11 / 0,78 |
| 40% | 0,67 / 0,00 / 0,33 | 0,39 / 0,01 / 0,61 | 0,39 / 0,02 / 0,60 | 0,24 / 0,02 / 0,74 |
| 50% | 0,92 / 0,00 / 0,09 | 0,70 / 0,00 / 0,30 | 0,80 / 0,00 / 0,21 | 0,45 / 0,01 / 0,55 |
| 60% | 1,00 / 0,00 / 0,00 | 0,89 / 0,00 / 0,11 | 0,97 / 0,00 / 0,03 | 0,77 / 0,00 / 0,23 |

\[Inf.] Leitura: com 35 itens, **só uma redução de 45% a 60% é aceita com folga**, conforme o ruído. Uma redução verdadeira de 30%, boa para a rotina, resulta em *inconclusivo* na maior parte das vezes (63% a 78%). O erro mais provável do desenho é, portanto, *inconclusivo*, e não *refutado*.

## 4. Opções

### (a) Margem

| | Margem | Prós | Contras | Custo |
|---|---|---|---|---|
| **M1** | 20% de redução (razão de médias geométricas ≤ 0,80) | Piso plausível de relevância prática; mais chance de aceitar | Número sem fonte; com σ=0,8 o poder em 30% é de 21% | Baixo |
| **M2** | 30% (razão ≤ 0,70) | Exige efeito claro; mais difícil de contestar na banca como "efeito pequeno" | Exige redução real de cerca de 50% para aceitar com poder razoável (45% a 80%) | Baixo |
| **M3** | Perguntar à servidora o menor ganho por item que a faria trocar de ferramenta, e fixar a margem a partir da resposta (abordagem ancorada \[2]) | É o único caminho que dá justificativa independente do autor \[2] | Uma pergunta a mais a ela; a resposta pode ser vaga | Baixo (uma pergunta) |
| **M4** | Margem em minutos absolutos por item | Interpretável para a servidora | Depende do tempo base, que não é conhecido antes da sessão; ruim para o sorteio por item | Médio |

### (b) Tratamento do tempo

| | Descrição | Prós | Contras |
|---|---|---|---|
| **T1** | Razão de médias geométricas (log), "sem preço" incluído, sensibilidade sem ele | Combina com o enunciado; \[3] | Supõe tempo aproximadamente lognormal; confere-se com o gráfico de pontos |
| **T2** | Razão de medianas (como no protocolo de 08/12) | Simples; não exige log | Com 17 a 18 itens por condição a mediana é pouco estável \[Inf.]; não li fonte que a prefira |
| **T3** | Média aparada | Resistente a extremos | Sem interpretação em razão; não encontrei fonte lida |

### (c) Intervalo e regra

| | Descrição | Prós | Contras |
|---|---|---|---|
| **I1** | Reamostragem estratificada por processo e condição, intervalo percentil de 90%, regra de três desfechos como no R1 | Respeita o sorteio; mesmo formato do R1 | Poucos itens por célula (3 a 4) tornam o percentil irregular |
| **I2** | Teste de permutação pareado por processo, mais o intervalo do I1 | O teste nasce do sorteio, sem suposição de distribuição | O teste dá p-valor e não o intervalo; a regra de desfechos continua sendo a do I1 |

## 5. Recomendação

**M3 se a servidora responder antes da sessão; se não responder, M1 (20%).** **T1, com "sem preço" incluído e a proporção por condição relatada. I1 como regra, I2 como teste complementar.**

Números a fixar:

- **Estimador:** razão de médias geométricas do tempo por item, com o sistema sobre como hoje.
- **Margem:** 20%, ou seja, razão 0,80. Zona de empate: razão entre 0,80 e 1,25 (margem simétrica no logaritmo).
- **Intervalo:** percentil de 90% (95% unilateral), por reamostragem dentro de processo e condição, com 10.000 reamostragens e semente gravada.
- **Desfechos:** *aceito* se o limite superior do intervalo da razão for menor que 0,80; *refutado por empate ou perda* se o limite inferior for maior que 0,80; *inconclusivo* nos demais.
- **Declaração obrigatória no texto:** com 35 itens, só uma redução de cerca de 45% a 60% é aceita com folga, e uma redução de 30% quase sempre dá *inconclusivo* (\[Sim.], seção 3.4). O R3 é, portanto, um teste que **só confirma efeito grande**; um *inconclusivo* com a razão pontual abaixo de 0,80 deve ser lido como "não refuta", com o ponto e o intervalo à vista.

**O motivo.** A margem precisa vir de custo e benefício ou de consulta a quem usa \[1] \[2]; a razão de médias geométricas é a escala natural do tempo \[3] e do enunciado. A regra de três desfechos repete a do R1, o que mantém a leitura uniforme.

**O que mudaria a recomendação:**

- Se a servidora der um número (por exemplo, "menos de 30% eu nem troco"), a margem passa a ser esse número.
- Se o piloto da página mostrar σ do log do tempo abaixo de 0,5 (ou acima de 0,8), o poder da tabela se desloca; vale refazer a simulação com o σ medido no ensaio de três ou quatro itens, e não com meus dois valores supostos.
- Se a sessão render mais de 35 itens (por exemplo 60), o poder sobe; o tamanho do efeito detectável cai com a raiz do número de itens \[Inf.].
- Se a orientação preferir margem de 30%, aceitar-se-á menos, e o *refutado* ficará mais provável.

## Regra decidida (14/12/2026)

Decisão do autor em 14/12: margem de 20% (razão 0,80); razão das médias geométricas, com o sistema sobre como hoje; a mesma regra do R1 aplicada à razão; intervalo por reamostragem de itens dentro de processo e condição; "sem preço" com o tempo até desistir, e a conta sem eles como sensibilidade.

**Regra.** *Aceito* se o intervalo de 95% ficar todo abaixo de 0,80. *Refutado* se o de 90% couber inteiro em [0,80; 1,25] (empate) ou se o de 95% ficar todo acima de 1,00 (perda). *Inconclusivo* no resto.

**Simulação com esta regra** \[Sim.]. Mesmo desenho da seção 3.4 (35 itens, 6 processos, sorteio metade e metade dentro de cada processo, desvio entre processos de 0,3 no logaritmo), com 1.000 repetições por célula e 2.000 reamostragens por repetição; semente 20261214, gerador `numpy.random.default_rng`; intervalos pelos percentis (2,5 e 97,5 para 95%; 5 e 95 para 90%). Cada célula é aceito / refutado / inconclusivo. A coluna "regra anterior" é a minha da seção 5 (aceito se o limite superior do intervalo de 90% for menor que 0,80), calculada **nos mesmos dados simulados**. O erro de simulação é de cerca de ±1,5 ponto.

| Redução verdadeira | Regra decidida, σ=0,5 | Regra anterior, σ=0,5 | Regra decidida, σ=0,8 | Regra anterior, σ=0,8 |
|---|---|---|---|---|
| 0% | 0,002 / 0,120 / 0,878 | 0,004 / 0,491 / 0,505 | 0,005 / 0,056 / 0,939 | 0,007 / 0,326 / 0,667 |
| 20% | 0,069 / 0,034 / 0,897 | 0,104 / 0,106 / 0,790 | 0,076 / 0,008 / 0,916 | 0,104 / 0,103 / 0,793 |
| 30% | 0,236 / 0,007 / 0,757 | 0,297 / 0,025 / 0,678 | 0,141 / 0,005 / 0,854 | 0,201 / 0,049 / 0,750 |
| 40% | 0,545 / 0,000 / 0,455 | 0,634 / 0,002 / 0,364 | 0,333 / 0,000 / 0,667 | 0,416 / 0,008 / 0,576 |
| 50% | 0,911 / 0,000 / 0,089 | 0,950 / 0,000 / 0,050 | 0,553 / 0,000 / 0,447 | 0,649 / 0,001 / 0,350 |
| 60% | 0,996 / 0,000 / 0,004 | 0,998 / 0,000 / 0,002 | 0,828 / 0,000 / 0,172 | 0,884 / 0,000 / 0,116 |

**Custo em poder.** Entre 30% e 50% de redução verdadeira, a regra do R1 aceita de 4 a 10 pontos percentuais a menos que a minha (por exemplo, 40% com σ=0,5: 0,545 contra 0,634; 50% com σ=0,8: 0,553 contra 0,649).

**Dois efeitos que a regra decidida tem** \[Inf.], lidos da tabela:

1. **O empate quase não se prova.** Sem efeito nenhum (0%), o desfecho *refutado* sai em 12% (σ=0,5) e 6% (σ=0,8) das repetições; o resto é *inconclusivo*. Com 35 itens, o intervalo de 90% é mais largo que a faixa [0,80; 1,25], de modo que "empate" só é comprovado quando a amostra é favoravelmente estreita. A perda comprovada também é rara.
2. **Na prática, o R3 tem dois desfechos prováveis: aceito (efeito grande) ou inconclusivo.** Um resultado *inconclusivo* com a razão pontual abaixo de 0,80 deve ser relatado como "não refuta, não confirma", com o ponto e os intervalos à vista.

## 6. Perguntas abertas

1. **À servidora:** qual redução de tempo por item a faria adotar o sistema? Em minutos ou em fração do tempo de hoje?
2. **Ao autor:** margem de 20% ou 30%? A 20% o R3 é mais fácil de aceitar, e mais fácil de contestar.
3. **Ao autor:** o item "sem preço" entra com o tempo até a desistência, como proposto?
4. **Ao autor:** o ensaio de três ou quatro itens pode servir para estimar σ e refazer o poder? (A decisão sobre a margem deve ser fixada **antes** de olhar o tempo de qualquer item que entre na conta.)
5. **Fica fora:** a análise do teste de campo de janeiro, que é descritiva e não tem limiar.

## 7. Verificação feita

- A simulação foi escrita e rodada fora do repositório, com o Python do projeto; não há código novo nele. Não repeti com outra semente. As proporções têm erro de cerca de ±2 a 3 pontos. Os parâmetros (σ, número de processos, desvio entre processos) são suposições minhas.

## 8. Fontes lidas, e o quanto de cada uma

Pelo Consensus. Os metadados vêm do registro e **não foram conferidos no editor**.

1. LAKENS, D.; SCHEEL, A. M.; ISAGER, P. M. Equivalence testing for psychological research: a tutorial. *Advances in Methods and Practices in Psychological Science*, v. 1, n. 2, 2018. DOI: 10.1177/2515245918770963. Lido: caracteres 0 a 39.909 de 44.888, inclusive a seção sobre a justificativa do SESOI. Não lido: o final (exemplos e discussão).
2. ISAGER, P. M.; FITZGERALD, J. Three-sided testing to establish practical significance: a tutorial. *Advances in Methods and Practices in Psychological Science*, 2026. DOI: 10.1177/25152459251412435. Lido: 0 a 39.836 de 66.621 (a regra, o SESOI e a versão por intervalos). Não lido: a parte dos aplicativos, dos exemplos e da discussão.
3. MOTULSKY, H. J.; HEAD, T.; CLARKE, P. B. S. Analyzing lognormal data: a nonmathematical practical guide. *Pharmacological Reviews*, 2025. DOI: 10.1016/j.pharmr.2025.100049. **Só trechos** quando esta nota foi escrita: extraído até o caractere 39.835 de 116.104, e lidos apenas os trechos achados por busca (média geométrica, razão, pareado). **Lido inteiro em 15/12**, com fichamento em `TCC/papers/motulsky-2025-dados-lognormais.md`. A leitura completa traz uma ressalva: o próprio texto diz que é incomum tempos e durações serem lognormais. O texto do TCC não deve afirmar que o tempo é lognormal. Ver `docs/pesquisas/fontes-pendentes-do-tcc1.md`.

## 9. Encontradas e não lidas, sem uso no argumento

- Sauro e Lewis (CHI 2010), média geométrica contra mediana em tempo de tarefa: sem texto aberto no Consensus (só o resumo).
- Anvari e Lakens (2021), *Journal of Experimental Social Psychology*, DOI: 10.1016/j.jesp.2021.104159, abordagem ancorada: extraí o início, mas **não li**; só o resumo.
- Manolov e Onghena (2018), *Psychological Methods*, DOI: 10.1037/met0000133, análise de delineamentos de tratamentos alternados: sem texto aberto.
- Heyvaert e Onghena (2013), *Journal of Contextual Behavioral Science*, DOI: 10.1016/j.jcbs.2013.10.002, e Onghena e Edgington (1994), *Behaviour Research and Therapy*, DOI: 10.1016/0005-7967(94)90036-1, testes de aleatorização em tratamentos alternados: só resumos.
- Rousselet e Wilcox (2020), *Meta-Psychology*, DOI: 10.15626/mp.2019.1630, mediana e média em distribuições assimétricas: só o resumo.
- Paradis et al. (2025), ICSE-SEIP, DOI: 10.1109/icse-seip66354.2025.00060 (redução de 21% do tempo em ensaio com engenheiros); Christiansen et al. (2018), *Journal of Clinical Epidemiology*, DOI: 10.1016/j.jclinepi.2018.05.019 (menor efeito que vale a pena, 20%, em fisioterapia): só os resumos, e de contextos distintos do deste projeto.
- Ortloff et al. (2025), CHI, DOI: 10.1145/3706598.3713671, tamanhos de efeito no CHI: não lido.

**Busca web:** nenhuma.
