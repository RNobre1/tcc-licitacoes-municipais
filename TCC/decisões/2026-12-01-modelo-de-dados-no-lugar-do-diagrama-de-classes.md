---
tipo: decisão
data: 2026-12-01
status: aceita
tags: [texto, diagramas, modelo-de-dados, orientação]
---

# O modelo de dados relacional e vetorial fica no lugar do diagrama de classes

## Contexto

A reunião de 10/11 pediu diagrama de sequência e diagrama de classes. O texto
entregou, no lugar do diagrama de classes, o modelo de dados: as tabelas do
PostgreSQL ao lado da coleção do Qdrant, ligadas pelo identificador do item. Na
reunião de 01/12, o autor apresentou a troca.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Modelo de dados relacional e vetorial | Mostra o recorte de banco de dados, que é o que motiva a orientação: as duas bases e o que liga uma à outra | Não mostra o comportamento das classes |
| B. Diagrama de classes | Documenta a estrutura do código orientado a objetos | O sistema é organizado em torno dos dados, e os modelos do arcabouço já são as tabelas; repetiria o modelo de dados com outra notação |

## Decisão

**Escolhida:** A. A orientação aprovou: "também fica bom só o modelo de dados",
"um se comunicando com o outro".

## Justificativa

O comportamento já está nos diagramas de sequência. O que falta ao leitor é ver
onde cada dado mora e como as duas bases concordam, e é isso que o modelo de
dados mostra.

## Consequência

Não entra diagrama de classes no texto. O modelo de dados é atualizado quando o
esquema mudar.

## Critério de revisão

Se a versão em artigo ou a banca pedir a estrutura do código.

## Backlinks

- [[../sessões/2026-12-01]]
