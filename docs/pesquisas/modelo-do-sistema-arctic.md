---
tipo: pesquisa
titulo: "O sistema pode adotar o Arctic? Custo de cada caminho contra o `transformers` 5.x (A2)"
status: decidida pelo autor em 15/12 — ver TCC/decisões/2026-12-15-modelo-do-sistema.md
criado: 2026-12-15
autor: Rafael Nobre de Souza
relacionado:
  - docs/projeto.md
  - docs/tasks/backlog.md
  - docs/pesquisas/modelos-candidatos-bateria.md
  - docs/pesquisas/r1-na-escala-nacional.md
  - docs/pesquisas/armazenamento-da-colecao-nacional.md
tags: [pesquisa, modelo, arctic, transformers, a2, embeddings, medição]
---

# O sistema pode adotar o Arctic?

> **Como ler.** O que foi **medido** vem com número; o que é **inferência minha** está marcado
> \[Inf.]. Nenhum texto de consulta ou de descrição aparece aqui. Siglas na primeira menção: A2 é o
> item do backlog; R1 é o critério de aceitação da busca (precisão no top-10 julgada às cegas contra
> o BM25); BM25 é a busca por palavras; ONNX (*Open Neural Network Exchange*) é um formato de modelo
> executável fora do `transformers`; MPS é a GPU do Mac; p50 e p95 são a mediana e o percentil 95
> da latência; `cos` é o cosseno entre o vetor que eu calculei e o vetor gravado na bateria.

## Resumo

| Pergunta | Resposta |
| --- | --- |
| O Arctic roda no sistema como está? | **Não.** Com o `transformers` 5.23 do sistema o modelo carrega e **falha ao codificar** (`IndexError`). E, qualquer que seja o caminho, a classe `SentenceTransformerEmbeddingModel` precisa de ajustes que ela não tem: prefixo, `trust_remote_code`, `config_kwargs` e comprimento máximo (seção 2) |
| Há caminho que funcione? | **Três**, todos com `cos` mínimo de **0,99999988** contra os 231 vetores gravados, **nenhum abaixo de 0,9999**: fixar o `transformers` 4.57.1 no sistema; um processo separado só para codificar a consulta; corrigir o código do modelo para o 5.x |
| Qual custa menos? | **Fixar o 4.x** (`transformers==4.57.1`, `sentence-transformers` abaixo de 6): duas linhas de dependência, código do modelo intacto, a mesma pilha que gerou os vetores da bateria. Plano B: o código do modelo corrigido para o 5.x |
| Quanto custa a consulta? | **18 ms** (CPU) e **11 ms** (MPS) de mediana por consulta; p95 de 30 e 16 ms. O E5 do sistema atual: 15 e 10 ms. A diferença de latência entre os caminhos é nula; **a diferença é operacional** |
| E manter o E5 no sistema? | Custa zero de código e **custa a evidência**: o E5 nunca foi julgado no R1 (só Arctic e BM25), e no ajuste ficou com Recall\@10 de 0,0461 contra 0,0861 do Arctic |
| ONNX | **Não medido**: exigiria instalar um pacote novo, o que pede decisão própria. Os três caminhos medidos funcionam, então o ONNX **não** virou o candidato provável |

## 1. O ponto de partida

* O Arctic (`Snowflake/snowflake-arctic-embed-m-v2.0`, revisão `95c2741…`) executa o código do
  próprio repositório (`trust_remote_code`), escrito para o `transformers` 4.x.
* Os vetores da bateria (231 consultas, 9.929.067 descrições) foram calculados com o
  `transformers` 4.57.1 e o `sentence-transformers` 5.1.2, com prefixo `query: `, comprimento máximo
  de 8.192 e `config_kwargs` `use_memory_efficient_attention=false`, `unpad_inputs=false`.
* O sistema usa `transformers` 5.23.0, `sentence-transformers` 6.3.0, `huggingface-hub` 2.4.0,
  `tokenizers` 0.23.3, `torch` 2.15.0, Python 3.14.8.

## 2. O que quebra e por quê

**No `transformers` 5.x (provado, com causa):**

1. O modelo carrega, mas `encode` falha com `IndexError: index 4328214624 is out of bounds … size
   32`. Causa: o 5.x constrói o modelo no dispositivo *meta*, e os *buffers* não persistentes do
   código remoto (`position_ids`, `inv_freq`, `cos_cached`, `sin_cached`) ficam com **lixo de
   memória**. `low_cpu_mem_usage=False` não resolve.
2. Um segundo defeito, escondido pelo primeiro: o método `get_extended_attention_mask` foi **removido**
   de `PreTrainedModel` no 5.x (`AttributeError`).

**Na classe do sistema, em qualquer caminho** (`code/semantic_index/embedding.py`):

| Falta | O que acontece sem ela (medido) |
| --- | --- |
| Prefixo `query: ` para o Arctic (a classe só o aplica a nomes com "e5") | `cos` mínimo **0,694**, média 0,935, **231 de 231 abaixo de 0,9999** |
| `trust_remote_code=True` | o modelo não carrega |
| `config_kwargs` com `use_memory_efficient_attention=false`, `unpad_inputs=false` | falha com `AssertionError: please install xformers` |
| Comprimento máximo de 8.192 (`max_seq_length`) | o vetor de textos longos muda \[Inf.]; as consultas da bateria são curtas, então o efeito aparece nas descrições longas |

Ou seja: **adotar o Arctic custa essas mudanças na classe**, mais o caminho escolhido abaixo.
O `trust_remote_code` executa código baixado do Hub; com a revisão fixa, o código que roda é o que
foi lido. O projeto já tem a política de adiar releases por uma semana (`exclude-newer`), e esta é a
mesma preocupação.

## 3. Os caminhos, medidos

Condições: Mac M4, **janela quieta** (nenhuma outra medição rodando; o container do Qdrant parado
ou ocioso), três repetições por caminho, mediana das três; uma consulta por vez (lote 1), três
aquecimentos descartados, 231 consultas por repetição. As medições anteriores, feitas com o Qdrant
carregando (carga média ~4,5), davam o dobro e foram descartadas.

| Caminho | CPU p50 / p95 (ms) | MPS p50 / p95 (ms) | `cos` mínimo | Abaixo de 0,9999 | Pico de RAM (CPU / MPS) | Partida |
| --- | --- | --- | --- | --- | --- | --- |
| **(1) Fixar `transformers` 4.57.1 no sistema**, em processo | 18,6 / 29,7 | 11,4 / 16,1 | 0,99999988 | 0 de 231 | 1.290 / 956 MiB | importação 1,9 s, carga 2,9 s |
| **(2) Processo separado** (pilha 4.x) | 18,6 / 30,0 | 11,6 / 17,0 | 0,99999988 | 0 de 231 | não medido (da ordem do (1) \[Inf.]) | **4,7 a 4,9 s** até ficar pronto |
| (2b) Processo novo a cada consulta | **2.106** / 2.958 | **2.695** / 3.470 | 0,99999988 | 0 de 5 | | inviável por consulta |
| **(3) Código do modelo corrigido para o 5.x** | 18,2 / 30,2 | 11,3 / 16,2 | 0,99999988 | 0 de 231 | 1.347 / 1.019 MiB | importação 1,7 s, carga 0,7 s |
| Referência: E5 no sistema atual | 15,2 / 23,8 | 10,1 / 14,6 | 0,99999988 | 0 de 231 | 1.246 / 1.024 MiB | |

O (2b) tem só 5 consultas e foi medido antes da janela quieta; serve para mostrar a ordem de
grandeza (segundos), não um valor fino. A diferença entre (1), (2) e (3) está dentro do ruído das
repetições (faixa de 0,2 a 3 ms entre repetições).

### (1) Fixar o 4.x no sistema

* **Conflito de dependências (provado pelo resolvedor):** `sentence-transformers` 6.3.0 exige
  `huggingface-hub` ≥ 1.3, e o `transformers` 4.57.1 exige `huggingface-hub` < 1.0. Portanto é
  preciso baixar também o `sentence-transformers` para a série 5.x (`>=5.1,<6`) e, por tabela, o
  `huggingface-hub` (0,36) e o `tokenizers` (0,22). O resolvedor (sem a data de corte `exclude-newer` do projeto) aceita o conjunto
  (`transformers` 4.57.1, `sentence-transformers` 5.7.0, `huggingface-hub` 0,36.2, `tokenizers`
  0,22.2); **medi com 5.1.2 / 0,36.0 / 0,22.1**, a pilha que calculou a bateria.
* **O que quebra no projeto:** a suíte unitária (1.210 testes) **passa nas duas pilhas** (5.23 e
  4.57.1). A suíte de **integração (Qdrant e PostgreSQL) não foi rodada**; precisa rodar antes de
  adotar.
* **Prós:** uma linha em `pyproject.toml`; **código do Arctic intacto** na revisão fixa; a mesma
  pilha da bateria, então a igualdade dos vetores vale por construção e foi confirmada (`cos`).
* **Contras:** o projeto passa a ficar **abaixo da série atual** de três bibliotecas; atualizações
  de segurança do 4.x dependem de a série ser mantida \[não verifiquei]; o E5 e qualquer modelo
  novo herdam a restrição.

### (2) Processo separado só para codificar a consulta

* Funciona com a pilha 4.x num ambiente à parte (o que usei: `arctic-lib` no `PYTHONPATH`). O
  trabalhador fica residente e conversa por linhas JSON no canal padrão.
* **A latência não muda** (18,6 e 11,6 ms); o custo é a **partida de 4,7 a 4,9 s** e **um segundo
  ambiente de dependências**, mais ciclo de vida do processo (reinício, falha, memória residente da ordem de 1 GB \[Inf.]) para um sistema de uma pessoa.
* Um processo novo por consulta custa 2,1 a 2,7 s: **inviável**.
* **Prós:** o resto do sistema fica no 5.x. **Contras:** é o caminho com mais peças móveis.

### (3) Corrigir o código do modelo para o 5.x

* Duas alterações em `modeling_hf_alibaba_nlp_gte.py`, cerca de 25 linhas: (a) reconstruir os
  *buffers* não persistentes (`inv_freq` e o cache de cosseno e seno do `RotaryEmbedding`;
  `position_ids` do módulo de embeddings) em `_init_weights`; (b) trocar a chamada ao método removido
  por uma cópia local do `get_extended_attention_mask` do 4.x, só a parte de codificador.
* Funciona com o `transformers` 5.23 e o `sentence-transformers` 6.3.0, **sem baixar nada**.
* **Prós:** o sistema fica na série atual. **Contras:** é preciso **manter uma cópia do código do
  modelo** (diretório local com os pesos por *link*), presa à revisão `95c2741…`; um `transformers`
  5.x mais novo pode quebrá-la \[Inf.]; o `trust_remote_code` passa a rodar um arquivo **nosso**, que
  precisa estar versionado ou documentado. Eu não versionei a cópia (é código de terceiros).

### (4) ONNX — não medido

Um pacote novo (`onnxruntime`), mesmo num ambiente descartável, exige decisão própria, e não a
tomei. O que a documentação e o repositório do modelo dizem:

* O repositório do Arctic, na **mesma revisão** (`95c2741…`), já traz `onnx/model.onnx` (1.169 MiB,
  FP32), `model_fp16` (585), `model_int8` / `model_quantized` / `model_uint8` (297), `model_q4`
  (805), `model_q4f16` (430) e `model_bnb4` (798 MiB). Portanto **não é preciso exportar**.
* Se fosse exportar, a documentação do Optimum diz que uma arquitetura personalizada com
  `trust_remote_code` exige `custom_onnx_configs`.
* Um ONNX dispensaria o `transformers` na hora de **codificar** (a tokenização continua a cargo do
  `tokenizers`, que o `sentence-transformers` já traz) e portanto o conflito 4.x contra 5.x. As
  variantes quantizadas provavelmente **não** chegam a `cos` ≥ 0,9999 \[Inf., não verificado]; só
  a FP32 e talvez a FP16 teriam chance.
* **Custo:** um pacote novo, mais o código de tokenização e *pooling* a reproduzir fora do
  `sentence-transformers`, mais a verificação do `cos`.
* Os três caminhos medidos funcionam e têm custo baixo, então **o ONNX não é o candidato provável**.
  Só valeria se (1) e (3) falhassem.

## 4. A alternativa: manter o E5 no sistema e declarar o Arctic só finalista da bateria

| Lado | Custo |
| --- | --- |
| **Manter o E5** | **Zero de código e de dependência**: roda no 5.x, 15 ms e 10 ms de mediana. Os vetores de passagem do E5 também estão na bateria |
| | **A evidência não acompanha o sistema.** A medição do R1 julgou **só o Arctic e o BM25** (precisão@10 0,586 contra 0,501; diferença de +0,084, intervalo de 95% de +0,040 a +0,128, **inconclusiva** frente à margem de 0,05). O E5 nunca foi julgado |
| | No ajuste (92 itens) o Recall\@10 foi 0,0861 (Arctic), 0,0461 (E5), 0,0403 (EmbeddingGemma), 0,0326 (BM25), 0,0203 (Serafim) |
| | Para dizer que o sistema em uso foi validado, seria preciso **julgar o E5**: no máximo 139 × 10 = **1.390 pares** novos (limite superior; a sobreposição com os pares já julgados não foi medida, porque a lista do top-10 não está guardada no arquivo do ajuste). É trabalho da julgadora |
| **Adotar o Arctic** | Três a quatro mudanças na classe (seção 2) + o caminho (1) ou (3) + rodar a suíte de integração. Algumas horas de trabalho \[Inf.] |
| | O sistema e a evidência passam a ser **o mesmo modelo** |

## 5. Recomendação e o que a mudaria

**Recomendo adotar o Arctic pelo caminho (1): fixar `transformers==4.57.1` e
`sentence-transformers>=5.1,<6`**, mais os ajustes da classe (prefixo, `trust_remote_code`, `config_kwargs`, comprimento máximo). Motivos: é a mudança menor e
reversível (duas linhas de dependência mais os parâmetros da classe); usa o **código original do modelo**, sem cópia a
manter; é a **mesma pilha que calculou a bateria**, de modo que a igualdade dos vetores não depende
de um remendo; e a latência (18 e 11 ms) é a mesma dos outros caminhos. Manter o E5 custa menos
código, mas deixa o sistema sem a validação que a pesquisa construiu para o finalista.

**O que me faria mudar:**

* A suíte de integração falhar no 4.x, ou o resto do projeto (a ingestão diária da A3, que também
  vai codificar as descrições novas) precisar de algo só do 5.x: **caminho (3)**, o código corrigido,
  já medido.
* O 4.x deixar de receber correções de segurança relevantes: **caminho (3)**, ou o ONNX, se (3)
  quebrar numa versão nova do 5.x.
* O autor preferir não alterar a pilha do sistema e não manter uma cópia de código: **caminho (2)**,
  ao custo da operação de um segundo processo.
* O autor concluir que o R1 inconclusivo não sustenta adotar o Arctic: manter o E5 e julgar o E5
  (1.390 pares no máximo) para ter a evidência do sistema em uso.

## 6. Limites

* Latência de **uma consulta por vez** (lote 1). A **codificação em lote** das descrições novas da
  ingestão diária (A3) **não foi medida**.
* Mac M4 com torch 2.15, Python 3.14.8; sem GPU dedicada além da MPS. A latência em outra máquina ou
  num servidor hospedado (A8) muda.
* O `cos` foi conferido nas **231 consultas**; os vetores de **passagem** da bateria não foram
  recalculados.
* O ONNX não foi medido; as afirmações sobre ele vêm do repositório e da documentação do Optimum,
  lidos em 14/12.
* A suíte de integração não foi rodada em nenhuma das pilhas.
* A cópia corrigida do código do modelo (caminho 3) ficou fora do repositório, por ser código de
  terceiros; as duas alterações estão descritas acima.

## 7. Reprodução

Script: `code/scripts/a2_query_encoder_bench.py` (`encode`, `worker`, `ipc`), com os vetores
gravados da bateria como referência. Resultados brutos fora do repositório.
