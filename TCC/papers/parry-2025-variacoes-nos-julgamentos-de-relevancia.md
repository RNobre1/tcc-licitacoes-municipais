---
tipo: paper
autores: ["Andrew Parry", "Maik Fröbe", "Harrisen Scells", "Ferdinand Schlatt", "Guglielmo Faggioli", "Saber Zerhoudi", "Sean MacAvaney", "Eugene Yang"]
ano: 2025
titulo: "Variations in Relevance Judgments and the Shelf Life of Test Collections"
venue: "Proceedings of the 48th International ACM SIGIR Conference on Research and Development in Information Retrieval (SIGIR '25), p. 3387-3397"
tags: [fundamentacao, avaliacao, recuperacao-de-informacao, concordancia, kappa-de-cohen, julgadores, relevancia]
citacao_abnt: "PARRY, Andrew et al. Variations in relevance judgments and the shelf life of test collections. In: INTERNATIONAL ACM SIGIR CONFERENCE ON RESEARCH AND DEVELOPMENT IN INFORMATION RETRIEVAL, 48., 2025, Padua. Proceedings [...]. New York: ACM, 2025. p. 3387-3397. DOI: 10.1145/3726302.3730308."
arquivo_local: "TCC/papers/parry-2025-variacoes-nos-julgamentos-de-relevancia.pdf"
verificado: true
---

# Variations in Relevance Judgments and the Shelf Life of Test Collections

> **`verificado: true`.** Conferido em 05/12/2026 contra o PDF publicado pela ACM
> (11 páginas, acesso aberto, licença CC BY 4.0, lido inteiro): oito autores na
> ordem, título, anais, evento (SIGIR '25, Padua, 13-18 jul. 2025), editora,
> cidade da editora, ISBN e DOI, impressos na primeira página. As páginas são as
> numeradas no rodapé (3387-3397). Existe preprint (arXiv:2502.20937); os trechos
> abaixo foram conferidos no PDF publicado. O PDF foi lido no navegador e salvo
> em `TCC/papers/` em 16/12/2026.

## Síntese

Estudo de reprodução e extensão de trabalhos clássicos de concordância entre
julgadores de relevância (Lesk e Salton, Burgin, Voorhees). Os autores
reanotam os julgamentos de relevância da trilha de aprendizado profundo do TREC
de 2019, com anotadores acadêmicos, quatro graus de relevância e consultas sem
narrativa. Reproduzem o resultado clássico: a ordem dos sistemas se mantém mesmo
quando os julgadores discordam em itens individuais. Mas acham que alguns modelos
perdem muito com os novos julgamentos, e concluem que coleções de teste podem
expirar.

Para este TCC, o valor é de **precedente metodológico**: é um trabalho recente de
recuperação de informação que mede a concordância entre julgadores de relevância
com a **proporção de acordo e o κ de Cohen**, que é o par que o método propõe.

## Contribuições

- Reprodução, em coleção moderna, do estudo de concordância de Voorhees (p. 3387,
  3391).
- Novos julgamentos de relevância do TREC DL 2019, comparados com os originais.
- Hipótese de que a subjetividade da relevância e a reutilização intensa das
  coleções podem tornar uma coleção menos confiável com o tempo (p. 3387, 3395).

## Método

Anotadores primários e secundários rejulgam textos de consultas do TREC DL 2019.
Mede a concordância aos pares pela sobreposição (*overlap*, número de julgamentos
iguais dividido pelo total), pelo κ de Cohen em quatro graus e em relevância
binarizada, e pelo κ de Fleiss para três anotadores ao mesmo tempo (p. 3391).
Compara a ordem dos sistemas sob cada conjunto de julgamentos com o tau de
Kendall, o rho de Spearman e o RBO (p. 3391).

## Resultados-chave

- **A concordância é baixa.** Os autores apontam concordância geralmente
  considerada baixa nos estudos anteriores (p. 3391) e dizem que os valores de κ
  são baixos em todos os casos no seu estudo, em quatro graus (p. 3392).
- Reprodução do clássico: sobreposição de 0,36 e tau de 0,890 em Voorhees; 0,15 e
  0,897 na reprodução dos autores, em quatro graus (Tabela 1, p. 3387). A ordem
  dos sistemas se mantém.
- Apesar disso, alguns modelos perdem muito com os novos julgamentos, e alguns já
  alcançaram a eficácia de humanos como ranqueadores (resumo, p. 3387).

## Limitações

Declarada: reanotar custa muito caro (p. 3395).

Da leitura: o cenário é de relevância de passagens em quatro graus, com consultas
sem narrativa, e os próprios autores atribuem parte do desacordo à liberdade de
interpretação das consultas (p. 3392). O julgamento do TCC é outra coisa: uma
pergunta fechada (mesmo produto, com especificação compatível) com três
respostas. Não se deve esperar o mesmo nível de κ, nem usar os valores deste
trabalho como referência para o do TCC.

## Relevância para este TCC

**Pendência 3 do método** (κ de Cohen entre os julgadores de relevância), como
fonte sobre o uso da medida em concordância de julgadores de relevância. O trecho:
"We additionally use Cohen's κ over both 4-grade and binarized relevance" (p. 3391).

Duas observações para a seção de limitações do método, ainda por decidir se
entram:

- Em recuperação de informação o κ costuma vir **baixo** mesmo entre julgadores
  treinados (p. 3392). Isso é razão para o texto não fixar de antemão um limiar de
  κ para aceitar o julgamento do autor, e para relatar o κ ao lado da proporção de
  acordo, como o método já faz.
- Os autores usam **mais de uma medida** (sobreposição, κ de Cohen, κ de Fleiss).
  O método usa duas: proporção e κ de Cohen. É o conjunto mínimo e está de acordo
  com a prática descrita.

Esta fonte não descreve a definição do κ nem seu cálculo; para isso, a fonte é o
fichamento de Artstein e Poesio.

## Citáveis

> "Voorhees [46] measure inter-annotator agreement in a pair-wise setting using the overlap of judgments defined as the number of common judgments divided by the total number of judgments. We additionally use Cohen's κ over both 4-grade and binarized relevance and Fleiss' κ, allowing for comparisons between 3 annotators (1 primary, 2 secondary) simultaneously." (Parry et al., 2025, p. 3391)

> "Quantification of relevance is confounded by many factors with several works reporting what is generally considered low agreement among annotators [4, 23, 46]." (Parry et al., 2025, p. 3391)

> "Values of κ are low in all cases, suggesting that generally quantifying relevance over 4 grades is more challenging for annotators than the re-annotation setting of Voorhees [46]." (Parry et al., 2025, p. 3392)

## Backlinks

- [[artstein-2008-concordancia-entre-codificadores]]
- [[voorhees-2022-colecoes-trec-neurais]]
- [[../decisões/2026-12-05-r1-por-precisao-julgada]]
