---
tipo: paper
autores: ["Ron Artstein", "Massimo Poesio"]
ano: 2008
titulo: "Inter-Coder Agreement for Computational Linguistics"
venue: "Computational Linguistics, v. 34, n. 4, p. 555-596"
tags: [fundamentacao, avaliacao, concordancia, kappa-de-cohen, julgadores, metodologia]
citacao_abnt: "ARTSTEIN, Ron; POESIO, Massimo. Inter-coder agreement for computational linguistics. Computational Linguistics, [S. l.], v. 34, n. 4, p. 555-596, 2008. DOI: 10.1162/coli.07-034-r2."
arquivo_local: "TCC/papers/artstein-2008-concordancia-entre-codificadores.pdf"
verificado: true
---

# Inter-Coder Agreement for Computational Linguistics

> **`verificado: true`, com um campo pendente.** Conferido em 05/12/2026 contra o
> PDF (42 páginas, lido inteiro): dois autores na ordem, título, periódico,
> volume 34, número 4 e páginas 555-596, nos cabeçalhos corridos. O PDF imprime as
> datas de submissão (26/08/2005), revisão (21/12/2007) e aceite (28/01/2008), mas
> não o mês de publicação; por isso a entrada do `refs.bib` não traz o mês, e
> acrescentá-lo exige conferência. O DOI vem do registro bibliográfico, não do
> PDF. As páginas citadas são as da revista.

## Síntese

Artigo de levantamento sobre como medir a concordância entre anotadores de um
*corpus*. Expõe a matemática e as suposições dos coeficientes de concordância:
o *S*, o *π* de Scott, o *κ* de Cohen e o *α* de Krippendorff. Discute o uso em
várias tarefas de anotação e defende que coeficientes ponderados, como o *α*, são
mais adequados a muitas tarefas. A tese de contexto é que a porcentagem de
concordância sozinha não serve, porque parte do acordo acontece por acaso.

**Para este TCC, a fonte é secundária em relação a Cohen (1960).** O trabalho
original do *κ* não foi lido: a SAGE o mantém atrás de proteção de acesso, e a
regra do projeto é só citar o que se leu inteiro. Este artigo descreve o *κ* e
atribui a Cohen a ideia; quem quiser citar o original precisaria lê-lo ou citá-lo
"apud" este artigo.

## Contribuições

- Descrição unificada dos coeficientes que corrigem o acordo pelo acaso, com a
  fórmula comum `(Ao - Ae) / (1 - Ae)` (p. 559) e o que distingue cada um: o modelo
  de acaso (p. 559-562).
- Extensão a mais de dois anotadores e a pesos entre categorias (a partir da
  p. 562).
- Discussão de efeitos que distorcem o coeficiente: viés do anotador e
  prevalência (p. 571-574).
- Discussão de significância, intervalos de confiança e interpretação do valor
  (p. 575-577), e recomendações de prática (p. 590-591).

## Método

Revisão e análise matemática. Usa exemplos numéricos, com uma tabela de duas
categorias e dois anotadores (p. 558 e 560), e revisa estudos de anotação de
discurso, semântica e outros.

## Resultados-chave

- **A fórmula e o acaso.** Todos os coeficientes calculam quanto de acordo se espera
  por acaso (*Ae*) e quanto do acordo possível além do acaso foi observado. A
  diferença entre *S*, *π* e *κ* está só no modelo de acaso: *S* supõe categorias
  equiprováveis; *π*, uma distribuição única para os dois; *κ*, uma distribuição
  própria de cada anotador, estimada pelas suas frequências observadas (p. 560-562).
  Vale sempre *π* ≤ *κ* (p. 562).
- **Por que não usar só a porcentagem.** Ela favorece esquemas com poucas categorias
  e dá valor alto quando uma categoria domina (p. 558-559).
- **Prevalência.** Quando uma categoria é muito comum, o coeficiente pode ser baixo
  mesmo com concordância alta; o teste de confiabilidade passa a ser a capacidade
  de concordar nas categorias raras (p. 573).
- **Qual coeficiente.** Para estimar a confiabilidade de um *procedimento* de
  anotação a partir de um subconjunto anotado por vários, os autores consideram
  mais adequados os coeficientes de distribuição única, como *π* e *α*; o *κ* traz
  informação sobre a confiança nos dados em que os anotadores concordam (p. 571).
  Na conclusão, dizem concordar que *π* e *α* são mais apropriados, mas que a
  diferença entre os coeficientes encolhe quando o número de anotadores cresce, e
  que aumentar esse número é a melhor estratégia (p. 590). A recomendação do *α*
  (p. 591) é para esquemas cujas categorias não são igualmente distintas entre si,
  o que não é o caso de um rótulo de sim ou não.
- **Intervalos.** Para o *κ*, Cohen (1960) implica distribuição aproximadamente
  normal em amostras grandes, e o intervalo sai dos múltiplos do erro-padrão
  (p. 575-576). Para o *α*, a distribuição é desconhecida e o intervalo vem de
  reamostragem (*bootstrap*) (p. 576).
- **Interpretação.** Não há consenso sobre o que é um valor bom; os autores veem
  a decisão como pouco mais que uma arte obscura (*a black art*) e dizem que, se é
  preciso fixar um limiar, 0,8 é um bom valor, sem que um corte único sirva a
  todos os fins (p. 576, 591).
- **O que relatar.** Número de anotadores, se anotaram de forma independente, se
  seguiram um manual, se o acordo foi estatisticamente significativo, e uma
  tabela de concordância, para que o leitor veja se o acordo geral esconde
  desacordo nas categorias raras (p. 591).

## Limitações

Declaradas: não há limiar universal (p. 576, 591).

Da leitura: o artigo trata de anotação linguística, não de julgamento de
relevância de busca. O argumento transfere-se porque o problema é o mesmo (duas
pessoas classificando itens em categorias), mas a fonte não diz nada sobre
relevância.

## Relevância para este TCC

**Pendência 3 do método** (concordância entre o autor e a servidora, medida por
proporção de acordo e *κ* de Cohen).

O que a fonte sustenta na frase atual:

- "medida que desconta o acordo esperado por acaso": é a definição do coeficiente
  (p. 559).
- Relatar a proporção de acordo **junto** do *κ*: a fonte diz que a proporção, por
  si só, não é comparável entre estudos (p. 558-559) e recomenda relatar também a
  tabela de concordância (p. 591).
- "Intervalo": a fonte diz que a noção relevante de significância é o intervalo de
  confiança (p. 575). Ela cita a aproximação normal para o *κ* e a reamostragem para
  o *α*. A **reamostragem de itens** é uma escolha legítima do método, mas a fonte
  não a descreve para o *κ*, e o texto não deve atribuir essa escolha a ela.

Três pontos metodológicos que **não decidi** e levo ao coordenador, porque mexem
na medida e no que o texto afirma:

1. **Escolha do coeficiente (p. 571, 590).** O desenho é de um subconjunto duplo
   para inferir a confiabilidade do julgamento do autor, e é o caso em que os
   autores consideram *π* ou *α* mais adequados que o *κ*. A diferença entre eles
   encolhe com mais anotadores (p. 590), e aqui são só dois, onde ela é a maior. O
   texto já escolheu o *κ* de Cohen. A escolha pode ficar, desde que o texto diga o
   que o *κ* mede (a confiança nos dados em que os dois concordam, p. 571) e não o
   venda como confiabilidade do procedimento. Se a escolha mudar, é decisão do
   autor com a orientadora, não minha.
2. **Prevalência (p. 573).** A categoria "não" provavelmente domina os pares
   julgados, porque o conjunto é a união dos dez primeiros resultados e a maioria
   não é equivalente (hipótese minha; a proporção real só se sabe depois de
   julgar). Nessa situação o *κ* pode ficar baixo com concordância alta. A fonte
   recomenda mostrar a tabela de concordância (p. 591) e descreve uma medida da
   concordância na categoria rara: tomar os itens que um anotador marcou como raros
   e ver que proporção deles o outro também marcou (p. 573-574). O texto já relata
   a proporção de acordo; a tabela completaria a prática.
3. **Independência e número de anotadores (p. 575).** A fonte resume, a partir de
   Krippendorff, que medir reprodutibilidade pede três ou mais anotadores
   trabalhando de forma independente, com instruções escritas e fixadas de
   antemão. Entre as violações da independência, cita os anotadores que se
   consultam quando surge problema não previsto nas instruções, e diz também que
   anotadores especialistas, sobretudo colaboradores de longa data, podem
   concordar por conhecerem o propósito da pesquisa. O desenho tem dois
   anotadores e prevê que autor e servidora fixem juntos as regras de três
   situações ambíguas *antes* de julgar. Isso não é discutir julgamentos
   individuais, mas é calibração conjunta. O texto já diz que ela vem antes do
   julgamento; falta só não apresentar o *κ* como medida de reprodutibilidade
   independente.

## Citáveis

> "First we find how much agreement is expected by chance: Let us call this value Ae. The value 1 − Ae will then measure how much agreement over and above chance is attainable; the value Ao − Ae will tell us how much agreement beyond chance was actually found. The ratio between Ao − Ae and 1 − Ae will then tell us which proportion of the possible agreement beyond chance was actually observed." (Artstein; Poesio, 2008, p. 559)

> "The three best-known coefficients, S (Bennett, Alpert, and Goldstein 1954), π (Scott 1955), and κ (Cohen 1960), and their generalizations, all use this formula [...]" (Artstein; Poesio, 2008, p. 559)

> "The second reason percentage agreement cannot be trusted is that it does not correct for the distribution of items among categories: We expect a higher percentage agreement when one category is much more common than the other." (Artstein; Poesio, 2008, p. 559)

> "κ: If coders were operating by chance alone, we would get a separate distribution for each coder." (Artstein; Poesio, 2008, p. 560)

> "The most common application of agreement measures in CL is to infer the reliability of a large-scale annotation, where typically each piece of data will be marked by just one coder, by measuring agreement on a small subset of the data which is annotated by multiple coders." (Artstein; Poesio, 2008, p. 571)

> "At the same time, individual-distribution coefficients like κ provide important information regarding the trustworthiness (validity) of the data on which the annotators agree." (Artstein; Poesio, 2008, p. 571)

> "This leads to the so-called paradox that chance-corrected agreement may be low even though Ao is high [...]" (Artstein; Poesio, 2008, p. 573)

> "Reliability implies the ability to distinguish between categories, but when one category is very common, high accuracy and high agreement can also result from indiscriminate coding. The test for reliability in such cases is the ability to agree on the rare categories [...]" (Artstein; Poesio, 2008, p. 573)

> "The relevant notion of significance for agreement coefficients is therefore a confidence interval." (Artstein; Poesio, 2008, p. 575)

> "[...] researchers should report in detail on the methodology that was followed in collecting the reliability data (number of coders, whether they coded independently, whether they relied exclusively on an annotation manual), whether agreement was statistically significant, and provide a confusion matrix or agreement table so that readers can find out whether overall figures of agreement hide disagreements on less common categories." (Artstein; Poesio, 2008, p. 591)

## Backlinks

- [[parry-2025-variacoes-nos-julgamentos-de-relevancia]]
- [[../decisões/2026-12-05-r1-por-precisao-julgada]]
- [[rassin-2024-anotacao-parcial-recuperacao]]
