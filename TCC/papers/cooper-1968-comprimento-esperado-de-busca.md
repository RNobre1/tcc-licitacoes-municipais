---
tipo: paper
autores: ["William S. Cooper"]
ano: 1968
titulo: "Expected Search Length: A Single Measure of Retrieval Effectiveness Based on the Weak Ordering Action of Retrieval Systems"
venue: "American Documentation, v. 19, n. 1, p. 30-41, jan. 1968"
tags: [avaliacao, recuperacao, esforco-de-busca, empates, c31]
citacao_abnt: "COOPER, William S. Expected search length: a single measure of retrieval effectiveness based on the weak ordering action of retrieval systems. American Documentation, v. 19, n. 1, p. 30-41, jan. 1968. DOI: 10.1002/asi.5090190108."
arquivo_local: "TCC/papers/cooper-1968-comprimento-esperado-de-busca.pdf"
verificado: true
---

# Expected Search Length: A Single Measure of Retrieval Effectiveness Based on the Weak Ordering Action of Retrieval Systems

> **`verificado: true`** — conferido em 16/12/2026 contra o PDF digitalizado (12
> páginas, lido inteiro): autor, título, periódico, mês e ano no rodapé de cada
> página e páginas 30 a 41 impressas. Volume, número e DOI vêm do registro do
> DOI (Crossref), porque o PDF não os imprime.

## Síntese
Propõe medir a eficácia de um sistema de recuperação pelo esforço que ele poupa
ao usuário: quantos documentos que não servem ele lê até achar a quantidade de
documentos relevantes que queria. O sistema é visto como produtor de uma
ordenação fraca, em níveis, e não de uma lista estrita. Dentro de cada nível a
leitura é suposta aleatória, e a medida é o valor esperado dessa contagem,
comparado com o de uma busca puramente aleatória na coleção.

## Contribuições
- Trata como ordenação fraca tanto o conjunto devolvido sem ordem (dois níveis:
  devolvido e não devolvido) quanto a lista com empates (p. 33).
- Define o comprimento esperado de busca, com a ordem dentro do nível suposta
  aleatória (p. 34-35), e a variante que conta só os não relevantes (exclusiva)
  ou também os relevantes (inclusiva) (p. 34).
- Fórmula do nível em que a busca se encerra: j + s·i/(r+1), com i não
  relevantes e r relevantes no nível, s relevantes ainda desejados e j não
  relevantes dos níveis anteriores (p. 35).
- Deixa de fora os pedidos que a coleção não consegue satisfazer (p. 33).
- Justifica a média aritmética entre consultas: ela minimiza o esforço total do
  conjunto de usuários (p. 36).

## Método
Desenvolvimento analítico, com exemplos numéricos. Não há experimento com
coleção.

## Resultados-chave
- Com N = i + r documentos num nível sem ordem, a posição esperada do primeiro
  relevante é (N+1)/(r+1), e a do r-ésimo, r(N+1)/(r+1). Segue da fórmula da
  p. 35, somando os s relevantes à contagem de não relevantes.
- A razão de redução compara o esforço do sistema com o de ler a coleção em
  ordem aleatória.

## Limitações
- A medida supõe que o usuário sabe quantos relevantes quer e para ao achá-los.
- O modelo de leitura é sequencial e não considera abandono no meio do nível.
- O PDF é uma digitalização. O texto extraído tem erros de reconhecimento em
  poucas palavras (na p. 34, "assume" sai como "m u m e"); a citação abaixo
  traz a palavra lida na página.

## Relevância para este TCC
Sustenta duas passagens de `texto/tcc1/secoes/03-metodologia.tex`:

- **Empates de escore**: o valor esperado sobre as ordens possíveis dentro de
  um grupo empatado é a suposição de Cooper para os níveis de uma ordenação
  fraca.
- **A busca do banco de preços como referência descritiva (C31)**: o conjunto
  devolvido sem ordem é um nível só, e as posições esperadas do primeiro e do
  último preço escolhido são o comprimento esperado de busca, contado pela
  posição.

## Citáveis
> "For purposes of establishing an evaluation measure for the weak ordering, it is appropriate to assume that the search within each level proceeds in random order." (Cooper, 1968, p. 34)

> "If a request is not satisfiable in a collection, no retrieval system, however good, can hope to satisfy it" (Cooper, 1968, p. 33)

## Backlinks
- [[../decisões/2026-12-08-busca-exata-como-linha-de-base]]
- [[../decisões/2026-11-26-empates-na-avaliacao]]
- [[../validações/2026-12-15-busca-por-palavra-simulada]]
