---
tipo: pesquisa
titulo: "R1 na escala nacional: o que fazer quando o gabarito é esparso e a métrica de topo encosta no chão (C23)"
status: aberta — aguarda decisão do autor e da orientação (C23 do backlog)
criado: 2026-12-04
autor: Rafael Nobre de Souza
relacionado:
  - docs/pesquisas/limiares-de-aceitacao-r1-r2.md
  - docs/pesquisas/metodologia-dsr-e-modelagem-de-processo.md
  - docs/tasks/backlog.md
tags: [pesquisa, avaliação, r1, c23, c11, c5, gabarito, julgamento-incompleto, recuperação]
---

# R1 na escala nacional: o que fazer quando o gabarito é esparso e a métrica de topo encosta no chão

> **Como ler.** Cada opção tem o que está provado na fonte (marcado \[n]), o que é inferência minha (marcado \[Inf.]), prós, contras e custo, uma recomendação com motivo, e o que a faria mudar. A decisão é do autor e, por mudar o que é medido, também da orientação. Nenhum número abaixo é decisão.
>
> Esta nota não repete as fontes de `limiares-de-aceitacao-r1-r2.md` (citadas aqui como \[L n], com o número que têm lá) nem a de Arabzadeh et al. (2022), registrada em `metodologia-dsr-e-modelagem-de-processo.md` (citada como \[Arabzadeh]). Ela aprofunda os pontos que aquelas notas deixaram em fila ou em uma linha.

## Resumo

| Opção | Em uma frase | Veredito proposto |
| --- | --- | --- |
| (a) Manter R1 e declarar limitação | Barato, preserva o registro prévio, mas o "empate" que ele tende a produzir é artefato do chão | Mantém-se como relato, não como decisão, com uma condição de chão declarada |
| (b) Julgamento raso dos primeiros de cada método | É o remédio com mais apoio na literatura; custa tempo de julgadora | Decide, numa amostra da partição de medição |
| (c) bpref, infAP, listas condensadas | Exigem não relevantes julgados; com rótulo só positivo degeneram | Só se houver os preços descartados ou se (b) produzir os negativos |
| (d) Cortes fundos ou posto do primeiro relevante | Sai do chão de graça, mas mede a posição do rótulo da ferramenta de palavra, não da comparabilidade | Descritivo, rotulado como diagnóstico |
| (e) Estimar falsos negativos | Explica o chão; uma auditoria pequena dimensiona o problema | Primeiro passo, e é o mesmo julgamento de (b) em escala menor |
| (f) Curva por tamanho de índice | Mostra se o denso perde por escala; não corrige o rótulo | Opcional e descritivo |

**Recomendação.** Uma auditoria de falsos negativos no topo (e), feita com o mesmo protocolo que viraria o julgamento raso (b), antes de tocar a partição de medição. R1 por Recall\@10 continua sendo relatado como pré-registrado, mas com uma regra de chão que impede ler o resultado como empate. Os cortes fundos (d) entram só como diagnóstico. A justificativa e as condições de mudança estão no §6.7.

---

## 1. Contexto

Na partição de ajuste (92 itens) e na escala nacional (C(q) com cerca de 14,6 milhões de itens), a consulta da C22 deu Recall\@10 de 0,046 para o multilingual-E5-base e de 0,027 para o BM25. O teste do R1 deu empate. O limiar da C11 pede margem de 0,05 sobre o BM25 ajustado, e só declara empate com o IC 90% inteiro dentro de ±0,08. A C11 também diz que empate ou perda não refutam. Os números medidos no ajuste:

- Um oráculo chegaria a 0,94. O teto, portanto, não é o problema. Os grupos de descrição idêntica têm mediana 1 (C18).
- Sob o E5 com a consulta antiga, o posto do melhor relevante tem mediana em torno de 1.500 (p25 = 211, p75 = 18.654). Só 6,5% dos itens ficam com o melhor relevante até o posto 10, e 46% até o posto 1.000.
- Em 3 de 4 itens inspecionados, o topo trazia o mesmo produto escrito de outro jeito, sem rótulo.

O gabarito tem de 1 a 3 relevantes por item. Eles foram escolhidos pela servidora a partir de um banco de preços comercial que busca por palavra. Esse é o rótulo esparso e enviesado descrito por \[Arabzadeh], agora medido na escala real.

## 2. Pergunta central

O que a literatura de avaliação de recuperação recomenda quando o gabarito é esparso (1 a 3 relevantes por consulta, escolhidos por uma ferramenta de busca por palavra) e a base é grande o bastante para a métrica de topo ficar perto do chão para todos os sistemas?

## 3. Subperguntas

| # | Subpergunta | Opção |
| --- | --- | --- |
| 3.1 | O que se perde mantendo R1 como está, e o que o "empate" significa no chão? | (a) |
| 3.2 | Julgamento de preferência ou *pool* raso: quanto custa e quanto discrimina? | (b) |
| 3.3 | bpref, infAP e listas condensadas servem com rótulo só positivo? | (c) |
| 3.4 | Cortes fundos ou posto do primeiro relevante corrigem o viés ou só o escondem? | (d) |
| 3.5 | Que fração do topo não rotulado é, na verdade, relevante? | (e) |
| 3.6 | O tamanho do índice, sozinho, explica a perda do denso? | (f) |

## 4. Metodologia aplicada

- Nível: L2. A decisão muda o que é medido (critério 1 da regra de decisões relevantes) e, se mexer na C11, uma decisão firme. A nota propõe e não decide.
- Ferramentas: base de literatura revisada por pares, na conta com 20 resultados por busca, conferida antes da primeira busca. Fiz buscas temáticas, uma por opção, e li os textos integrais pela mesma base. Não usei busca web.
- Texto integral: 8 fontes lidas por inteiro em 04/12/2026, listadas no §5. Duas foram lidas só em parte e não sustentam nenhuma afirmação.
- Cálculo próprio: só aritmética simples sobre números das fontes, marcada como \[Inf.].
- Revisão adversarial: não houve revisor independente. A autocrítica está no §12.

## 5. Fontes consultadas

Todas são primárias. O metadado foi conferido no texto lido, salvo onde a coluna "Pendência" diz outra coisa.

**Lidas na íntegra**

| # | Referência | Pendência de metadado |
| --- | --- | --- |
| 1 | MacAvaney, S.; Soldaini, L. One-shot labeling for automatic relevance estimation. *SIGIR '23*, Taipei, 23–27 jul. 2023. ACM, 6 p. doi:10.1145/3539618.3592032 (impresso) | páginas a conferir |
| 2 | Gupta, P.; MacAvaney, S. On survivorship bias in MS MARCO. *SIGIR '22* (artigo curto). | DOI (10.1145/3477495.3531832) vem do registro e não está impresso; páginas **VERIFICAR** |
| 3 | Qu, Y.; Ding, Y. et al. RocketQA: an optimized training approach to dense passage retrieval for open-domain question answering. *NAACL-HLT 2021* | DOI (10.18653/v1/2021.naacl-main.466) vem do registro; páginas e lista completa de autores **VERIFICAR** |
| 4 | Sakai, T.; Kando, N. On information retrieval metrics designed for evaluation with incomplete relevance assessments. *Information Retrieval* (Springer), publicado em linha em 20 mar. 2008, acesso aberto | DOI (10.1007/s10791-008-9059-7) vem do registro; volume e páginas **VERIFICAR** |
| 5 | Clarke, C. L. A.; Vtyurina, A.; Smucker, M. D. Assessing top-k preferences. *ACM Transactions on Information Systems*. Lida a versão de autor, que traz um formato de referência provisório | DOI (10.1145/3451161) e ano 2021 vêm do registro; volume, número e artigo **VERIFICAR** |
| 6 | Wang, X.; Xiao, X. et al. Mitigating pooling bias in e-commerce search via false negative estimation. *KDD '24*, Barcelona, 25–29 ago. 2024. ACM, 9 p. doi:10.1145/3637528.3671630 (impresso) | lista completa de autores a conferir |
| 7 | Sakai, T. On the properties of evaluation metrics for finding one highly relevant document. *IPSJ Digital Courier*, v. 3, 2007. A versão em papel, impressa no texto, saiu em *IPSJ Transactions on Databases*, v. 48, n. SIG14 (TOD35), p. 29–46 | DOI (10.2197/ipsjdc.3.643) e páginas do Digital Courier vêm do registro |
| 8 | Wang, P.; Xu, B. et al. BM25 wins at scale: a scaling study of retrieval-augmented generation paradigms. Preprint arXiv:2607.26497, jul. 2026. Sem revisão por pares | — |

**Lidas só em parte. Não sustentam afirmação**

- Diaz, F.; Ekstrand, M.; Mitra, B. Recall, robustness and lexicographic evaluation (*ACM TORS*). Lidas as seções 1 a 4. O texto trata o *recall* como cobertura total. Isso fica fora do caso daqui, em que a servidora precisa de um preço comparável e não de todos.
- Yang, K. et al. Reliable evaluation protocol for low-precision retrieval (2026). Lido até o início dos apêndices. Propõe relatar a esperança da métrica sobre as permutações dos empatados. Só serviria se houvesse empate de escore no topo.

**Fila de leitura: só o resumo, ou nenhum texto disponível na base. Nada é citável**

Buckley e Voorhees (2004), bpref; Yilmaz e Aslam (2006), infAP; Sakai (2009, *JIP*), listas condensadas com qrels enviesados; Lu, Moffat e Culpepper (2016), profundidade de *pool* e de avaliação; Díaz (2023), precisão lexicográfica como substituto do RR; Dinzinger et al. (2026, ICTIR), avaliação subamostrada contra corpus inteiro; Ban et al. (2026, ICLR), taxa de buracos no top-10 em 25 sistemas; Webber e Park (2009), já na fila da outra nota.

Cobertura. "Não achei" quer dizer que não achei nesta base, com estas consultas. Em particular, não achei estudo que meça julgamento raso em descrição curta de produto em português. Todas as fontes vêm de passagens em inglês, perguntas da web ou comércio eletrônico em inglês.

## 6. Síntese

### 6.1 (a) Manter R1 por Recall\@10 e declarar a limitação

**Provado na fonte**
- Com um único relevante por consulta, tirado do topo de um sistema-base, ordenar sistemas pela métrica de topo dá τ de Kendall de −0,204 (SDCG\@10) e −0,033 (P\@10) contra a ordem verdadeira, no TREC DL 2019. Nos anos de 2020 e 2021, o τ fica entre 0,39 e 0,43. O teste *t* chega a 0,857 de falsos positivos. Nas palavras dos autores, "the single system that contributed to the qrels is unfairly favored" \[1].
- As métricas de um único relevante são as menos discriminativas. O RR detecta diferença significativa em 12% a 57% dos pares de sistemas, contra 26% a 68% da AP nas mesmas coleções. Elas "are inherently less stable... since they are based on a smaller number of observations", e pedem mais consultas \[7].
- Corte pequeno torna a avaliação instável e pede mais consultas \[7], o que também aparece em \[4].
- O mesmo viés por sistema-fonte, já medido: τ de 0,616 \[L15], e o MRR com *pool* tradicional chega a τ ≈ 0 para sistemas neurais \[L17].

**Inferência**
- \[Inf.] O empate pela regra da C11 vem do chão, e não de equivalência. Com os dois métodos perto de zero, a diferença pareada por item vale quase sempre 0, e o IC fica estreito por isso. Um IC 90% dentro de ±0,08 passa a ser fácil de obter, e o resultado diz "equivalentes" quando o certo seria "o instrumento não mede". Isso não aparece em nenhuma fonte; é consequência da regra aplicada a valores perto do chão. Conferido no arnês, na partição de ajuste com a consulta da C22: o IC 90% da diferença ficou em \[−0,012; 0,052], dentro de ±0,08, e o resultado saiu "empate".
- \[Inf.] A C11 já previa que empate não refuta. O risco está no texto: um "empate na escala nacional" lido por quem não conhece o gabarito vira afirmação de que a recuperação semântica não ajuda.

**Prós.** Custo zero. O registro prévio fica intacto, e a partição de medição não é tocada.
**Contras.** O resultado é quase certamente inconclusivo e favorece, por construção, o método mais parecido com a ferramenta que gerou o rótulo \[1].
**Custo.** Nenhum. Pede só um parágrafo de limitação e uma regra de chão (§6.7).

### 6.2 (b) Julgamento raso dos primeiros de cada método

**Provado na fonte**
- No MS MARCO, assessores preferiram o primeiro resultado de um sistema neural ao relevante rotulado em 58,6% das vezes. A proposta dos autores é manter, por julgamento de preferência, a melhor resposta conhecida \[Arabzadeh].
- Os assessores do MS MARCO viam o top-10 de um único sistema, e 38% (treino) e 45% (desenvolvimento) das consultas foram descartadas por não acharem resposta. Entre 50 descartadas, 56% a 68% tinham resposta no top-10 de outro sistema. Ao simular uma anotação mais funda (do top-1 ao top-10 ou mais), o RR\@10 sobe para todos os sistemas e a ordem relativa dos quatro sistemas se preserva. O valor absoluto, porém, fica mal estimado \[2].
- Com *pool* de profundidade 10 em 173 perguntas, o julgamento de preferência separa sistemas que o nDCG não separa. Num dos pares, o ganho medido passa de +15% (p = 0,11) para +97% (p < 10⁻⁶) \[5]. Julgar só a melhor resposta é mais barato e menos sensível: 55,2% dos pares significativos, contra 73% a 77% com o top-5 ou com graus, e τ de 0,775. Mesmo assim, a ordem dos quatro primeiros se preserva \[5].
- Custo medido: um torneio eliminatório para achar a melhor resposta de 173 perguntas levou 2.498 julgamentos e cerca de 27 horas de assessor dedicado \[5]. A mesma melhor resposta foi dada por julgadores dedicados e por multidão em só 36% das perguntas. A resposta dos dedicados aparece no top-5 da multidão em 82% \[5].
- Variante automática: um rotulador que compara cada candidato ao relevante conhecido recupera a ordem dos sistemas com τ de 0,87 a 0,92 e quase zera os falsos positivos. Usar vizinhos densos do relevante conhecido dá τ de 0,58 a 0,87, e o BM25 fica abaixo de 0,5. Os autores alertam para viés quando o rotulador e os sistemas avaliados compartilham modelo-base, e dizem que o método não serve para *recall* (F1 máximo de 0,63) \[1].

**Inferência**
- \[Inf.] À taxa de \[5] (27 h para 2.498 julgamentos, cerca de 39 s cada), 40 itens × 3 métodos × top-5, com sobreposição, dão no máximo 600 julgamentos, ou perto de 6 horas. O top-10 dobra isso. Julgamento binário ("é comparável?") por especialista pode ser mais rápido que preferência, mas não há medição disso aqui.
- \[Inf.] Quem julga tem de julgar às cegas quanto ao método. É o desenho já previsto na C5. A diferença é o momento: a C5 está adiada para o início do TCC II.
- \[Inf.] O rotulador automático muda o que é medido e, no caso daqui, usaria um modelo de linguagem para julgar justamente o que um modelo de representação recupera. Ele só entraria validado contra julgamento humano numa amostra, e mesmo assim como decisão relevante.

**Prós.** É o remédio com mais apoio. As ordens dos sistemas se recuperam com *pool* raso de todos os métodos comparados \[2, 5, Arabzadeh]. Também mede o que o RF23 promete: candidato comparável no topo.
**Contras.** Custa tempo da servidora ou de outra julgadora qualificada. Há discordância entre julgadores \[5]. E exige definir "comparável" por escrito antes do julgamento.
**Custo.** De 6 a 12 horas de julgamento para uma amostra de 40 itens \[Inf.], mais o preparo do protocolo cego.

### 6.3 (c) bpref, infAP e listas condensadas

**Provado na fonte**
- Lista condensada: retiram-se os não julgados e calcula-se AP, Q ou nDCG sobre o que sobra. "treat unjudged as if they never existed" é mais robusto que bpref e RBP, em poder discriminativo e em τ, quando os julgamentos são reduzidos ao acaso até 10% \[4]. O bpref penaliza o não relevante julgado acima de um relevante \[4]. O infAP e a AP por subcoleção exigem saber o que estava no *pool* \[4].
- Nas coleções usadas, cada tópico tinha em média de 650 a 1.160 não relevantes julgados \[4].
- Limitação declarada pelos autores: a redução foi aleatória, e não enviesada \[4]. O caso daqui é enviesado.
- As medidas robustas a buracos (bpref, infAP, RBP) quase não são adotadas como oficiais \[1].

**Inferência**
- \[Inf.] Com rótulo só positivo, essas métricas degeneram. Sem nenhum não relevante julgado, a lista condensada contém só os relevantes, e qualquer sistema que os recupere recebe nota máxima. O bpref, que conta não relevantes julgados acima do relevante, não tem o que contar. Segue das definições em \[4].
- \[Inf.] Elas voltam a servir se houver negativos julgados. Há duas fontes possíveis: os preços que a servidora viu e descartou (ainda pendentes) ou os não comparáveis que o julgamento raso de (b) produzir. Nos dois casos, o viés de quem escolheu os negativos continua.

**Prós.** É a métrica padrão para julgamento incompleto, e teria texto de apoio.
**Contras.** Não funciona sem negativos. Com negativos escolhidos pela mesma ferramenta de palavra, herda o viés.
**Custo.** Baixo de computar e alto de obter: depende dos descartados ou de (b).

### 6.4 (d) Cortes fundos (Recall\@100, Recall\@1000) ou posto do primeiro relevante

**Provado na fonte**
- O RR, função direta do posto do primeiro relevante, é a menos discriminativa das métricas de um relevante \[7].
- O viés a favor do sistema que gerou o rótulo vem do rótulo, não do corte \[1]. Aumentar a profundidade de anotação recupera a ordem \[2]. Aumentar a profundidade de corte com o mesmo rótulo não foi testado nas fontes lidas.

**Inferência**
- \[Inf.] Com 46% dos itens com o melhor relevante até o posto 1.000, o Recall\@1000 sai do chão e passa a discriminar. Mas ele mede onde o sistema põe o preço que a ferramenta de palavra achou, e não se ele põe um preço comparável no topo. Os falsos negativos do topo (§6.5) continuam contando como erro em qualquer corte.
- \[Inf.] A servidora examina poucos candidatos. Um corte em 1.000 só tem validade se o sistema tiver um segundo estágio que reordene, o que hoje não é a arquitetura declarada. Como métrica de estágio de candidatos, é defensável. Como R1, mudaria a afirmação do texto.
- \[Inf.] Escolher o corte depois de ver o ajuste é legítimo só se for fixado antes da partição de medição e se a escolha ficar registrada.

**Prós.** Custo computacional nulo, e o arnês já tem os postos. Sai do chão e dá curva.
**Contras.** Não corrige o viés do rótulo e muda o que R1 afirma. O posto do primeiro relevante, sozinho, discrimina pouco \[7].
**Custo.** Nenhum de execução. Exige uma decisão registrada antes da medição.

### 6.5 (e) Falsos negativos na avaliação densa

**Provado na fonte**
- No MS MARCO há 1,1 positivo anotado por pergunta, em 8,8 milhões de passagens. A revisão manual dos primeiros recuperados sem rótulo, em 100 perguntas, achou cerca de 70% de positivos ou altamente relevantes. Quanto mais alto o posto, mais falsos negativos foram filtrados \[3].
- Em busca de produtos no Instacart, mais de 4% dos pares consulta-produto com zero conversão foram julgados relevantes por anotadores. Os exemplos são variações de nome do mesmo produto \[6].
- No MS MARCO, os assessores preferiram o topo neural ao rótulo em 58,6% das vezes \[Arabzadeh].

**Inferência**
- \[Inf.] A inspeção feita aqui (3 de 4 itens com o mesmo produto escrito de outro jeito no topo) é coerente com \[3] e \[6]. O chão de 0,03 a 0,05 é, em parte, artefato de medida. Mas 4 itens não estimam taxa nenhuma.
- \[Inf.] A taxa de \[6] é sobre pares sem conversão, e não sobre o topo de um recuperador, e por isso não transfere em número. A de \[3] é sobre o topo de um recuperador denso, mas em passagens da web.

**Prós.** Uma auditoria pequena (por exemplo, 20 itens × top-10 de E5 e de BM25, cerca de 400 julgamentos, umas 4 horas \[Inf.]) diz se o chão é do sistema ou do rótulo, e com isso diz qual das outras opções vale.
**Contras.** Sozinha, não dá o R1. É diagnóstico.
**Custo.** Cerca de 4 horas de julgamento \[Inf.], com o mesmo protocolo de (b).

### 6.6 (f) Efeito do tamanho do índice

**Provado na fonte**
- O denso perde para o esparso à medida que o índice cresce \[L9], numa única tarefa e numa família de modelos.
- \[8] (preprint): em 28 camadas aninhadas, de 1.144 a 511.959 documentos, com perguntas, gabarito e distratores fixos, o denso fica abaixo do BM25 em todas as camadas. O BM25 cai de 74,7 para 50,5 e o denso, de 58,1 para 29,9. A métrica é acurácia de resposta de um sistema de geração com recuperação, e não posto. Os distratores foram minerados com o próprio BM25, e os autores admitem que "exact matching is therefore advantaged".

**Inferência**
- \[Inf.] Em \[8], a queda relativa é de 32% para o BM25 e de 49% para o denso. Isso é coerente com \[L9], mas é um preprint, com métrica de outra natureza e corpus construído de forma que favorece o léxico.
- \[Inf.] Relatar R1 em escalas aninhadas (por exemplo, município, estado e país, sob os mesmos filtros) separaria o efeito da escala do efeito do rótulo. Mas não corrige nenhum dos dois.

**Prós.** Explica a escala nacional e dá uma curva para o texto.
**Contras.** O apoio é uma fonte já citada e um preprint. Não resolve o rótulo, e custa execuções.
**Custo.** Algumas execuções do arnês por escala. Os filtros já existem.

### 6.7 Recomendação

1. Antes de tocar a partição de medição, fazer a auditoria de (e) com o protocolo cego da C5: cerca de 20 itens do ajuste, top-10 de E5 e de BM25, julgados como "comparável / não comparável" pela servidora. Isso custa cerca de 4 horas \[Inf.] e mede quanto do chão é falso negativo.
2. R1 por Recall\@10 continua relatado como pré-registrado, mas com uma regra de chão declarada antes da medição: se os dois métodos ficarem abaixo de um piso fixado agora, o resultado é "inconclusivo pelo instrumento", e não "empate". Isso mexe na C11 e é decisão do autor e da orientação.
3. Se a auditoria mostrar falsos negativos relevantes no topo, o R1 que decide passa a ser o julgamento raso (b), numa amostra da partição de medição, com P\@5 ou P\@10 sobre o *pool* julgado dos métodos comparados. Isso antecipa parte da C5.
4. Recall\@100, Recall\@1000 e o posto do primeiro relevante entram como diagnóstico (d), ao lado da taxa de buracos no top-10, rotulados como descritivos.
5. (f) só se sobrar tempo, como figura do texto.

**Motivo.** As fontes concordam que um rótulo único, escolhido a partir de um só sistema, torna a métrica de topo ruim para ordenar sistemas e favorece o sistema parecido com o que gerou o rótulo \[1, L15, L17]. O remédio com mais apoio é julgar um *pool* raso de todos os métodos comparados \[2, 5, Arabzadeh]. Cortes fundos não tiram o viés \[1, 7], e as métricas para julgamento incompleto precisam de negativos que não existem \[4]. A auditoria vem primeiro porque é barata e decide entre (b) e (d).

**O que faria a recomendação mudar**

| Se… | Então… |
| --- | --- |
| A auditoria achar poucos falsos negativos no topo (por exemplo, menos de 1 em 10 itens) | O chão é do sistema e não do rótulo. Fica (a) com a regra de chão e mais (d) e (f) |
| A servidora não puder julgar antes do TCC II | Fica (a) com a regra de chão e (d) descritivo, e o R1 que decide passa para a C5, no TCC II. É preciso declarar isso no texto do TCC I |
| Chegarem os preços descartados | (c) volta a ser viável, mas lista condensada sobre negativos escolhidos pela ferramenta de palavra continua enviesada. Fica como complemento |
| Um rotulador automático, validado contra a servidora numa amostra, concordar muito | A variante automática de (b) pode escalar para a partição inteira. Exige nova decisão relevante |
| A orientação preferir não mexer na C11 | Fica (a) como está. O texto precisa explicar por que um empate no chão não é evidência de equivalência |

## 7. Afirmações-chave e triangulação

| # | Afirmação | Fontes | Status | Grau |
| --- | --- | --- | --- | --- |
| 1 | Rótulo único vindo de um sistema-fonte torna a métrica de topo pouco confiável para ordenar sistemas e favorece o sistema-fonte | \[1], \[L15], \[L17] | triangulado | B |
| 2 | Julgar mais fundo, ou num *pool* de vários sistemas, recupera a ordem relativa | \[2], \[5], \[Arabzadeh] | triangulado | B |
| 3 | Boa parte do topo não rotulado é relevante (falso negativo) | \[3], \[6], \[Arabzadeh] | triangulado, com taxas de outro domínio | B |
| 4 | Métricas de um relevante e cortes pequenos discriminam pouco | \[7], \[4] | parcial | B |
| 5 | Listas condensadas e bpref são robustas a buracos aleatórios e exigem negativos julgados | \[4] | fonte única | B |
| 6 | Julgar só a melhor resposta é barato e menos sensível | \[5] | fonte única | B |
| 7 | O denso degrada mais que o BM25 com o tamanho do índice | \[L9], \[8] (preprint) | parcial | C |
| 8 | O empate pela regra da C11 vem do chão, e não de equivalência | — | inferência minha | — |

## 8. Alternativas consideradas e descartadas

| Alternativa | Por que não |
| --- | --- |
| Trocar silenciosamente o R1 por Recall\@1000 | Muda o que é medido depois de ver o ajuste, sem registro, e não tira o viés \[1] |
| Tratar todo não rotulado do topo como relevante | Superestima o que \[3] mediu em outro domínio |
| Rotulador automático como juiz único | Muda o que é medido, tem risco de viés compartilhado \[1] e não há validação em português |
| Amostrar distratores para "baixar" a escala | Já descartado em \[L8] |

## 9. Limitações conhecidas

- Nenhuma fonte é do domínio. São passagens da web, perguntas em inglês e um caso de comércio eletrônico. As taxas não transferem em número.
- \[8] é preprint, mede acurácia de resposta e usa distratores minerados com o BM25.
- As cifras de custo do §6.2 e do §6.5 são aritmética minha sobre a taxa de \[5], que era julgamento de preferência e não binário.
- A inspeção de 4 itens é anedótica. Por isso a auditoria vem primeiro.
- Fontes centrais sobre bpref e infAP (Buckley e Voorhees, 2004; Yilmaz e Aslam, 2006) e sobre profundidade de avaliação (Lu et al., 2016) ficaram sem texto integral. O §6.3 apoia-se em \[4] e nas definições.

## 10. Decisão sugerida (não vinculante)

Fazer a auditoria de falsos negativos no ajuste, fixar a regra de chão e os diagnósticos antes da medição, e decidir entre (b) e (a) + (d) com o resultado da auditoria na mão.

O que o autor e a orientação precisam decidir, cada item uma decisão relevante:

1. Se a regra de chão entra na C11, e com que piso.
2. Se parte da C5 se antecipa para o TCC I (auditoria e, depois, julgamento raso), e quem julga.
3. Qual métrica decide o R1 se (b) for adotado: P\@k sobre o *pool*, só a melhor resposta, ou outra.
4. Se Recall\@100 e Recall\@1000 entram como diagnóstico pré-registrado.

## 11. Seguimentos

- [ ] Levar as quatro decisões do §10 ao autor e à orientação.
- [ ] Se aprovada a auditoria: escrever o protocolo cego (definição de "comparável", ordem aleatória, método oculto) e sortear os 20 itens do ajuste.
- [ ] Calcular a taxa de buracos no top-10 de cada método no ajuste. O arnês já tem os dados.
- [ ] Ler por inteiro, para poder citar: Buckley e Voorhees (2004), Yilmaz e Aslam (2006), Sakai (2009, *JIP*), Lu et al. (2016) e Díaz (2023).
- [ ] Conferir os metadados marcados **VERIFICAR** no §5.

## 12. Registro de autocrítica

Não houve revisão adversarial independente.

| # | Classe | Fraqueza | Ação |
| --- | --- | --- | --- |
| 1 | Deve corrigir | O argumento central do §6.1 (o empate como artefato) é inferência minha, sem fonte | Rotulado. O IC real do ajuste foi conferido em 04/12 e confirma o mecanismo; falta a fonte |
| 2 | Deve corrigir | As estimativas de horas usam a taxa de outro tipo de julgamento | Medir o tempo real na auditoria |
| 3 | Sugestão | A degeneração de bpref e das listas condensadas sem negativos foi deduzida das definições, e não lida como resultado | Ler Buckley e Voorhees (2004) antes de citar |
| 4 | Sugestão | O apoio de (f) é fraco (uma fonte e um preprint) | Mantido como opcional |

## 13. Referências

As referências numeradas estão no §5. As marcadas \[L n] estão em `limiares-de-aceitacao-r1-r2.md`, e \[Arabzadeh] está em `metodologia-dsr-e-modelagem-de-processo.md`. Nada da fila de leitura é citável.

## Registro de versão

| Data | Versão | Mudança | Autor |
| --- | --- | --- | --- |
| 2026-12-04 | 0.1 | Primeira versão, para decisão do autor e da orientação | Rafael Nobre de Souza |
