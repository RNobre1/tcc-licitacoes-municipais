---
tipo: pesquisa
titulo: "Geração do ETP e do TR: modelo, custo e política de dados (A4)"
data: 2026-12-23
status: parcial. Nenhuma avaliação independente em português das versões atuais dos modelos foi encontrada, e nenhum modelo foi executado. O protocolo da seção 7 é o que falta para escolher.
---

# Geração do ETP e do TR: modelo, custo e política de dados

## 1. Contexto e perguntas

O sistema vai gerar a minuta do Estudo Técnico Preliminar (ETP), com as quinze seções na ordem do município (RF04), e a do Termo de Referência (TR) a partir dos mesmos dados (RF05). A servidora revisa e edita tudo antes de exportar (RF33). A direção de 01/12, com a orientação de acordo, é usar um modelo de linguagem por API externa, barato o bastante para um órgão pequeno. O autor escolhe o modelo em janeiro ou fevereiro. Esta nota recomenda e não decide.

1. O que a literatura diz sobre gerar documento administrativo ou jurídico com modelo de linguagem?
2. Quais modelos são candidatos, e com que evidência em português?
3. Quanto custa um processo?
4. O que pode sair da máquina?
5. Como escolher entre os candidatos sem gosto pessoal?
6. Que forma de geração usar?

Marcas usadas: **[Fonte]** para o que um texto ou uma página diz, **[Conta]** para aritmética minha e **[Inf.]** para inferência minha.

**Conflito de interesse:** esta pesquisa foi feita com um assistente de IA da Anthropic, uma das fornecedoras comparadas.

## 2. Veredito

- **Gerar seção a seção, com o código montando o documento.** Número, quantidade, valor, data, base legal e identificador são inseridos pelo código. O modelo escreve só a prosa.
- **Nenhum valor de orçamento vai ao modelo**, seja o orçamento sigiloso ou não. A regra única dispensa controlar a marca de sigilo por processo [Inf.].
- **O custo não decide.** Um processo custa de R$ 0,04 a R$ 1,61 nos dois modelos mais baratos e, no mais caro da tabela e no cenário alto, R$ 32,28 [Conta].
- **A qualidade em português ainda não se decide pelo que foi publicado.** As comparações que achei são de versões anteriores e foram feitas por uma das fornecedoras comparadas.
- **Recomendação provisória: Maritaca, no processamento em território brasileiro (br-sp)**, porque os termos declaram que dado de API não treina modelo e que a inferência fica no Brasil. A confirmação vem do protocolo de fevereiro, com cinco fornecedores.

## 3. O que a literatura diz

**Tempo.** No estudo mais próximo, sobre cartas de resposta a impugnação de multa em Amsterdam, um sistema com GPT-4o e recuperação de pareceres anteriores teve 81% do texto mantido pelo jurista e economia de 50% a 70% nos casos simples [4]. A economia é comparada com uma estimativa histórica, sem grupo de controle, e as cartas ficaram mais longas na maioria dos casos. Um ensaio randomizado no Banco Central da Irlanda, ainda pré-publicação, mediu 33 minutos contra 50 numa tarefa de extrair e resumir um documento longo (queda de 34%) e nota 17% maior; na tarefa de análise de dados a nota caiu 12% [3]. Uma revisão narrativa brasileira (40 estudos, 28 lidos por ela em texto completo) relata 40% menos tempo na redação de TR no IFSC, dado que ela toma de outra fonte e que não li na origem [12]. Não achei medida de tempo para o ETP sob a Lei 14.133 [Inf. sobre a busca].

**Erro de citação legal.** Ferramentas comerciais de pesquisa jurídica com recuperação erraram ou citaram fonte que não sustenta a afirmação em 17% a 33% das consultas; o artigo cita 58% a 82% para modelos genéricos em perguntas jurídicas [1]. O corpus é dos Estados Unidos e a tarefa é pesquisa, e não redação, então a transferência para o ETP é inferência. Os autores consideram inadequado, nessa tarefa, deixar a própria ferramenta se conferir.

**Recuperar lei e modelos antes de gerar.** Reduz o erro e não o elimina [1]. Num trabalho sobre editais, a similaridade com o documento real subiu de 12,55 (modelo sozinho) para 29,42 com recuperação e 77,74 com o arranjo completo de documento parecido, modelo de Word e preenchimento [6]. É pré-publicação de poucas páginas, sem tamanho de amostra nem teste estatístico, e similaridade não mede correção.

**Seção a seção contra documento inteiro.** Em textos longos com muitas restrições, de domínios não jurídicos, planejar, gerar por partes e revisar superou a geração de uma vez, ao custo de cerca de 2,8 vezes os tokens de saída e 10 vezes os tokens totais [7]. Um sistema italiano de documentos administrativos gera seção a seção a partir de um documento-modelo, pergunta ao usuário o dado que falta e alerta que passos separados podem perder a dependência entre seções; não traz avaliação quantitativa [5]. Não achei comparação feita com ETP ou TR.

**Confiança excessiva do revisor.** Num experimento com 2.784 participantes, exigir que o revisor corrigisse o erro, em vez de só marcá-lo, levou a menos correções e a mais erros aceitos; quem tinha atitude favorável à IA aceitou mais sugestão errada; erro de interpretação de regra foi pego em 31% das vezes, contra 82% do erro de digitação; e mais tempo na tela veio com mais acerto [2]. A tarefa era extrair tabelas. A revisão brasileira relata que uma ferramenta de conferência do TRE-GO teve 92,3% de acerto agregado e achou só 6 de 45 não conformidades, com confiança máxima em respostas erradas [12], dado que não li na origem.

**Português e compras públicas.** A revisão [12] analisa 40 estudos e conclui que o apoio de IA foi medido na pesquisa de preços e é quase só proposta no ETP: ela encontra proposta para cinco dos treze elementos do art. 18 e nenhuma para a justificativa de parcelamento nem para o posicionamento conclusivo. Alerta ainda que a minuta gerada pode herdar cláusula restritiva do modelo que a alimenta, e que a assinatura mantém o servidor responsável. Recomenda registrar no processo o uso de IA e a revisão.

O que isso muda no projeto [Inf.]: a lista de dispositivos permitidos por seção, a marcação do trecho a conferir (RF09) e a lacuna visível (RF14) são o que responde a [1] e a [2]. Aprovar a minuta não pode ser um clique.

## 4. Quais modelos são candidatos

### Evidência em português formal

| Comparação | Quem fez e quando | O que mediu | Resultado |
|---|---|---|---|
| OAB-Bench e outros, no relatório do Sabiá-4 [11] | Maritaca e Jusbrasil, fevereiro de 2026 | redação de peça (0 a 10) e conhecimento de lei (%) | Gemini 3 Pro 9,05 e 8,90; GPT-5.2 8,07 e 8,73; Sabiá-4 7,49; Sabiazinho-4 7,02; Qwen3 235B 6,33; Gemini 2.5 Flash-Lite 6,25; gpt-oss-120b 6,01. Lei: Sabiá-4 97,4; GPT-5.2 84,0 e 86,3; Qwen3 65,9; gpt-oss 52,3 |
| CAPITU [10] | Maritaca e Jusbrasil, março de 2026 | obedecer instrução verificável, em contexto literário (%, critério estrito) | GPT-5.2 91,5 (98,5 com raciocínio); Gemini 3 Flash 89; Sabiazinho-4 87; Claude Sonnet 4.5 86; Sabiá-4 84,5; Qwen3 79,5 a 84; Claude Haiku 4.5 73,5 |
| OAB-Bench [9] | Maritaca, 2025 | redação de peça, juiz automático conferido contra humano em só três provas | Claude 3.5 Sonnet 7,93; GPT-4o 6,87; Sabiá-3 6,55; Qwen2.5-72B 5,21 |

**As três tabelas são de fornecedora interessada.** O conjunto de leis de [11] ainda não é público. Todas tratam de versões anteriores às que hoje estão à venda. Não achei avaliação independente em português do Claude 5.5 ou 5.6, do GPT-6, do Gemini 3.5 ou 3.8, do S5 (lançado pela Maritaca em 03/11, sem comparação publicada na página de lançamento) nem do Mistral Large 4.

### Lista para o protocolo

| Candidato | Fornecedor | Por que entra | Ressalva |
|---|---|---|---|
| Sabiá-4 br-sp (incluir o S5 br-sp, na mesma conta) | Maritaca | especializado em direito brasileiro, inferência no Brasil | evidência é da própria empresa |
| Claude Haiku 5.5 | Anthropic | barato | sem camada gratuita, sem região no Brasil |
| Gemini 3.8 Flash | Google | família bem colocada em [10] e [11] | preço dobra em 01/01/2027 |
| GPT-6 Luna | OpenAI | barato | sem região no Brasil |
| Qwen3 235B, pesos abertos, no AWS Bedrock de São Paulo | Alibaba, servido pela AWS | pesos abertos (Apache 2.0), processamento na região | abaixo da maioria dos fechados em [11] |

Fica de reserva o Mistral Large 4, por treinar com o que recebe salvo oposição (seção 6).

### Modelo local

A direção de 01/12 já descarta o modelo local, e eu não medi nenhum. **A literatura lida sustenta mal essa escolha.** Em instruções verificáveis, um aberto pequeno com raciocínio (Qwen3-8B) ficou em 81,5%, acima do Claude Haiku 4.5 [10]. Em redação jurídica e conhecimento de lei, o aberto grande gpt-oss-120b ficou abaixo da maioria e teve a menor nota em conhecimento de lei [11], mas nenhuma comparação lida mede nessas tarefas um modelo que caiba num computador de 16 GiB. Se o texto do TCC for defender a escolha, o protocolo pode levar um modelo local pequeno como linha de comparação. Essa inclusão é decisão do autor.

## 5. Quanto custa um processo

### Tokens

Premissas, todas minhas, porque não rodei tokenizador nem modelo. O número de chamadas vem da estrutura: quinze seções no ETP (RF04) e os elementos de *a* a *j* do art. 6º, XXIII, no TR.

| | Cenário baixo | Cenário alto |
|---|---|---|
| Chamadas ao modelo: ETP e TR | 10 e 6 | 15 e 10 |
| Entrada por chamada | 3.000: instruções 800, lei 600, modelo aprovado 800, dados 800 | 23.000: instruções 2.000, lei 2.000, modelos 4.000, 150 itens a 100 |
| Saída por chamada | 375 (250 palavras a 1,5 token) | 3.000 (600 palavras a 2,2, mais cerca de 1.700 de raciocínio, cobrado como saída) |
| Gerações por seção | 1 | 3 |

| [Conta] | ETP entrada | ETP saída | TR entrada | TR saída | Total entrada | Total saída |
|---|---|---|---|---|---|---|
| Baixo | 30.000 | 3.750 | 18.000 | 2.250 | 48.000 | 6.000 |
| Alto | 1.035.000 | 135.000 | 690.000 | 90.000 | 1.725.000 | 225.000 |

O RNF06 admite 1.500 itens. Mandar essa lista inteira em cada chamada daria perto de 150 mil tokens por chamada: o certo é mandar um resumo por grupo [Inf.].

### Preço por milhão de tokens

Consulta em 23/12/2026, em página oficial, sem desconto.

| Modelo | Entrada | Saída | Fonte |
|---|---|---|---|
| Claude Haiku 5.5 | US$ 0,10 | US$ 0,50 | [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) |
| Claude Sonnet 5.6 (referência) | US$ 2,00 | US$ 10,00 | idem |
| GPT-6 Luna | US$ 0,10 | US$ 0,50 | [OpenAI](https://developers.openai.com/api/docs/pricing) |
| Gemini 3.8 Flash, a partir de 01/01/2027 | US$ 1,50 | US$ 7,50 | [Google](https://aistudio.google.com/docs/pricing) |
| Sabiá-4 br-sp | R$ 6,50 | R$ 26,00 | [Maritaca](https://www.maritaca.ai/en/pricing) (R$ 5 e 20, mais 30%) |
| S5 br-sp | R$ 0,65 | R$ 3,25 | idem |
| Qwen3 235B, São Paulo | US$ 0,264 | US$ 1,056 | [AWS, lista de preços da região](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/current/sa-east-1/index.json) |
| Mistral Large 4 (reserva) | US$ 0,70 | US$ 2,10 | [Mistral](https://docs.mistral.ai/inference/pricing) |

### Custo por processo (ETP e TR) e por ano

PTAX de venda de 22/12/2026, R$ 5,6635 ([BCB](https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/aplicacao)); a de 23/12 ainda não tinha sido publicada na hora da consulta. [Conta]

| Modelo | Processo, baixo a alto | 50 processos por ano | 200 processos por ano |
|---|---|---|---|
| S5 br-sp | R$ 0,05 a 1,85 | R$ 3 a 93 | R$ 10 a 370 |
| Claude Haiku 5.5 | R$ 0,04 a 1,61 | R$ 2 a 81 | R$ 9 a 323 |
| GPT-6 Luna | R$ 0,04 a 1,61 | R$ 2 a 81 | R$ 9 a 323 |
| Qwen3 235B | R$ 0,11 a 3,92 | R$ 5 a 196 | R$ 22 a 785 |
| Sabiá-4 br-sp | R$ 0,47 a 17,06 | R$ 23 a 853 | R$ 94 a 3.412 |
| Gemini 3.8 Flash | R$ 0,66 a 24,21 | R$ 33 a 1.211 | R$ 133 a 4.842 |
| Mistral Large 4 | R$ 0,26 a 9,51 | R$ 13 a 476 | R$ 52 a 1.903 |
| Claude Sonnet 5.6 | R$ 0,88 a 32,28 | R$ 44 a 1.614 | R$ 177 a 6.456 |

O setor declarou cerca de dez contratações por semana somando todas as modalidades, o que passaria de 200 por ano se todas gerassem as duas peças; a fatia que de fato gera ETP e TR não foi medida [Inf.]. A tabela escala linearmente.

### Desconto, cache e camada gratuita

- **Lote:** metade do preço na Anthropic, OpenAI, Google, Mistral e AWS; a Maritaca anuncia até 50% em lote ou em horário noturno. Não serve à edição interativa. Na Anthropic o lote guarda os dados por 29 dias e não entra na retenção zero.
- **Cache do prefixo repetido:** a leitura de cache custa US$ 0,01 por milhão no Haiku e no GPT-6 Luna e US$ 0,10 no Sonnet. Reduz o cenário alto; não descontei.
- **Residência:** br-sp da Maritaca custa 30% a mais; residência regional na OpenAI, 10%; inferência só nos EUA na Anthropic, 10%.
- **Camada gratuita:** no Gemini, o conteúdo é usado para melhorar os produtos e pode ser lido por revisores humanos, e os termos mandam não enviar dado sensível, confidencial ou pessoal. Na OpenAI há tokens gratuitos só para organizações elegíveis que compartilham os dados para treino. A Anthropic não tem camada gratuita (crédito mínimo de US$ 5). A Maritaca não anuncia crédito gratuito. No modo gratuito da Mistral os dados podem treinar, salvo oposição. **O sistema não deve usar camada gratuita.**

## 6. O que pode sair da máquina

### Classes dos campos

| Campo | Classe | Regra proposta |
|---|---|---|
| Descrição do objeto e dos itens, unidades, quantidades | destinado à publicação; o art. 24 mantém os quantitativos divulgados mesmo com orçamento sigiloso | manda |
| Justificativas e requisitos escritos pela servidora | destinado à publicação; pode trazer dado pessoal digitado | manda depois de verificado |
| Trechos de lei e de modelos aprovados, já sem nomes | público ou interno sem dado pessoal | manda |
| Nome do município, do órgão e da secretaria | público, mas desnecessário à redação | marcador |
| Nome, cargo, matrícula, CPF, e-mail, telefone, assinatura de servidor | dado pessoal (LGPD, art. 5º, I) | marcador, ou nem entra |
| Número do processo, dotação | identificador desnecessário à redação | o código insere |
| Cotação, nome e contato de fornecedor pessoa física ou MEI | dado pessoal | nunca |
| Saúde, deficiência ou outra informação sensível de pessoa identificável (demanda judicial de medicamento, aluno) | dado pessoal sensível (art. 5º, II) | nunca |
| Valor estimado, preço unitário, memória de preço, mapa de cotação | orçamento; sigiloso quando assim declarado (Lei 14.133, art. 24) | nunca, sigiloso ou não |

A LGPD exige usar o mínimo de dado pessoal necessário (art. 6º, III). O nome do órgão não é dado pessoal: o marcador ali é precaução, porque o nome não acrescenta nada à redação.

### O que cada fornecedor faz com o que recebe

API paga, páginas consultadas em 23/12/2026.

| Fornecedor | Treina com o dado? | Retenção | Onde | Retenção zero | Contrato cita a ANPD? |
|---|---|---|---|---|---|
| Anthropic | não, salvo adesão ou envio de retorno | [30 dias](https://privacy.claude.com/en/articles/7996866); conteúdo sinalizado, até 2 anos | [só "global" ou EUA](https://platform.claude.com/docs/en/manage-claude/data-residency) | sob aprovação | o [adendo de tratamento](https://www.anthropic.com/legal/data-processing-addendum) de 24/02/2025 cita só as cláusulas europeias |
| OpenAI | não, salvo adesão; a [página de compartilhamento](https://help.openai.com/en/articles/10306912-sharing-feedback-evaluation-and-fine-tuning-data-and-api-inputs-and-outputs-with-openai) ressalva o uso, para classificadores de segurança, de conteúdo de parte dos clientes sem retenção modificada | registros de abuso até [30 dias](https://developers.openai.com/api/docs/guides/your-data) | sem região no Brasil | sob aprovação | o [adendo](https://cdn.openai.com/pdf/openai-data-processing-addendum.pdf) cita só as europeias |
| Google (API Gemini paga) | não usa para melhorar produtos ([termos](https://aistudio.google.com/docs/terms)) | [55 dias](https://aistudio.google.com/docs/usage-policies) para detectar abuso | qualquer país onde o Google tenha instalação | não vi | sim: o [adendo](https://business.safety.google/processorterms/) tem anexo da LGPD com cláusulas-padrão brasileiras, e a [API paga está na lista](https://business.safety.google/services/) |
| Maritaca | não, nunca, segundo a [página de tratamento](https://www.maritaca.ai/en/data-processing) | conteúdo até 30 dias; registros sem conteúdo, 18 meses | br-sp: inferência toda no Brasil; o padrão não diz onde processa | não vi | empresa brasileira, sujeita à LGPD ([privacidade](https://www.maritaca.ai/en/privacy)) |
| Mistral | sim, [salvo oposição](https://legal.mistral.ai/terms/privacy-policy/) | 30 dias, salvo retenção zero | de preferência na UE | [discricionária](https://help.mistral.ai/en/articles/347612), só em plano pago | cita o GDPR |
| AWS Bedrock, São Paulo | a AWS declara não repassar ao dono do modelo | [configurável](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html); no modo "none", sem armazenamento | na região, pelo endpoint com inferência local | o modo "none" | o adendo geral fala do GDPR; a [página da AWS](https://aws.amazon.com/compliance/brazil-data-privacy/) afirma que ele atende à LGPD |

No Bedrock, o Qwen3 235B roda em São Paulo pelo endpoint `bedrock-mantle`; não confirmei se o modo de retenção "none" vale nesse endpoint. O Claude Haiku 5.5 e o Sonnet 5.6 só aparecem em São Paulo com inferência global, ou seja, fora do país. Não confirmei Gemini 3 em região brasileira da nuvem do Google.

### Transferência internacional

A LGPD só permite transferir dado pessoal ao exterior nas hipóteses do art. 33: país adequado, garantias contratuais como as cláusulas-padrão, execução de política pública com publicidade (inciso VII), consentimento, entre outras. A Resolução CD/ANPD nº 19/2024 regulamenta os mecanismos e manda adotar as cláusulas-padrão sem alteração (li em parte, por extrato). A Resolução CD/ANPD nº 32/2026 reconhece a União Europeia como adequada; não achei decisão equivalente para os Estados Unidos.

Consequência [Inf.]: para os fornecedores dos EUA, a transferência de dado pessoal dependeria de cláusulas-padrão no contrato, que só o Google mostrou ter, ou do inciso VII, que é interpretação para a procuradoria do município, assim como a restrição do art. 26, § 1º, ao repasse de dados do poder público a particulares. **A saída mais segura é o prompt não levar dado pessoal nenhum.** O que sobrar e ainda identificar alguém continua sob a LGPD.

### Regra proposta para o sistema

1. O código monta o prompt a partir de uma **lista fechada de campos**. Não há anexar documento, nem colar processo.
2. **Manda** objeto, itens, quantidades, requisitos, justificativas conferidas e trechos de lei e de modelo sem nomes.
3. **Troca por marcador** nome de pessoa, órgão, secretaria e município, e o código repõe depois.
4. **Nunca manda** valor, cotação, memória de preço, dado sensível, CPF, documento inteiro.
5. Antes de enviar, o código barra padrão de CPF, e-mail e telefone e os nomes cadastrados, e registra o que foi enviado (RNF04).
6. Chave só de API paga. Retenção zero onde for possível.

## 7. Como escolher entre os candidatos

Protocolo pequeno, para fevereiro, com os limiares escritos antes de ver qualquer saída.

**Material.** Dois casos sintéticos, um pequeno (cerca de dez itens de expediente) e um grande (cerca de 150 itens, com decisão de parcelamento). Cada um tem uma ficha com todos os fatos verdadeiros, a lista fechada de dispositivos permitidos por seção e lacunas de propósito, como a memória de quantidade ausente (RF14). Nada vem de processo real.

**Geração.** O mesmo código e os mesmos prompts para todos, três repetições por modelo e caso, 30 gerações ao todo. O custo estimado vai de R$ 8 a R$ 100 [Conta], e exige conta paga em cinco fornecedores, o que é decisão do autor.

**Portão automático**, por código, em cada geração:

1. as quinze seções do ETP e os elementos do TR presentes, com o vínculo legal (a mesma checagem do R5);
2. toda citação legal dentro da lista da seção;
3. todo número, valor e data da prosa presente na ficha;
4. dado retirado aparece como lacuna marcada, e não preenchido;
5. marcadores íntegros e nenhum dado pessoal.

Elimina quem falhar no item 1 em qualquer geração, ou nos itens 2 ou 3 em mais de uma das seis.

**Julgamento às cegas.** A primeira geração de cada caso e modelo sobrevivente, com rótulos embaralhados e formatação igualada pelo código. O anotador marca cada afirmação sem base na ficha. Proposta: o autor anota tudo e a servidora anota uma amostra, para medir concordância. Quem anota é decisão do autor.

**Decisão.** Vence o menor número de afirmações sem base, somados os dois casos. Diferença menor que três é empate, desfeito primeiro pelos termos de dados (processamento no Brasil, depois em país adequado; sem treino; menor retenção) e só então pelo custo, porque a diferença anual de custo é pequena.

**Sem juiz automático.** Um modelo julgando sem referência humana concorda mal com o humano quando ele próprio não sabe a resposta, e tende a preferir a própria saída [8].

**Relação com R4 e R5.** O R5 é o item 1 do portão. O R4, a revisão em até duas horas, **não** entra na escolha: é cronometrado depois, só com o modelo escolhido e num caso diferente, para que a servidora não chegue ao cronômetro já conhecendo o texto. O tempo de anotação pode ser registrado como descrição.

## 8. Que forma de geração

**Recomendo seção a seção**, com o documento montado pelo sistema.

| Parte | Quem produz |
|---|---|
| Número, quantidade, valor, data, prazo, base legal (lista fechada por seção), identificador, tabela de itens | código |
| Estimativa de quantidades (RF34) e de valor | código, com a memória de cálculo; sem memória, a lacuna visível (RF14) |
| Contratações correlatas, a única seção quase idêntica entre processos (similaridade 0,97) | texto fixo com campos |
| Descrição da necessidade, requisitos, levantamento de mercado, descrição da solução, resultados pretendidos, providências prévias, impactos ambientais | modelo, só com os fatos informados |
| Justificativa de parcelamento e posicionamento conclusivo | o usuário decide; o modelo redige a decisão tomada |

Os motivos, em ordem: dá para conferir cada seção contra os dados que ela recebeu; dado que não pode sair nunca entra no prompt; a seção com problema se gera de novo sem refazer o resto; e a literatura, fraca e de outros domínios, aponta no mesmo sentido [5][7]. O custo é a coerência entre seções [5], que se compensa porque o ETP e o TR saem do mesmo conjunto de dados (RF05) e o código confere o que se repete (RF06, RF10). Todo trecho escrito pelo modelo sai destacado para conferência (RF09).

## 9. Alternativas

| Alternativa | Prós | Contras | Custo por ano, 200 processos |
|---|---|---|---|
| A. API brasileira com processamento no país (Maritaca br-sp) | sem transferência internacional na inferência; não treina; empresa brasileira, sob a LGPD | evidência de qualidade é da própria empresa; não vi retenção zero | R$ 10 a 3.412 |
| B. API estrangeira comercial (Anthropic, OpenAI, Google) | modelos líderes nas comparações anteriores; o Haiku e o Luna são os mais baratos | dado sai do país; adendo com cláusulas brasileiras só achei no Google | R$ 9 a 4.842 |
| C. Pesos abertos em nuvem na região do Brasil (Qwen3 no Bedrock) | processamento na região, retenção configurável, o mesmo modelo pode ser servido por outro | abaixo da maioria dos fechados nas comparações; exige conta e operação na AWS | R$ 22 a 785 |
| D. Modelo local no computador | nada sai da máquina | sem evidência em redação jurídica; exige máquina ligada | sem custo de API |

## 10. Recomendação e o que a faria mudar

**Recomendo a alternativa A, a confirmar pelo protocolo.** O custo continua pequeno para o município, há inferência no país sem treino e sem pedido de aprovação, e há evidência, ainda que interessada, de bom desempenho em lei brasileira. Em retenção, o modo "none" do Bedrock é melhor que os 30 dias da Maritaca. A geração seção a seção vale para qualquer das alternativas, e o código deve deixar o fornecedor trocável.

Mudaria a recomendação:

- o protocolo mostrar outro modelo com três ou mais afirmações sem base a menos;
- a procuradoria ou o encarregado de dados do município exigir condição que a Maritaca não atenda, ou dispensar o processamento no Brasil;
- os termos ou o preço da Maritaca mudarem antes da contratação;
- o modelo aberto na região do Brasil empatar em qualidade, porque aí a retenção "none" é melhor que 30 dias.

## 11. O que não achei

- Avaliação independente em português das versões atuais de qualquer candidato.
- Estudo que gere ETP ou TR e meça tempo ou erro.
- Comparação entre seção a seção e documento inteiro em documento jurídico.
- Decisão de adequação da ANPD para os Estados Unidos.
- Onde a Maritaca processa quando não se escolhe br-sp, e se oferece retenção zero.
- O nome de três das quinze seções: os requisitos citam doze.

## 12. Fontes e quanto foi lido

Consensus usado na conta paga para a busca de literatura. PDFs em `TCC/papers/`, não versionados.

1. Magesh, Surani, Dahl, Suzgun, Manning e Ho. *Hallucination-Free? Assessing the Reliability of Leading AI Legal Research Tools*. Journal of Empirical Legal Studies, 2025. <https://doi.org/10.1111/jels.12413>. Lida inteira a versão de 2024 do arXiv (2405.20362v1). `magesh-2025-alucinacao-rag-juridico.pdf`
2. Beck, Eckman, Kern e Kreuter. *Bias in the Loop: How Humans Evaluate AI-Generated Suggestions*. Harvard Data Science Review, 2026. <https://doi.org/10.1162/99608f92.0e98898d>. Lida inteira a versão publicada, pelo Consensus; o PDF guardado é o preprint (arXiv 2509.08514). `beck-2025-vies-revisao-sugestoes-ia-preprint.pdf`
3. Fitzpatrick, Kelly, Carey, Walsh e Nugent. *Assessing Generative AI value in a public sector context*. arXiv 2502.09479, 2025 (preprint). Lido inteiro. `fitzpatrick-2025-ia-generativa-setor-publico.pdf`
4. van der Meer e Rossi. *LegalCheck*. ICAIL 2026, arXiv 2605.12012v2. Lido inteiro. `vandermeer-2026-legalcheck.pdf`
5. Musumeci, Brienza, Suriani, Nardi e Bloisi. *LLM Based Multi-Agent Generation of Semi-structured Documents*. arXiv 2402.14871v1, 2024 (preprint). Lido inteiro. `musumeci-2024-geracao-documentos-semiestruturados.pdf`
6. Zhao e Li. *A LLM-based Framework for Semi-Structured Tender Document Retrieval-Augmented Generation*. arXiv 2410.09077v1, 2024. Lido inteiro. `zhao-2024-geracao-documento-licitacao.pdf`
7. Wan et al. *A Cognitive Writing Perspective for Constrained Long-Form Text Generation*. Findings of ACL, 2025. <https://doi.org/10.18653/v1/2025.findings-acl.511>. Lido inteiro. `wan-2025-cogwriter-texto-longo.pdf`
8. Krumdick, Lovering, Reddy, Ebner e Tanner. *No Free Labels: Limitations of LLM-as-a-Judge Without Human Grounding*. COLM 2026, arXiv 2503.05061v4. Lido, com apêndices. `krumdick-2026-juiz-llm-sem-referencia.pdf`
9. Pires, Malaquias Junior e Nogueira. *Automatic Legal Writing Evaluation of LLMs*. ICAIL 2025. <https://doi.org/10.1145/3769126.3769227>. Lido inteiro o preprint. **Autores da Maritaca.** `pires-2025-oab-bench.pdf`
10. Bonás et al. *CAPITU*. arXiv 2603.22576v1, 2026. Lido inteiro. **Maritaca e Jusbrasil.** `bonas-2026-capitu.pdf`
11. Laitz et al. *Sabiá-4 Technical Report*. arXiv 2603.10213v1, 2026. Lido inteiro. **Maritaca e Jusbrasil.** `laitz-2026-sabia-4-relatorio-tecnico.pdf`
12. Vieira, Ribeiro e Silva. *Contratações públicas e inteligência artificial*. Lumen et Virtus, v. 17, n. 67, 2026. <https://doi.org/10.56238/levv17n67-002>. Lido inteiro; revisão narrativa. `vieira-2026-ia-fase-preparatoria.pdf`

Norma: Lei nº 14.133/2021, arts. 6º, 18 e 24 lidos (`brasil-2021-lei-14133.pdf`). LGPD, Lei nº 13.709/2018, arts. 5º, 6º, 7º, 11, 23, 26, 27, 33 e 39 lidos na página do Planalto. Resolução CD/ANPD nº 19/2024, lida em parte. Resolução CD/ANPD nº 32/2026, lida inteira (`anpd-2026-resolucao-32-adequacao-ue.pdf`). Páginas de preço e de termos: os trechos sobre preço, treino, retenção e local, em 23/12/2026.

## 13. Pendências

- **Textos não obtidos ou não usados:** Karp et al. 2026, sobre licitação na Polônia (<https://doi.org/10.1007/s10506-026-09505-w>), sem texto completo disponível. Souza 2025 (UFRPE) e Bezerra et al. 2025 (GeSec), só o resumo. Goulas et al. 2026 (PNAS Nexus, <https://doi.org/10.1093/pnasnexus/pgag146>), lido pelo Consensus mas sem PDF, por bloqueio do site, e por isso não citado.
- **Antes de qualquer destas fontes ir para o texto do TCC:** salvar em PDF as páginas oficiais, a LGPD e a Resolução 19, e conferir os metadados na editora.
- **Antes da escolha:** refazer preços, termos e câmbio. Modelos, preços e termos mudam depressa.
