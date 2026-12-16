---
tipo: paper
autores: ["Norbert Fuhr"]
ano: 2017
titulo: "Some Common Mistakes In IR Evaluation, And How They Can Be Avoided"
venue: "ACM SIGIR Forum, v. 51, n. 3, p. 32-41, dez. 2017"
tags: [avaliacao, recuperacao, estatistica, escalas, media-geometrica, pre-registro]
citacao_abnt: "FUHR, Norbert. Some common mistakes in IR evaluation, and how they can be avoided. ACM SIGIR Forum, v. 51, n. 3, p. 32-41, dez. 2017. DOI: 10.1145/3190580.3190586."
arquivo_local: "TCC/papers/fuhr-2017-erros-comuns.pdf"
verificado: true
---

# Some Common Mistakes In IR Evaluation, And How They Can Be Avoided

> **`verificado: true`** — entrada conferida em 01/12/2026 contra o PDF da ACM.
> Texto lido inteiro em 16/12/2026; as páginas abaixo são as impressas no
> periódico.

## Síntese
Ensaio que lista erros comuns na avaliação experimental em recuperação de
informação e diz como evitá-los. Os erros vão das escalas de medida, como tirar
média de postos recíprocos, ao uso de testes estatísticos, como testar muitas
hipóteses sem correção ou fixar a hipótese depois de ver os dados.

## Contribuições
Cada seção é um "mandamento":

- **§2.1 (p. 33):** o posto recíproco (RR) é escala ordinal, e a média dele (MRR)
  não tem sentido como média aritmética. Propõe o "mean first relevant" (MFR),
  a posição do primeiro relevante, que é escala de razão e mede esforço.
- **§2.3 (p. 34):** não exagerar a precisão. Uma observação a mais ou a menos
  nos dados deve mudar no máximo o último dígito mostrado.
- **§2.4 (p. 35):** para mudança relativa, usar a média geométrica, porque só
  nela a média das razões é a razão das médias.
- **§2.5 (p. 35-36):** a divisão única entre treino e teste dá resultado
  instável, que depende da divisão; a validação cruzada é o requisito mínimo.
- **§2.6 (p. 36):** a hipótese deve ser fixada antes do experimento.
- **§2.7 (p. 36-37):** testes múltiplos exigem correção, como a de Bonferroni.
- **§2.8 (p. 37):** significância estatística não é importância; relatar o
  tamanho do efeito.
- Recomenda intervalo de confiança e reamostragem (p. 34-35).

## Método
Ensaio argumentativo, com exemplos de artigos publicados. Sem experimento
próprio.

## Resultados-chave
Não há resultado empírico; a contribuição são as regras e a justificativa de
cada uma.

## Limitações
- É ensaio de um autor, no boletim do grupo de interesse da ACM em recuperação
  de informação, e não artigo experimental.
- A crítica ao MRR foi contestada depois por outros autores, que não foram
  lidos aqui. O texto do TCC usa o MRR só como desempate e descrição, e não
  depende de quem tem razão nessa discussão.

## Relevância para este TCC
Já citado em `texto/tcc1/secoes/03-metodologia.tex` em quatro pontos: MRR como
escala ordinal, intervalo e reamostragem, significância contra importância e,
desde 16/12/2026, a média geométrica da razão no critério de R3.

Pontos reservados para o texto dos resultados (T1), sem citação nova:

- relatar o Recall@10 de 92 itens com duas casas decimais (§2.3);
- a tabela dos quatro modelos é descritiva; se houver teste entre eles, com
  correção para comparações múltiplas (§2.7);
- declarar a divisão única entre ajuste e medição como limitação (§2.5);
- o pré-registro dos critérios de R1 a R3 é o que §2.6 pede.

A medida da posição do primeiro preço escolhido no C31 é o MFR de §2.1, junto
com o comprimento esperado de busca de Cooper (1968).

## Citáveis
> "So, as a minimum requirement, a single positive observation more or less in the raw data should affect at most the last digit shown." (Fuhr, 2017, p. 34)

> "If one is interested in relative changes, one should use the geometric mean µG instead" (Fuhr, 2017, p. 35)

> "There are only few papers that specify the hypotheses explicitly (and before the experiment)" (Fuhr, 2017, p. 36)

## Backlinks
- [[cooper-1968-comprimento-esperado-de-busca]]
- [[sauro-2010-tempo-medio-de-tarefa]]
- [[webber-2008-poder-estatistico]]
- [[../decisões/2026-12-14-limiar-do-r3]]
