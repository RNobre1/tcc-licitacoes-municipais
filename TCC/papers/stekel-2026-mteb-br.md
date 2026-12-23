---
tipo: paper
autores: ["Tardelli Ronan Coelho Stekel"]
ano: 2026
titulo: "MTEB-BR: A Text Embedding Benchmark for Brazilian Portuguese"
venue: "arXiv, preprint arXiv:2607.04581v2 [cs.CL]"
tags: [fundamentacao, representacao-de-texto, benchmark, portugues, decisao-a2, preprint]
citacao_abnt: "STEKEL, Tardelli Ronan Coelho. MTEB-BR: a text embedding benchmark for Brazilian Portuguese. arXiv, 7 jul. 2026. Preprint arXiv:2607.04581v2. Disponível em: https://arxiv.org/abs/2607.04581. Acesso em: 23 dez. 2026."
arquivo_local: "TCC/papers/stekel-2026-mteb-br.pdf"
verificado: true
---

# MTEB-BR: A Text Embedding Benchmark for Brazilian Portuguese

> **`verificado: true` vale para o preprint.** Conferido em 06/10/2026 contra o
> PDF: autor único, afiliação (Instituto Federal de São Paulo), título,
> identificador, versão 2 e data (07/07/2026). Em 23/12/2026 foram lidos também
> os apêndices A a G, o que completa a leitura das 16 páginas. Na mesma data, o
> arXiv só tinha as versões 1 (06/07) e 2 (07/07), e não foi encontrada versão
> publicada em periódico ou evento.
>
> **Dois cuidados ao usar.** É preprint, **sem revisão por pares**. E o que ele
> ordena (modelos) envelhece rápido: a tabela vale como retrato de meados de
> 2026, não como ordem permanente.

## Síntese

Primeiro conjunto de avaliação de modelos de representação vetorial montado só
com texto originalmente em português do Brasil, sem tradução. São 22 tarefas em
sete categorias (seis delas de recuperação) e 93 modelos avaliados, 73 de pesos
abertos e 20 serviços comerciais. O diferencial declarado é relatar a
classificação com incerteza: intervalo por reamostragem, teste pareado entre
modelos e uma análise de quais tarefas de fato separam os modelos.

## Contribuições

- Conjunto de tarefas nativo, excluindo por construção as bases traduzidas.
- Painel de 93 modelos, de 23 milhões a 27 bilhões de parâmetros.
- Camada estatística: intervalos, significância pareada, agrupamento em faixas
  de modelos indistinguíveis.
- Comparação com a classificação multilíngue mais usada.

## Método

Cada modelo é usado congelado. Recuperação medida por ganho acumulado
descontado nos dez primeiros; similaridade por correlação de postos com
julgamento humano; classificação por um classificador linear sobre os vetores.
Entrada limitada a 512 unidades de texto para todos os modelos, com a instrução
padrão de cada um (apêndice A, p. 11).

As seis tarefas de recuperação (tabela I, p. 3) cobrem domínio aberto (Quati),
jurisprudência do TCU (JurisTCU), perguntas tributárias (BR-TaxQA-R), ensino
superior (FaQuAD-IR, 900 perguntas sobre 244 parágrafos), medicina (500 pares)
e perguntas frequentes do Banco Central (373 perguntas sobre 1.673 respostas;
apêndice C, p. 12).

## Resultados-chave

1. **Os seis primeiros são estatisticamente indistinguíveis** (p. 11; tabela
   VI, p. 14). Entre eles há um modelo de pesos abertos e licença permissiva,
   com média 0,670 contra 0,682 do líder comercial. Entre os dez primeiros, só
   uma diferença resiste à correção para comparações múltiplas (apêndice F,
   p. 13).
2. **Um modelo de 308 milhões de parâmetros fica em 13º de 93** na média das 22
   tarefas, a 0,033 do líder (p. 5 e 11). A qualidade sobe rápido com o tamanho
   até aí e depois quase não sobe (p. 9).
3. **A classificação multilíngue prevê só moderadamente a ordem em português:**
   correlação de 0,75 sobre 55 modelos em comum. Um modelo que é 3º lá é 49º
   aqui (p. 6).
4. **Modelos específicos de português ficam atrás em recuperação e
   reordenação** (média 0,331 contra 0,517 dos multilíngues, em oito tarefas),
   **mas a causa é o objetivo de treino, não a língua** (p. 5). Os que só foram
   treinados para prever palavra mascarada têm média 0,258. Os ajustados para
   recuperação marcam 0,516 contra 0,517, com p = 0,99. O autor avisa que são só
   três variantes: é ausência de diferença detectada, não prova de equivalência
   (p. 9).
5. **A imagem no espelho:** os mesmos modelos de palavra mascarada que vão mal
   em recuperação estão entre os primeiros em classificação. Ter boa informação
   para classificar não é ter boa geometria para buscar (p. 6).
6. Recuperação é a categoria que mais separa os modelos (discriminação média
   1,75); a que menos separa é classificação (0,83), seguida de agrupamento
   (0,89) (p. 7).

## O que os apêndices acrescentam

- **Texto traduzido favorece quem treinou na tradução** (apêndice D, p. 12). No
  mMARCO-PT, a ordem dos modelos se parece com a da recuperação nativa
  (correlação 0,84), mas os treinados no próprio mMARCO sobem em média 6,2
  posições, entre eles os Serafim-IR; o Serafim sem a etapa de recuperação não
  sobe.
- **Matriz por tarefa** (apêndice B, tabela V, p. 13): só os 30 primeiros pela
  média das 22 tarefas. Os demais estão no conjunto de dados publicado.
- **Construção das tarefas** (apêndice C, p. 12): as de recuperação médica,
  FaqBacen e FaQuAD-IR têm um único documento certo por consulta ou um conjunto
  pequeno de candidatos.
- **Reprodutibilidade** (apêndice A, p. 11-12): placa A100 de 80 GB, biblioteca
  `mteb` 2.12, revisão fixada de cada conjunto. Código e resultados publicados;
  os dados por modelo têm o DOI 10.57967/hf/9491.
- **Seleção de itens pela teoria de resposta ao item** (apêndice G, p. 14):
  fora do escopo deste trabalho.

## Números por modelo, do conjunto de dados publicado

Fonte complementar ao artigo: `MTEB-BR/mteb-pt-results`, arquivo
`leaderboard/data.json`, do mesmo autor. Lidas duas revisões: `84c8fc47`
(gerada em 01/12/2026, 156 modelos) e `62f26e6b` (22/12/2026, 175 modelos). Os
valores abaixo são iguais nas duas. Média simples das seis tarefas de
recuperação, modelos de vetor de até 350 milhões de parâmetros:

| Modelo | Parâmetros (total) | Vetor | Recuperação |
|---|---|---|---|
| mSlideOn | 339 milhões | esparso, 32.768 | 0,6761 |
| voyage-4-nano | 346 milhões | denso, 2.048 | 0,6540 |
| EmbeddingGemma-300m | 308 milhões | denso, 768 | 0,6535 |
| colibri-embed-ptbr (do autor do MTEB-BR) | 151 milhões | denso, 768 | 0,6516 |
| Arctic-embed-m-v2.0 | 305 milhões | denso, 768 | 0,6260 |
| multilingual-E5-base | 278 milhões | denso, 768 | 0,5502 |
| Serafim-100m-IR | 109 milhões | denso, 768 | 0,5185 |

**Leitura:** o EmbeddingGemma está entre os melhores modelos pequenos de vetor
denso, mas **não é o único primeiro**: o voyage-4-nano fica 0,0005 acima, o que
na prática é empate.

## Limitações

Declaradas pelo autor (p. 10-11), e são várias: documentos curtos e entrada
cortada em 512 unidades; conjuntos de recuperação pequenos (um deles com 50
consultas); **viés de registro para texto institucional e jurídico**, que
responde por seis das 22 tarefas; **texto de avaliação de produto e conversa não
estão representados**; serviços comerciais mudam sem aviso; parte do material
pode estar no treino dos modelos; e o painel é amostra de conveniência.

O autor também declara que não afirma que sua classificação esteja mais perto
da qualidade em uso real (p. 7).

Da leitura: **não há nenhuma tarefa com descrição de item ou de produto.**

## Relevância para este TCC

Dá a lista de candidatos para a bateria de testes e, mais importante, **muda o
que se espera do modelo de domínio**. Em `03-metodologia.tex`, sustenta a
entrada do EmbeddingGemma-300m na bateria.

### O que muda

1. **O modelo treinado em licitação tem contra si a evidência mais direta
   disponível.** [[lima-2026-helbert]] foi treinado só para prever palavra
   mascarada. Aqui, sobre texto brasileiro nativo, essa classe de modelo fica
   atrás na recuperação, e a causa apontada é o objetivo de treino. A hipótese de
   que "domínio ganha" tem de ser trocada por uma mais precisa: **domínio só
   ajuda se vier junto com ajuste para similaridade.**
2. **A classificação internacional não serve de atalho.** Escolher modelo pela
   tabela multilíngue é a decisão que este artigo mostra ser pouco confiável
   para o português.
3. **O candidato não precisa ser grande.** Há modelo de centenas de milhões de
   parâmetros perto do topo: cabe na máquina de trabalho, sem depender da que
   tem placa dedicada.
4. **Serviço comercial tem um custo que só aparece neste projeto.** O artigo
   registra que esses serviços mudam sem aviso. Um vetor que muda de um mês
   para o outro impede reconstituir uma pesquisa de preços como estava na data.
   Isso liga a escolha do modelo ao requisito de trilha: **modelo de pesos
   abertos, com versão fixada, é condição de reprodutibilidade**, não só de
   custo.
5. **O número do artigo do Serafim não se compara com o deste.** Lá a
   recuperação é medida em texto traduzido, a condição que o apêndice D mostra
   favorecer quem treinou na tradução ([[gomes-2025-serafim]]).

### O que não muda

**Nada aqui dispensa o teste próprio.** O conjunto não tem descrição de item, é
enviesado para prosa jurídica, e os primeiros colocados são indistinguíveis.
Serve para escolher **quem entra** na bateria, não quem ganha.

### Candidatos que saem desta leitura

Por classe, para que a bateria teste hipóteses e não só nomes:

| Classe | O que testa | Exemplo no artigo |
|---|---|---|
| Multilíngue de uso geral, tamanho médio | A linha de base de vetor | família multilíngue de uso geral, de 118 a 560 milhões; outro multilíngue de 568 milhões |
| Pequeno perto do topo | Se o tamanho importa neste dado | modelo de 308 milhões, 13º de 93 |
| Português ajustado para recuperação | Se a língua ajuda quando o objetivo é o certo | família de codificadores de sentença em português, variante de recuperação |
| Português só de palavra mascarada | O contraste negativo previsto | modelo geral de português; modelo de licitação |
| Grande, de pesos abertos | O teto alcançável sem serviço pago | modelo de 7,6 bilhões, 2º de 93. Se cabe na máquina de trabalho ou pede a que tem placa dedicada, é coisa a medir |

A camada estatística é aproveitável tal qual: reamostrar os 231 itens, relatar
intervalo e teste pareado, e **declarar empate quando for empate**.

## Citáveis

> "the gap reflects training objective and domain, not language specialization"
> (Stekel, 2026, p. 5 do preprint)

> "An encoder can thus carry probeable class signal without the metric geometry
> open-domain retrieval demands" (Stekel, 2026, p. 6 do preprint)

> "The multilingual leaderboard remains a useful first filter [...], but it
> cannot substitute for native evaluation." (Stekel, 2026, p. 7 do preprint)

> "closed APIs evolve silently" (Stekel, 2026, p. 10 do preprint)

## Backlinks

- [[gomes-2025-serafim]]
- [[schechter-vera-2025-embeddinggemma]]
- [[lima-2026-helbert]]
- [[justino-2025-recuperacao-precedentes]]
- [[rassin-2024-anotacao-parcial-recuperacao]]
- [[staudinger-2024-recuperacao-reprodutivel]]
- [[../decisões/2026-09-06-escopo-dos-modulos-e-desenho-da-avaliacao]]
