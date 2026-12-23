---
tipo: pesquisa
titulo: "Geração do ETP e do TR: modelo, custo e política de dados (A4)"
data: 2026-12-23
status: parcial. Não achei avaliação independente em português das versões atuais dos modelos, e nenhum foi executado. Falta o protocolo da seção 7.
---

# Geração do ETP e do TR: modelo, custo e política de dados

## 1. Contexto e perguntas

O sistema vai gerar a minuta do Estudo Técnico Preliminar (ETP), com as quinze seções na ordem do município (RF04), e a do Termo de Referência (TR) a partir dos mesmos dados (RF05), para a servidora revisar e editar antes de exportar (RF33). A direção de 01/12 é usar modelo de linguagem por API externa, barato para um órgão pequeno, e o autor escolhe o modelo em janeiro ou fevereiro. Colchete numerado ou link marca fonte; **[Conta]**, aritmética minha; **[Inf.]**, inferência minha.

**Conflito de interesse:** a pesquisa foi feita com um assistente de IA da Anthropic, uma das fornecedoras comparadas.

## 2. Veredito

- Gerar seção a seção, com o código montando o documento e inserindo número, valor, data e base legal.
- Nenhum valor de orçamento vai ao modelo, sigiloso ou não, e nenhum dado pessoal.
- O custo não decide: nos três candidatos mais baratos um processo fica abaixo de R$ 3 em todos os cenários da tabela [Conta].
- **Não recomendo fornecedor antes do protocolo.** O motivo está na seção 10.

## 3. O que a literatura diz

**Tempo.** Em cartas de resposta a impugnação de multa, em Amsterdam, um sistema com recuperação de pareceres teve 81% do texto mantido pelo jurista e economia de 50% a 70% nos casos simples, contra estimativa histórica e sem grupo de controle [4]. Num ensaio randomizado pré-publicado, do Banco Central da Irlanda, responder perguntas sobre um documento longo levou 33 minutos contra 50, com tempo declarado pelos participantes, e a nota subiu 17%; em análise de dados a nota caiu 12% [3]. Uma revisão brasileira relata, de segunda mão, 40% menos tempo na redação de TR no IFSC [12]. Não achei medida para o ETP sob a Lei 14.133.

**Erro e recuperação.** Ferramentas comerciais de pesquisa jurídica com recuperação erraram, ou citaram fonte que não sustenta a frase, em 17% a 33% das consultas nos Estados Unidos, e os autores não aceitam que a própria ferramenta se confira [1]. Recuperar lei e modelos reduz o erro sem eliminá-lo [1]. Num trabalho curto sobre editais, sem teste estatístico, a similaridade com o documento real foi de 12,55 (modelo sozinho) a 77,74 com documento parecido, modelo de Word e preenchimento [6].

**Seção a seção.** Em textos longos fora do direito, gerar por partes e revisar superou a geração de uma vez, com cerca de 2,8 vezes os tokens de saída [7]. Um sistema italiano de documentos administrativos gera seção a seção, pergunta o dado que falta e avisa que a dependência entre seções pode se perder, sem avaliação quantitativa [5].

**Confiança do revisor.** Num experimento com 2.784 pessoas que conferiam dados extraídos de tabelas, exigir a correção, em vez de só a marcação, deixou mais erros aceitos e menos correções indevidas; o acerto total foi um pouco maior com a exigência (68% contra 66%), diferença que some na regressão. Atitude favorável à IA veio com mais sugestão errada aceita, e erro de interpretação de regra foi pego em 31% das vezes, contra 82% do de digitação. O tempo gasto não se correlacionou com o acerto no conjunto; na regressão, mais tempo veio com mais acerto e com mais correções indevidas [2].

**Compras públicas no Brasil.** A revisão [12], com 40 estudos, 28 lidos em texto completo, conclui que o apoio de IA foi medido na pesquisa de preços e é quase só proposta no ETP. Alerta que a minuta pode herdar cláusula restritiva do modelo que a alimenta e recomenda registrar o uso de IA e a revisão.

Para o projeto [Inf.]: lista de dispositivos permitidos por seção, trecho a conferir marcado (RF09) e lacuna visível (RF14). Exigir mais que um clique para aprovar é escolha do projeto; [2] não a sustenta nem a derruba.

## 4. Candidatos e evidência

### O que há de comparação em redação jurídica

| Fonte | Modelo | Redação, OAB | Redação, Magis | Conhecimento de lei |
|---|---|---|---|---|
| [Página do S5](https://docs.maritaca.ai/benchmarks/s5/results.json), Maritaca, 01/12/2026, escala de 0 a 100, esforço mais alto de cada um [13] | S5 (xhigh) | 87,4 | 58,0 | não medido |
| | GPT-6 Luna (max) | 95,0 | 71,2 | não medido |
| | Claude Haiku 5.5 (max) | 92,1 | 67,5 | não medido |
| Relatório do Sabiá-4, Maritaca e Jusbrasil, fevereiro de 2026 [11], redação de 0 a 10, lei em % | Gemini 3 Pro (low; high) | 9,05; 8,90 | 7,79; 7,48 | 74,9; 88,6 |
| | GPT-5.2 (instant; high) | 8,07; 8,73 | 6,66; 6,99 | 84,0; 86,3 |
| | Sabiá-4 | 7,49 | 5,08 | 97,4 |
| | Sabiazinho-4 | 7,02 | 4,50 | 85,0 |
| | Qwen3 235B | 6,33 | 4,52 | 65,9 |
| | Gemini 2.5 Flash-Lite | 6,25 | 4,25 | 72,1 |
| | gpt-oss-120b | 6,01 | 3,62 | 52,3 |

**No que a própria Maritaca publica, o S5 fica atrás do GPT-6 Luna e do Claude Haiku 5.5 nas duas provas de redação jurídica.** Ele vence os dois em duas provas de pesquisa julgadas por ele mesmo, em prosa em português (84,4, contra 84,0 do Haiku e 78,2 do Luna) e, por margem mínima, no ENEM. Os juízes das provas de redação são modelos (GPT-5.2 na OAB, Claude Opus 4.6 na Magis). Em [8], juízes tendem a favorecer as próprias respostas; que o favor alcance outros modelos da mesma empresa é suposição minha [Inf.]. O método da OAB está em [9].

Tudo é de fornecedora interessada, o conjunto de leis de [11] não é público e não achei avaliação independente em português das versões atuais.

### Candidatos para o protocolo

| Candidato | Por que entra | Ressalva |
|---|---|---|
| S5 br-sp (Maritaca) | modelo atual da empresa, com inferência no Brasil | atrás nas provas de redação da tabela |
| Claude Haiku 5.5 (Anthropic) | barato, à frente do S5 nessas provas | processa fora do país |
| GPT-6 Luna (OpenAI) | barato, a melhor nota nas duas | processa fora do país; ressalva de treino na seção 6 |
| Gemini Helium (Google) | o rápido da família Gemini 4, lançado em 18/12; o Google é o único estrangeiro comparado cujo adendo anexa as cláusulas brasileiras | sem nota em português que eu tenha achado; o mais caro dos cinco |
| Qwen3 235B, pesos abertos (Apache 2.0), no AWS Bedrock de São Paulo | processamento na região; o modelo existe em outros serviços | atrás da maioria em [11] |

Ficam fora o Sabiá-4 e o Sabiazinho-4, já listados como [geração anterior](https://docs.maritaca.ai/pt/modelos); o Gemini 3.8 Flash, também anterior; os Gemini 3.5 e 3.1 Flash-Lite, mais baratos que o Helium, mas voltados a tarefa simples; e o Mistral Large 4, que [treina salvo oposição](https://legal.mistral.ai/terms/privacy-policy/).

### Modelo local

A direção de 01/12 descarta o modelo local, e eu não medi nenhum. O descarte ficou mais fraco. Em instruções verificáveis, um aberto pequeno com raciocínio (Qwen3-8B) ficou em 81,5%, acima do Claude Haiku 4.5 [10]. E o [S5 Nano](https://huggingface.co/maritaca-ai/S5-nano), da Maritaca, de pesos abertos e cerca de 4 bilhões de parâmetros, tem nota de redação jurídica no próprio cartão: de 0 a 100, 82,0 na OAB e 50,4 na Magis com raciocínio (73,9 e 41,1 sem), contra 53,2 e 23,4 do Gemma 4 E4B e 45,9 e 14,0 do Qwen3.5-4B na mesma tabela [14]. É dado da fornecedora, e o cartão não diz qual foi o juiz; por isso essas notas não entram ao lado das da tabela acima. Elas foram medidas em BF16 (8,7 GB em GGUF); as versões de 4,6 e 2,8 GB, que folgam mais num computador de 16 GiB [Inf.], não têm nota no cartão.

**Recomendo que ele entre no protocolo como sexto candidato, sujeito ao mesmo portão.** É a única opção em que nada sai da máquina, rodar não custa API, o portão é automático e a anotação só cresce se ele passar. Pesa contra: não achei avaliação independente, nota de prova não mede fidelidade aos fatos informados, e na Magis ele fez só metade dos pontos. A inclusão é decisão do autor, e o protocolo abaixo está escrito com os cinco.

## 5. Quanto custa um processo

As premissas são minhas, porque não rodei tokenizador nem modelo. O número de chamadas vem das partes que o modelo escreve (seção 8).

| [Conta] | Baixo | Alto | Raciocínio pesado |
|---|---|---|---|
| Chamadas por processo: ETP + TR | 9 + 6 | 11 + 8 | 11 + 8 |
| Gerações por chamada | 1 | 3 | 3 |
| Entrada por chamada | 3.000 | 23.000 | 23.000 |
| Saída por chamada | 375, sem raciocínio | 3.000, com raciocínio médio | 9.000 |
| Entrada total | 45.000 | 1.311.000 | 1.311.000 |
| Saída total | 5.625 | 171.000 | 513.000 |

A entrada de 3.000 tokens soma instruções, lei, modelo aprovado e dados; a de 23.000 inclui 150 itens. A saída de 3.000 são 600 palavras mais cerca de 1.700 tokens de raciocínio, cobrado como saída. Os 9.000 ficam perto do que o S5 (8.800) e o Luna (7.400) gastaram por chamada na OAB no esforço mais alto; o Haiku chegou a 72.000, o que levaria o processo dele a R$ 12,36 [13]. Com os 1.500 itens do RNF06, cada chamada teria perto de 150 mil tokens: mandar resumo por grupo, até porque o Haiku 5.5 cobra cinco vezes mais acima de 100 mil.

Preços de 23/12/2026, em página oficial, sem desconto, com a PTAX de venda de 22/12, R$ 5,6635 ([BCB](https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/aplicacao)); a de 23/12 não tinha saído.

| Modelo | Por milhão: entrada; saída | Por processo: baixo / alto / pesado | 50 por ano | 200 por ano |
|---|---|---|---|---|
| [S5 br-sp](https://docs.maritaca.ai/pt/precos) | R$ 0,65; 3,25 | R$ 0,05 / 1,41 / 2,52 | R$ 2 / 70 / 126 | R$ 10 / 282 / 504 |
| [Claude Haiku 5.5](https://platform.claude.com/docs/en/about-claude/pricing) | US$ 0,10; 0,50 | R$ 0,04 / 1,23 / 2,20 | R$ 2 / 61 / 110 | R$ 8 / 245 / 439 |
| [GPT-6 Luna](https://developers.openai.com/api/docs/pricing) | US$ 0,10; 0,50 | R$ 0,04 / 1,23 / 2,20 | R$ 2 / 61 / 110 | R$ 8 / 245 / 439 |
| [Gemini Helium](https://aistudio.google.com/docs/pricing) | US$ 1,50; 7,50 | R$ 0,62 / 18,40 / 32,93 | R$ 31 / 920 / 1.646 | R$ 124 / 3.680 / 6.586 |
| [Qwen3 235B, São Paulo](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/current/sa-east-1/index.json) | US$ 0,264; 1,056 | R$ 0,10 / 2,98 / 5,03 | R$ 5 / 149 / 251 | R$ 20 / 597 / 1.006 |
| Claude Sonnet 5.6, como referência de teto | US$ 2,00; 10,00 | R$ 0,83 / 24,53 / 43,90 | R$ 41 / 1.227 / 2.195 | R$ 166 / 4.907 / 8.781 |

O setor declarou cerca de dez contratações por semana somando todas as modalidades. Passaria de 200 por ano se todas gerassem as duas peças, mas essa fatia não foi medida [Inf.].

**Descontos e camada gratuita.** Lote custa metade na Anthropic, OpenAI, Google, AWS e Maritaca (que ainda dá 30% no horário noturno), mas não serve à edição interativa. O cache do prefixo repetido reduziria o cenário alto e não foi descontado. O br-sp já inclui os 30% a mais. **Camada gratuita não serve:** no Gemini e na Mistral o conteúdo pode treinar, na OpenAI os tokens gratuitos exigem compartilhar dados, e a Anthropic e a Maritaca não anunciam uma para a API.

## 6. O que pode sair da máquina

### Classes dos campos

| Campo | Classe | Regra proposta |
|---|---|---|
| Objeto, itens, unidades, quantidades | destinado à publicação; o art. 24 mantém os quantitativos divulgados mesmo com orçamento sigiloso | manda |
| Justificativas e requisitos escritos pela servidora | destinado à publicação; pode trazer dado pessoal digitado | manda depois de verificado |
| Trechos de lei e de modelos aprovados, sem nomes | público ou interno sem dado pessoal | manda |
| Nome do município, do órgão e da secretaria | público; não é dado pessoal | marcador, por precaução, já que não acrescenta à redação |
| Nome, cargo, matrícula, CPF, e-mail, telefone, assinatura | dado pessoal (Lei Geral de Proteção de Dados Pessoais, LGPD, art. 5º, I) | marcador, ou nem entra |
| Número do processo, dotação | identificador desnecessário à redação | o código insere |
| Cotação, nome e contato de fornecedor pessoa física ou MEI | dado pessoal | nunca |
| Saúde, deficiência ou outra informação sensível de pessoa identificável | dado pessoal sensível (art. 5º, II) | nunca |
| Valor estimado, preço unitário, memória de preço, mapa de cotação | orçamento; sigiloso quando assim declarado (Lei 14.133, art. 24) | nunca, sigiloso ou não |

A LGPD manda usar o mínimo de dado pessoal necessário (art. 6º, III).

### O que cada fornecedor faz com o que recebe

API paga, páginas consultadas em 23/12/2026.

| Fornecedor | Treina com o dado? | Retenção | Onde processa | Como reduzir | Cláusulas de transferência no contrato |
|---|---|---|---|---|---|
| Maritaca | [nunca](https://www.maritaca.ai/en/dpa) | conteúdo até 30 dias; registros sem conteúdo, 18 meses | br-sp: inferência e registros no Brasil; padrão: Google Cloud no Brasil, nos EUA e na UE | não há: a opção foi retirada em 08/12 | cláusulas-padrão ou mecanismo equivalente, sem anexar o texto |
| Anthropic | não, salvo adesão ou envio de retorno | [30 dias](https://privacy.claude.com/en/articles/7996866); conteúdo sinalizado, até 2 anos | [só "global" ou EUA](https://platform.claude.com/docs/en/manage-claude/data-residency) | retenção zero sob aprovação | o [adendo](https://www.anthropic.com/legal/data-processing-addendum) cita só as europeias |
| OpenAI | o modelo de base, não, salvo adesão; classificadores de segurança podem usar conteúdo de [um subconjunto de clientes](https://help.openai.com/en/articles/10306912-sharing-feedback-evaluation-and-fine-tuning-data-and-api-inputs-and-outputs-with-openai) sem retenção modificada e sem gerente comercial | [abuso até 30 dias; a API Responses guarda o estado por 30](https://developers.openai.com/api/docs/guides/your-data) | sem região no Brasil | `store=false`; retenção zero sob aprovação | o [adendo](https://cdn.openai.com/pdf/openai-data-processing-addendum.pdf) cita só as europeias |
| Google (API Gemini paga) | [não usa para melhorar produtos](https://aistudio.google.com/docs/terms) | [55 dias para abuso](https://aistudio.google.com/docs/usage-policies); a Interactions API guarda estado por padrão, e o cache dos Gemini 4 pode gravar o prefixo por até 12 h | qualquer país onde o Google tenha instalação | `store=false`; a [página de retenção zero](https://aistudio.google.com/docs/zdr) só cita a exceção aprovada no trecho sobre cache e manda usar a Vertex AI quem precisar de garantia | o [adendo](https://business.safety.google/processorterms/) anexa as cláusulas brasileiras, e a [API paga está na lista](https://business.safety.google/services/) |
| AWS Bedrock, São Paulo | não repassa ao dono do modelo | [configurável](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html) | na região, no endpoint com inferência local | modo "none", se o modelo aceitar | o adendo cita o GDPR; a [página da AWS](https://aws.amazon.com/compliance/brazil-data-privacy/) afirma que ele atende à LGPD |

No Bedrock, o Qwen3 235B roda em São Paulo pelo `bedrock-mantle`, que tem configuração de retenção; falta saber se o Qwen3 aceita "none". Haiku 5.5 e Sonnet 5.6 só aparecem ali com inferência global. O Google manda usar a Vertex AI quem precisar de contrato empresarial. Na Maritaca, dados de conta e cobrança vão a empresas nos EUA, que não recebem o conteúdo das chamadas.

### O que a LGPD exige

A transferência de dado pessoal ao exterior só cabe nas hipóteses do art. 33, como país adequado, cláusulas-padrão, política pública com publicidade ou consentimento. A Resolução CD/ANPD nº 19/2024, da Autoridade Nacional de Proteção de Dados (ANPD), exige hipótese legal e um mecanismo de transferência (art. 9º). Se o mecanismo forem as cláusulas-padrão, o texto aprovado vai inteiro e sem alteração (art. 16), anexado quando o contrato é mais amplo (§ 3º). A nº 32/2026 reconhece a União Europeia como adequada; não achei equivalente para os Estados Unidos.

Já o art. 26, § 1º, veda ao poder público transferir dado pessoal de suas bases a qualquer entidade privada, inclusive Maritaca e AWS, salvo exceções como contrato ou convênio comunicado à ANPD (§ 2º). Se os termos de um fornecedor bastam é pergunta para a procuradoria. **Sem dado pessoal no prompt, nenhuma das duas restrições alcança o que é enviado** [Inf.].

### Regra proposta para o sistema

1. O código monta o prompt com uma **lista fechada de campos**, sem anexo nem processo colado.
2. **Manda** objeto, itens, quantidades, requisitos, justificativas conferidas e trechos de lei e de modelo sem nomes.
3. **Troca por marcador** nome de pessoa, órgão, secretaria e município, e o código repõe depois.
4. **Nunca manda** valor, cotação, memória de preço, dado sensível, CPF nem documento inteiro.
5. Antes de enviar, barra padrão de CPF, e-mail, telefone e os nomes cadastrados, e registra o que saiu (RNF04).
6. Usa só API paga, com armazenamento de estado desligado e retenção zero onde for concedida.

## 7. Como escolher entre os candidatos

Protocolo para fevereiro, com as regras escritas antes de ver saída.

**Material.** Dois casos sintéticos, um de cerca de dez itens e outro de cerca de 150, com decisões de parcelamento e das alíneas *e* a *h* do TR, cada um com a ficha dos fatos verdadeiros, os dispositivos permitidos por seção e lacunas de propósito.

**Geração.** Os cinco candidatos, com o mesmo código e os mesmos prompts, três repetições por modelo e caso: 30 gerações. O raciocínio fica em nível médio declarado, porque o S5 vem em `xhigh` e o Helium em `high`; no Qwen3 registra-se o que o endpoint usar. Com 3.000 tokens de entrada no caso pequeno, 23.000 no grande, 3.000 de saída por chamada e 15 a 19 chamadas por caso, as 30 gerações custam de R$ 29 a R$ 37; a 9.000 de saída, até R$ 76 [Conta]. Exige conta paga nos cinco, o que é decisão do autor. Com o S5 Nano seriam 36 gerações, sem custo de API a mais.

**Portão automático**, em cada geração: citação legal dentro da lista da seção; todo número, valor e data presente na ficha; dado retirado marcado como lacuna; marcadores íntegros e nenhum dado pessoal. Cai o modelo que falhar num mesmo item em mais de uma das seis. Se todos caírem, corrigem-se prompts e código e roda-se mais uma vez; persistindo, o autor reabre a forma de geração ou a lista. Seções e vínculo legal são montados pelo código e não separam modelos: ficam como teste do sistema, que é o que o R5 (seções obrigatórias com vínculo legal) mede.

**Julgamento às cegas.** O anotador lê as três gerações de cada caso e modelo aprovado, com rótulos embaralhados e formatação igualada, e marca as afirmações sem base na ficha. São até 30 pares de ETP e TR, cinco modelos vezes dois casos vezes três repetições (36 com o S5 Nano). Proposta: o autor anota tudo e a servidora, uma amostra. Quem anota é decisão do autor.

**Decisão.** Em cada repetição somam-se as afirmações sem base dos dois casos, o que dá três totais por modelo. O líder é o de menor média. Empata com ele o modelo cuja média não passa do maior total do líder, e o desempate acontece só entre o líder e os empatados. Se dois tiverem a mesma menor média, vale o menor dos seus maiores totais. É uma regra grosseira, preferida a um número sem base. Desempatam primeiro os termos de dados (processamento no Brasil ou em país adequado, cláusulas no contrato, sem treino, menor retenção) e depois o custo.

Não há juiz automático, porque um modelo julgando sem referência humana concorda mal com o humano quando não sabe a resposta [8]. O R4, revisão em até duas horas, é cronometrado depois, só com o escolhido e em caso diferente, para a servidora não conhecer o texto de antemão.

## 8. Que forma de geração

**Recomendo seção a seção**, com o documento montado pelo sistema.

| Parte | Quem produz |
|---|---|
| Número, quantidade, valor, data, prazo, base legal (lista fechada por seção), identificador, tabela de itens | código |
| Estimativa de quantidades (RF34) e de valor | código, com a memória de cálculo; sem memória, lacuna visível (RF14) |
| Previsão no plano de contratações anual (art. 18, § 1º, II) e contratações correlatas | campo obrigatório preenchido pela usuária; vazio, lacuna visível |
| Descrição da necessidade, requisitos, levantamento de mercado, descrição da solução, resultados pretendidos, providências prévias, impactos ambientais | modelo, só com os fatos informados |
| Justificativa de parcelamento e posicionamento conclusivo | a usuária decide; o modelo redige a decisão |
| TR, alíneas *a* a *d* do art. 6º, XXIII: objeto, fundamentação, solução e requisitos | vêm do ETP e dos dados: o código copia ou o modelo redige; prazo e prorrogação são campo da usuária |
| TR, alíneas *e* a *h*: execução, gestão, medição e pagamento, forma e critério de seleção | a usuária decide, ou há texto aprovado; o modelo só redige; sem o dado, lacuna visível |
| TR, alíneas *i* e *j* (valor e adequação orçamentária) | código |

São 9 a 11 chamadas no ETP, conforme as duas seções que os requisitos não nomeiam peçam prosa, e 6 a 8 no TR, conforme o código copie do ETP a fundamentação e a solução.

Contratações correlatas se repete entre processos (similaridade 0,97), mas um texto fixo poderia afirmar que não há quando há. Gerar por seção permite conferir cada uma contra os dados que recebeu, deixar fora do prompt o que não pode sair e refazer só a que falhou; a literatura, fraca e de outros domínios, aponta no mesmo sentido [5][7]. O risco é a incoerência entre seções, que o sistema trata com um só conjunto de dados para ETP e TR (RF05) e conferindo o que se repete (RF06, RF10). O trecho escrito pelo modelo sai destacado (RF09).

## 9. Alternativas

O custo de cada uma está na seção 5.

| Alternativa | Prós | Contras |
|---|---|---|
| A. API brasileira no país (S5 br-sp) | inferência e registros no Brasil; não treina | atrás nas provas de redação que a empresa publica; sem redução de retenção |
| B. API estrangeira (Anthropic, OpenAI, Google) | notas mais altas nas comparações lidas; retenção zero possível sob aprovação | processa fora do país; só o Google anexa as cláusulas brasileiras; ressalva de treino na OpenAI |
| C. Pesos abertos no Bedrock de São Paulo | processamento na região e, se o modelo aceitar, nada gravado | atrás da maioria em [11]; exige conta e operação na AWS |
| D. Modelo local | nada sai da máquina; sem custo de API | nota jurídica só da fornecedora, sem juiz declarado; tempo por seção não medido; exige máquina ligada |

## 10. Recomendação e o que a faria mudar

**Recomendo não escolher fornecedor agora, levar os cinco ao protocolo, com o S5 Nano como sexto se o autor aceitar, e deixar o fornecedor trocável no código.** A comparação em redação jurídica que achei entre candidatos de API é da própria Maritaca e põe o S5 atrás dos dois concorrentes baratos [13]. A favor dele está o processamento no Brasil, que protege pouco um prompt sem dado pessoal [Inf.] e não basta para escolher sem medir.

Se a procuradoria ou o encarregado de dados exigir processamento no Brasil, a disputa fica entre o S5 br-sp, o Qwen3 no Bedrock e, se entrar, o S5 Nano local. Se algum dado pessoal tiver de ir no prompt, só servem processamento no país ou contrato que cubra a transferência, com o art. 26 resolvido antes. Avaliação independente em português, se surgir, entra ao lado do protocolo.

## 11. O que não achei

Avaliação independente em português das versões atuais; nota de redação jurídica do Gemini Helium; o juiz das notas do S5 Nano; estudo que gere ETP ou TR e meça tempo ou erro; comparação entre seção a seção e documento inteiro em texto jurídico; decisão de adequação da ANPD para os Estados Unidos; se o Qwen3 aceita retenção "none"; e o nome de duas das quinze seções do ETP, já que os requisitos citam doze e o art. 18, § 1º, II, acrescenta a previsão no plano anual.

## 12. Fontes e quanto foi lido

Literatura buscada no Consensus, na conta paga. PDFs em `TCC/papers/`, não versionados.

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
13. Maritaca AI. Notas, custos e protocolos do S5, atualizados em 01/12/2026, no endereço da tabela da seção 4. Lido inteiro. **Fornecedora.**
14. Maritaca AI. Cartão do modelo S5-nano, no Hugging Face (<https://huggingface.co/maritaca-ai/S5-nano>), consultado em 23/12/2026. Lido inteiro. **Fornecedora.**

Normas: Lei nº 14.133/2021, arts. 6º, 18 e 24 (`brasil-2021-lei-14133.pdf`). Lei nº 13.709/2018 (LGPD), arts. 5º, 6º, 7º, 11, 23, 26, 27, 33 e 39, na página do Planalto. Resolução CD/ANPD nº 19/2024, inteira, com os anexos, na página da ANPD. Resolução CD/ANPD nº 32/2026, inteira (`anpd-2026-resolucao-32-adequacao-ue.pdf`). Páginas de fornecedores em 23/12/2026: lidos inteiros o adendo de dados da Maritaca e a página de retenção zero do Google; das demais, os trechos sobre preço, treino, retenção e local.

## 13. Pendências

- **Textos não obtidos ou não usados:** Karp et al. 2026, sobre licitação na Polônia (<https://doi.org/10.1007/s10506-026-09505-w>), sem texto completo. Souza 2025 (UFRPE) e Bezerra et al. 2025 (GeSec), só o resumo. Goulas et al. 2026 (<https://doi.org/10.1093/pnasnexus/pgag146>), lido pelo Consensus, com o PDF bloqueado, e por isso não citado.
- **Antes de ir para o texto do TCC:** salvar em PDF as páginas oficiais, o arquivo de notas do S5, o cartão do S5 Nano, a LGPD e a Resolução 19, e conferir os metadados na editora.
- **Antes da escolha:** refazer preços, termos, câmbio e a lista de modelos, que mudam depressa.
