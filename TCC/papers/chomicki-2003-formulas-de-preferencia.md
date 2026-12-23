---
tipo: paper
autores: ["Jan Chomicki"]
ano: 2003
titulo: "Preference Formulas in Relational Queries"
venue: "ACM Transactions on Database Systems, v. 28, n. 4, p. 427-466"
tags: [fundamentacao, preferencia, ordenacao, rf23]
citacao_abnt: "CHOMICKI, Jan. Preference formulas in relational queries. ACM Transactions on Database Systems, New York, v. 28, n. 4, p. 427-466, 2003. DOI: 10.1145/958942.958946."
arquivo_local: "TCC/papers/chomicki-2003-formulas-de-preferencia.pdf"
verificado: true
---

# Preference Formulas in Relational Queries

> **`verificado: true`** — conferido em 23/12/2026 contra o PDF publicado pela
> ACM (40 páginas, acesso livre na biblioteca digital), lido inteiro: autor,
> título, periódico, volume 28, número 4, dezembro de 2003 e páginas 427 a 466,
> impressos no artigo. O DOI não é impresso no PDF e vem do registro no
> Crossref. O artigo não tem apêndice.

## Síntese
O artigo propõe descrever preferências como fórmulas de lógica de primeira ordem
e embuti-las na álgebra relacional por um operador único, o *winnow*, que devolve
as tuplas não dominadas. Estuda as propriedades das relações de preferência, as
formas de compô-las e as leis algébricas do operador. A abordagem qualitativa,
por relações, é apresentada como estritamente mais geral que a quantitativa, por
funções de escore.

## Contribuições
- Define ordem parcial estrita, ordem fraca e ordem total para relações de
  preferência (def. 2.1) e a relação de indiferença (seção 3.2).
- Define a composição priorizada (def. 4.4), a de Pareto (def. 4.12) e a
  lexicográfica (def. 4.13), e prova quais preservam ordens fracas e totais
  (props. 4.6 e 4.15).
- Dá a condição sob a qual seleção e *winnow* comutam (teorema 6.4).
- Define a iteração do *winnow* como forma de obter um ranqueamento em camadas
  (def. 8.1).

## Método
Trabalho formal: definições, proposições e teoremas com demonstração, e exemplos
sobre relações pequenas. Não há experimento nem estudo com usuários.

## Resultados-chave
- Nem toda relação de preferência plausível pode ser representada por uma função
  de escore (exemplo 1.2, p. 428-429).
- Para ser representável por escore, a relação precisa ser uma ordem fraca, o
  que implica indiferença transitiva (p. 436). É condição necessária, e não
  suficiente (p. 455). O autor a toma da teoria da utilidade (Fishburn).
- A composição priorizada preserva ordens fracas e totais, mas não preserva a
  ordem parcial estrita (p. 438).
- A composição lexicográfica preserva ordens fracas e totais, e a de Pareto não
  (p. 441).
- Selecionar antes ou depois do *winnow* dá resultados diferentes, salvo
  condição verificável (p. 448 e 456).

## Limitações
- É teoria de consultas a banco de dados. Não trata de como o operador lê a
  lista.
- A condição de ordem fraca não impede escore para uma ordem total sobre um
  conjunto finito, como é o caso de uma lista de candidatos já ordenada. Ela não
  serve, sozinha, para descartar o escore único neste trabalho.
- O teorema de representação vem de outra fonte (Fishburn), não lida aqui.

## Relevância para este TCC
Sustenta, em `texto/tcc1/secoes/04-desenvolvimento.tex`, no parágrafo que
descarta a fusão em escore único, a condição para que uma preferência se
represente por um escore. A frase do texto diz "condição necessária".

Versão lida antes: o preprint arXiv:cs/0207093 (27/07/2002, 34 páginas). O que
muda na versão publicada está na seção 4 de
`docs/pesquisas/ordenacao-por-duas-dimensoes.md`.

## Citáveis
> "The restriction to weak orders—which is rather strong—is necessary if preference relations are to be represented using scoring functions." (Chomicki, 2003, p. 432)

> "It is a well-known result in utility theory [Fishburn 1999, 1970] that in order for a preference relation to be representable using scoring functions the relation has to be a weak order." (Chomicki, 2003, p. 436)

> "Weak and total orders are preserved by prioritized composition." (Chomicki, 2003, p. 438)

> "selecting the most desirable affordable car will not give the same result as selecting the most desirable cars if they are affordable" (Chomicki, 2003, p. 456)

## Backlinks
- [[latifis-2026-indicadores-compostos-em-rankings]]
- [[../decisões/2026-10-28-ordenacao-rf23]]
- [[../../docs/pesquisas/ordenacao-por-duas-dimensoes]]
