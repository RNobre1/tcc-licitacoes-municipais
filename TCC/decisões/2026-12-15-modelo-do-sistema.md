---
tipo: decisão
data: 2026-12-15
status: aceita pelo autor
tags: [decisão-relevante, arquitetura, a2, modelo, arctic, transformers, embeddings]
---

# O sistema adota o Arctic, com o `transformers` fixado na série 4

## Contexto

A bateria escolheu o Arctic-embed-M v2.0 como finalista na rodada de ajuste de
05/12 ([[2026-12-05-rodada-de-ajuste-da-bateria]]). O R1, julgado às cegas e com
a chave aberta em 14/12, saiu inconclusivo, com sinal a favor do Arctic contra o
BM25. Faltava decidir se o sistema em uso adota o modelo que a pesquisa avaliou.
O índice definitivo depende desta decisão e da A7
([[2026-12-15-armazenamento-da-colecao-nacional]]).

O obstáculo é técnico. O código do Arctic foi escrito para o `transformers` 4.x,
e o sistema usa o 5.23. No 5.x o modelo carrega, mas falha ao codificar. A
medição de 15/12 está em `docs/pesquisas/modelo-do-sistema-arctic.md` e achou
três caminhos que funcionam. Nos três, o cosseno mínimo contra os 231 vetores de
consulta gravados na bateria é de 0,99999988.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| Arctic, fixando `transformers==4.57.1` e `sentence-transformers>=5.1,<6` | Código original do modelo; é a mesma pilha que calculou os vetores da bateria; 18 ms por consulta na CPU; reversível em duas linhas | Três bibliotecas ficam abaixo da série atual; a suíte de integração ainda não rodou nessa pilha |
| Arctic, com o código do modelo corrigido para o 5.x | O sistema fica na série atual; mesma latência e mesmos vetores | O projeto passa a manter uma cópia de código de terceiros, que um 5.x mais novo pode quebrar |
| Arctic num processo separado | O resto do sistema fica no 5.x | Um segundo ambiente e um processo residente para um sistema de uma pessoa; partida de cerca de 5 s |
| Manter o E5 | Zero de código e de dependência | O E5 nunca foi julgado; validar o sistema em uso pediria até cerca de 1.390 pares novos julgados |

## Decisão

**Escolhida:** o Arctic, fixando `transformers==4.57.1` e
`sentence-transformers>=5.1,<6`. Com eles vêm `huggingface-hub` 0.36 e
`tokenizers` 0.22.

A classe de modelo do sistema recebe quatro ajustes, sem os quais os vetores não
saem iguais aos da bateria:

- o prefixo `query: ` na consulta;
- `trust_remote_code` com a revisão fixa;
- `config_kwargs` com `use_memory_efficient_attention=False` e `unpad_inputs=False`;
- comprimento máximo de 8.192 tokens.

## Justificativa

O sistema e a evidência passam a ser o mesmo modelo. Manter o E5 custaria menos
código, mas deixaria o sistema sem a validação que a pesquisa construiu para o
finalista.

Entre os caminhos do Arctic, fixar a série 4 é a mudança menor e reversível. Usa
o código do modelo sem cópia a manter, e a igualdade dos vetores vale por
construção, porque é a pilha que os calculou. A latência medida é igual nos três
caminhos: 18,6 ms de mediana na CPU e 11,4 ms na GPU do Mac.

## Consequência

- A troca de dependência é feita com TDD. A suíte inteira, unitária e de
  integração, roda antes de integrar.
- A conferência dos vetores contra a bateria vira teste: cosseno de pelo menos
  0,9999 nas consultas gravadas.
- O índice definitivo é construído com os vetores do Arctic já calculados na
  bateria, um por descrição distinta, replicados para cada item, como decidido
  na A7.
- O E5 continua disponível para comparação, mas deixa de ser o modelo do
  sistema. O provisório de 24/11
  ([[2026-11-24-modelo-provisorio-da-busca]]) fica substituído.

## Critério de revisão

- A suíte de integração falhar na série 4, ou a ingestão diária (A3) precisar de
  algo que só existe no 5.x: passa-se ao código corrigido, que já foi medido.
- A série 4 deixar de receber correção de segurança relevante: código corrigido
  ou exportação para ONNX.
- A medição do R1 ser refeita e o Arctic perder para o BM25.

## Backlinks

- [[2026-12-03-modelos-da-bateria]]
- [[2026-12-15-armazenamento-da-colecao-nacional]]
- `docs/pesquisas/modelo-do-sistema-arctic.md`
