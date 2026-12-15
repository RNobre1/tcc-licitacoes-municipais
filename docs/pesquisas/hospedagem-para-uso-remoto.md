---
tipo: pesquisa
titulo: "Hospedagem para uso remoto: onde o sistema roda para a servidora usá-lo pelo navegador (A8)"
status: proposta; a decisão é do autor, pela ferramenta de perguntas; depende da A7 (forma compacta do índice)
criado: 2026-12-14
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - docs/pesquisas/protocolo-do-teste-de-tempo.md
  - TCC/decisões/2026-12-08-protocolo-do-teste-de-tempo.md
tags: [pesquisa, arquitetura, hospedagem, qdrant, custo, lgpd, a8]
---

# Hospedagem para uso remoto

> **Como ler.** \[n] é o que a fonte diz; \[Inf.] é inferência ou conta minha. As contas de tamanho são aritmética minha sobre as fórmulas do Qdrant e estão abertas na seção 3.2. Os preços foram **consultados em 14/12/2026**, nas páginas oficiais, e mudam. Esta nota pesquisa e recomenda; não decide, não contrata nada e não mede.

## 1. Contexto

A servidora usa o sistema do computador dela, só pelo navegador, a partir do início de janeiro, no teste de campo alternado por processo. O sistema é Django com HTMX, PostgreSQL e Qdrant. O índice nacional tem cerca de 15 milhões de pontos de 768 dimensões; em FP32, só os vetores somam cerca de 46 GB. O instrumento de medição (local, FP32 exato, reprodutível) fica separado do serviço em uso (hospedado, índice compacto).

## 2. Pergunta

Que hospedagem, com que forma do índice, atende o uso remoto pelo menor custo? Onde se faz a carga inicial e a atualização diária? O que a política de dados (orçamento estimado sigiloso, dados de login) exige?

## 3. O que as fontes dizem

### 3.1 Qdrant

- \[1] **Fórmulas de capacidade.** Vetores densos: `pontos × dimensões × bytes por dimensão` (4 em FP32, 1 em uint8). Grafo HNSW: `pontos × m × 2 × 4 bytes × 1,2`, com `m = 16` por padrão. Rastreador de identificadores: `pontos × 52 bytes`. Carga útil (*payload*): `pontos × tamanho médio × 1,5` em disco. Recomenda cerca de 20% de folga em RAM e em disco. O fator 1,5 **não** se aplica aos vetores densos \[1].
- \[2] **Quantização escalar (int8)**: reduz a memória dos vetores por um fator de 4, e o erro introduzido é, segundo a página, "geralmente menor que 1%". **Quantização binária:** fator de 32, mas "só é eficiente para vetores de alta dimensão"; em outra passagem, a compressão de um bit teve "perda significativa de dados e queda de precisão para vetores com menos de mil dimensões". Os exemplos de recall da página são de 1.536 dimensões ou mais; **nenhum é de 768** \[2]. Recomenda a quantização binária com reavaliação (*rescore*) ligada, e sugere sobreamostragem (*oversampling*) 3 como ponto de partida \[2]. Reavaliar lê os vetores originais, o que custa leitura de disco quando eles ficam em disco \[2].
- \[3] **Originais em disco, quantizados em RAM.** Os níveis de memória são `cached`, `pinned` e `cold` (mapeado em disco, carregado sob demanda). O exemplo da página de otimização usa `memory: cold` para os originais e quantização `pinned`, mas é um exemplo com outro método (TurboQuant); a página adverte que ele "pode reduzir o recall". Recomenda discos SSD locais com pelo menos 50 mil IOPS para vetores em disco. "Se você guardar metade dos vetores em RAM, a latência de busca aproximadamente dobra" \[3].
- \[4] **Snapshots.** Criar: `POST /collections/{nome}/snapshots`. Restaurar por URL, por arquivo, ou por **envio** (`.../snapshots/upload?priority=snapshot`). A restauração exige no destino **o dobro do espaço em disco** do snapshot. Um snapshot só restaura em cluster da mesma versão menor ou da seguinte. No Qdrant Cloud, restaurar por URL não é suportado; vale arquivo ou envio. Para mover entre instâncias de nuvem, a página aponta uma ferramenta de migração \[4].
- \[5] **Preço do Qdrant Cloud.** A camada gratuita é de 0,5 vCPU, 1 GB de RAM e 4 GB de disco; é suspensa após uma semana sem uso e apagada três semanas depois do aviso. Os clusters pagos têm cobrança por uso (CPU, memória e disco), por hora. **A página oficial não traz preço por tamanho**; aponta uma calculadora (https://cloud.qdrant.io/calculator), que **não abri**. O plano híbrido e o privado são "fale com a equipe" \[5].

### 3.2 Tamanho do índice \[Inf., com as fórmulas de \[1]]

15 milhões de pontos, 768 dimensões, *m* = 16, uma réplica. Carga útil suposta de 200 bytes por ponto (**suposição minha**: não conheço o tamanho real). Valores em GB decimais.

| Parcela | Conta | GB |
|---|---|---|
| Vetores FP32 | 15·10⁶ × 768 × 4 | 46,1 |
| Vetores int8 | 15·10⁶ × 768 × 1 | 11,5 |
| Vetores binários | 15·10⁶ × 768 / 8 | 1,4 |
| HNSW | 15·10⁶ × 153,6 B | 2,3 |
| Rastreador de ids | 15·10⁶ × 52 B | 0,8 |
| Carga útil (suposta) | 15·10⁶ × 200 × 1,5 | 4,5 |

| Cenário | RAM (com 20%) | Disco (com 20%) | Observação |
|---|---|---|---|
| **A.** FP32 em RAM | 59 | 64 | Exige servidor de 128 GB para dividir com o PostgreSQL e o Django |
| **B.** int8 em RAM, originais em disco, reavaliação | 17,5 | 78 | Cabe em 32 GB de RAM; depende de disco rápido para a reavaliação |
| **C.** Binário em RAM, originais em disco | 5,4 | 66 | **Sem sustentação para 768 dimensões** nas fontes lidas \[2]; só com medição própria |

A restauração de um snapshot do cenário B (cerca de 65 GB) exige cerca de 130 GB livres no destino \[4]. O tamanho do PostgreSQL com o retorno da API em JSONB **não entrou na conta**; é parcela à parte.

### 3.3 Preços de servidor (Hetzner, EUR por mês, sem IVA, consulta em 14/12/2026) \[6]

| Tipo | CPU | RAM | Disco | Preço |
|---|---|---|---|---|
| Nuvem CCX33 | 8 vCPU dedicados | 32 GB | 240 GB NVMe | 117,99 (Helsinque) a 141,49 (EUA) |
| Nuvem CCX43 | 16 vCPU dedicados | 64 GB | 360 GB NVMe | 234,99 a 279,99 |
| Dedicado AX42 | 8 núcleos Ryzen 7 | 64 GB DDR5 ECC | 2 × 512 GB NVMe | 99,00 + 49,00 de instalação |
| Dedicado AX102 | 16 núcleos Ryzen 9 | 128 GB DDR5 ECC | 2 × 1,92 TB NVMe | 259,00 + 129,00 de instalação |

- Os dedicados ficam só na UE (Falkenstein e Helsinque); sem fidelidade mínima e com cancelamento imediato \[6]. A nuvem tem a ressalva de que a página do tipo em Helsinque marca "indisponível no momento" \[6].
- Os tipos baratos de 32 GB (CX53 a 29,99; CAX41 a 41,49) estavam marcados como indisponíveis na página \[6]; **não conto com eles**.
- **Não consultei** outros provedores (por exemplo, com região no Brasil) nem o preço pago do Qdrant Cloud (seção 3.1).

### 3.4 Política de dados

- \[7] **Lei 14.133/2021, art. 24.** "Desde que justificado, o orçamento estimado da contratação poderá ter caráter sigiloso", sem impedir a divulgação do detalhamento dos quantitativos e demais informações para as propostas; o sigilo "não prevalecerá para os órgãos de controle interno e externo". No critério de maior desconto, o preço estimado ou o máximo aceitável consta do edital. Só consegui o texto em trechos curtos, e confirmei o caput, o inciso I e o parágrafo único.
- \[8] **LGPD (Lei 13.709/2018).** Dado pessoal é a informação relacionada a pessoa natural identificada ou identificável (art. 5º, I). O tratamento observa a boa-fé e os princípios, entre eles a segurança ("medidas técnicas e administrativas aptas a proteger os dados pessoais de acessos não autorizados") e a prevenção (art. 6º, VII e VIII). Os agentes adotam medidas de segurança (art. 46). Controlador e operador mantêm o registro das operações (art. 37). O incidente de segurança que possa causar risco ou dano relevante é comunicado à autoridade e ao titular (art. 48). **A transferência internacional de dados pessoais só é permitida em casos listados**, entre eles país com grau de proteção adequado ou garantias oferecidas pelo controlador (art. 33, I e II).

\[Inf.] **O que isso exige da hospedagem:**

1. **O orçamento estimado que a prefeitura digita pode ser sigiloso.** O sistema o guarda e o usa na pesquisa de preços. Isto pede: acesso só por login, conexão cifrada (HTTPS), disco e *backups* cifrados, nenhum valor de orçamento em registro de erro ou de acesso, e a possibilidade de apagar um processo. O art. 24 não proíbe a hospedagem fora da prefeitura, mas o sigilo vale perante terceiros, e o provedor é um terceiro \[Inf.].
2. **O login (nome ou e-mail da servidora) é dado pessoal** \[8]. Com o servidor na UE, o dado sai do Brasil: é transferência internacional (art. 33) \[Inf.]. A base legal e a documentação disso não foram pesquisadas aqui. Hospedar no Brasil evitaria o ponto, mas não pesquisei preços de provedores brasileiros.
3. **Documento real de licitação nunca é versionado** (regra do projeto). O servidor hospedado não muda isso, mas amplia o lugar em que dado real existe; o teste de campo com cotações reais é onde isso pesa.
4. **Acesso por poucas pessoas** (a servidora e o autor): senha forte, segundo fator se o provedor ou o Django permitirem, e porta do Qdrant fechada para a internet, acessível só pelo Django \[Inf.].

## 4. Opções

| | Opção | Prós | Contras | Custo mensal |
|---|---|---|---|---|
| **H1** | Rodar no Mac do autor, exposto por túnel | Sem custo; índice FP32 exato | Depende do computador ligado e da rede; sem controle de acesso próprio; ruim para teste de campo de semanas | 0 |
| **H2** | Dedicado AX42 (64 GB), cenário B | Mais barato; 64 GB deixam folga para PostgreSQL e Django; discos de 512 GB; sem fidelidade | Servidor na UE (LGPD, art. 33); taxa de instalação; sem redundância | 99,00 + 49,00 (única) |
| **H3** | Nuvem CCX33 (32 GB), cenário B | Sem taxa de instalação; criação e remoção por hora | RAM justa com PostgreSQL e Django; 118 a 141, mais caro que o dedicado, e com ressalva de disponibilidade | 118 a 141 |
| **H4** | Dedicado AX102 (128 GB), cenário A (FP32 em RAM) | Índice exato, sem decisão de quantização | 259 + 129; só vale se a medição do cenário B perder recall | 259 + 129 (única) |
| **H5** | Qdrant Cloud pago | Gerenciado; backup | **Preço não conferido** (só a calculadora); o cenário B pede RAM de cerca de 17,5 GB e disco de 78 GB, mais o PostgreSQL à parte | desconhecido |

## 5. Recomendação

**H2 (AX42) com o cenário B**, desde que a medição da forma compacta (A7) mostre recall equivalente ao FP32 no conjunto de avaliação; **H4 como alternativa, se a medição falhar.**

- **Por quê.** É a opção mais barata com RAM de sobra \[6] \[Inf.], e o cenário B cabe com folga (17,5 GB de RAM do Qdrant em 64 GB). Quantização escalar tem erro típico abaixo de 1% segundo o fabricante \[2]; isso é **alegação do fornecedor** e não vale como medição para este projeto.
- **A medição que falta (A7).** Construir a coleção em int8 com originais em disco e comparar com o FP32 exato, com o mesmo conjunto de consultas do R1, o recall dos vizinhos e a precisão no top-10. É a "medição do índice compacto" que o backlog pede. Esta nota não a fez.
- **Carga inicial.** No Mac, onde está o instrumento reprodutível: gerar os vetores, montar a coleção e criar o snapshot (cerca de 65 GB no cenário B \[Inf.]); enviar ao servidor por arquivo (restauração por envio ou por arquivo local) \[4]. Com 50 Mbit/s de subida, o envio leva cerca de 3 horas (conta minha; a banda é suposta). A versão do Qdrant do servidor deve ser a mesma do Mac, ou a seguinte \[4].
- **Atualização diária.** No servidor, uma rotina agendada que coleta o dia anterior (cerca de 3 mil compras, pela média do backlog), embute só os itens novos com o **mesmo modelo e a mesma versão** que o Mac usou, e insere. O custo em CPU não foi medido \[Inf.]; é de dezenas de minutos pela estimativa do backlog, e cabe numa madrugada.
- **Dados.** Servidor com HTTPS, login, disco cifrado, porta do Qdrant interna, nada do orçamento em registro. Decidir antes de contratar se a UE é aceitável (LGPD, art. 33) ou se vale pesquisar provedor no Brasil.

**O que mudaria a recomendação:**

- Se a medição da A7 mostrar queda de recall relevante em int8, passa-se à H4 (FP32 em RAM) ou a um índice menor (por exemplo, só os anos e as UFs necessários ao teste), o que é decisão de escopo e vai ao autor.
- Se o autor ou a orientação exigir hospedagem no Brasil, a H2 sai, e a pesquisa de preço recomeça com outros provedores.
- Se a calculadora do Qdrant Cloud der preço próximo ao da H2, o gerenciado reduz o trabalho de operação; vale conferir antes de fechar.
- Se o PostgreSQL com o retorno em JSONB for grande (centenas de GB), o disco do AX42 (2 × 512 GB) não basta.

## Complemento de 14/12/2026: o Brasil contra a União Europeia

O autor ainda não respondeu se aceita servidor na UE, e a LGPD pesa a favor do Brasil. Páginas oficiais consultadas em 14/12/2026, por leitor de páginas.

### Oracle Cloud, Always Free \[9]

- **O limite atual é menor que o esperado.** Instâncias Ampere A1: "2 OCPUs e 12 GB de memória" para tenancies Always Free (equivalente aos 1.500 horas de OCPU e 9.000 horas de GB por mês); 200 GB de armazenamento em bloco, somando disco de inicialização e volumes; cinco backups \[9]. **Não são 24 GB de RAM.**
- **O cenário B não cabe.** Ele pede cerca de 17,5 GB de RAM \[Inf.] contra 12 GB. O cenário C (5,4 GB) caberia, mas não tem sustentação para 768 dimensões (seção 3.1). Manter o int8 também em disco, com leitura sob demanda, caberia na RAM, ao custo de latência maior (as fontes dizem que a latência dobra ao reduzir pela metade o que fica em RAM \[3]); não medido.
- **Ociosidade.** Instância ociosa "pode ser reclamada" se, em 7 dias, o percentil 95 da CPU, a rede e (nas A1) a memória ficarem abaixo de 20% \[9]. Um servidor de uso eventual, como este, cai nessa condição \[Inf.]. A página não diz se instância parada é reclamada.
- **Região.** Os recursos Always Free devem ser criados na região principal da conta \[9]. As regiões de São Paulo (`sa-saopaulo-1`) e Vinhedo (`sa-vinhedo-1`) existem, com um domínio de disponibilidade cada, mas **não consegui confirmar** que ofereçam Always Free ou formas A1: a página que traz essa tabela devolveu 403 \[9]. O texto avisa de "falta de capacidade de host" temporária.
- **Condições da conta** (cartão, duração do teste, destino dos recursos depois do teste): **não encontradas** nas páginas lidas. O disco de inicialização mínimo aparece como 47 GB numa seção e 50 GB em outra.

### Preço pago de equivalente no Brasil

| Provedor | Configuração | Preço | Situação da consulta |
|---|---|---|---|
| Locaweb Cloud \[10] | Linux "2xLarge": 8 vCPU, 32 GB de RAM, 640 GB de disco | R$ 0,9524 por hora; R$ 640,00 por mês (teto mensal). Mais NAT Gateway R$ 30,00 por mês e IP público R$ 5,00 por mês, ambos marcados como obrigatórios; SSD extra R$ 0,30 por GB por mês | Lido na página oficial; sem data na página. Cerca de R$ 675 por mês no total \[Inf.] |
| AWS `sa-east-1` | m6i.2xlarge (8 vCPU, 32 GiB) ou r6i.xlarge (4 vCPU, 32 GiB), com EBS gp3 de 100 GB | **Não lido.** As páginas oficiais não trazem tabela por região no texto. Os números de um site secundário não nomeiam a região e não os usei | Preço desconhecido |
| Magalu Cloud | Máquina de cerca de 32 GB | **Não lido.** A página carrega o preço por JavaScript ("Carregando calculadora de preços…") | Preço desconhecido |

Não converti reais em euros (sem fonte de câmbio consultada). O servidor de 32 GB da Locaweb tem a RAM do cenário B com folga menor que a do AX42 (64 GB) dividida com o PostgreSQL e o Django \[Inf.].

### Qdrant Cloud pela calculadora oficial

**Não deu para ler.** A calculadora (https://cloud.qdrant.io/calculator) é um aplicativo em JavaScript e devolve só o título; a ferramenta de dimensionamento (https://sizing.qdrant.tech/estimate) respondeu 503 duas vezes; a página de preços da documentação não traz tabela de unidades \[5]. O preço pago continua desconhecido; alguém com navegador precisa abrir a calculadora com 17,5 GB de RAM e cerca de 80 GB de disco.

### UE contra Brasil

| | UE (Hetzner AX42) | Brasil (Locaweb 2xLarge) | Brasil (Oracle Always Free) |
|---|---|---|---|
| Custo | € 99,00 por mês + € 49,00 (instalação), sem IVA | cerca de R$ 675 por mês | 0 |
| RAM e disco | 64 GB; 2 × 512 GB NVMe | 32 GB; 640 GB | 12 GB; 200 GB |
| Cabe o cenário B (17,5 GB de RAM; 78 GB de disco) | Sim, com folga | Sim, com RAM justa | **Não** (RAM) |
| Localização dos dados | Alemanha ou Finlândia | Brasil (a página não diz a cidade) | Brasil, se a região for elegível (não confirmado) |
| LGPD, art. 33 \[8] | O dado pessoal (login) sai do Brasil: **é transferência internacional**, permitida só nos casos do art. 33 (país com proteção adequada, ou garantias oferecidas pelo controlador). Não pesquisei se a UE conta como adequada nem qual instrumento valeria | A hospedagem em si não é transferência internacional \[Inf.] | Idem Brasil, mas o provedor é estrangeiro; se a empresa tratar o dado de fora, a conta pode mudar. Não pesquisei \[Inf.] |
| Demais exigências (arts. 6º, VII e VIII, 37, 46, 48 \[8]) | Iguais nos três | Iguais | Iguais |
| Operação | Servidor dedicado, sem redundância | VM com teto mensal | Risco de reclamação por ociosidade \[9] |

\[Inf.] **Efeito sobre a recomendação.** O art. 33 pesa contra a UE, mas só se o login da servidora for tratado como dado pessoal sob a responsabilidade do projeto, e eu não pesquisei o instrumento que o autorizaria. A opção brasileira de preço conhecido é a Locaweb, cerca de R$ 675 por mês. Se a medição da A7 confirmar o cenário B e o autor preferir o Brasil, a Locaweb é a candidata, a confirmar em preço e em condições de contrato. O Oracle gratuito só serve ao cenário B depois de uma medição com o int8 em disco, e a conta pode ser reclamada.

## Complemento 2 de 14/12/2026: preços lidos no Brasil

Os três preços que faltavam foram lidos em 14/12/2026, à noite, num navegador, nas fontes oficiais \[11] \[12] \[13]. Os números são de catálogo, sem negociação nem desconto por compromisso de prazo.

### Magalu Cloud, pelo simulador oficial \[11]

Preços em reais, "com impostos inclusos", com data de referência de 14/12/2026, às 21h18. As classes são BV (*Balanced Value*) e DP (*Dedicated Performance*).

| Máquina | vCPU | RAM | Disco | Preço por mês |
|---|---|---|---|---|
| BV8-32-100 | 8 | 32 GB | 100 GB | R$ 549,99 |
| BV8-32-150 | 8 | 32 GB | 150 GB | R$ 569,99 |
| DP8-32-100 | 8 | 32 GB | 100 GB | R$ 1.419,00 |
| DP8-64-100 | 8 | 64 GB | 100 GB | R$ 1.930,00 (não há BV com 64 GB) |

- Não há máquina de 4 vCPU com 32 GB; com 4 vCPU, a maior RAM oferecida é 4 GB.
- O disco de 300 GB só existe na classe DP.
- Os primeiros 150 GiB de tráfego de saída, valor padrão do simulador, saíram a R$ 0,00. O simulador não mostrou preço de IP público.

### AWS, região de São Paulo (`sa-east-1`), pelos arquivos de preço da própria página \[12]

Preços em dólares, por hora, sob demanda, Linux, sem impostos. Os arquivos que a página oficial carrega foram publicados em 14/12/2026, às 21h59 UTC. O mês tem 730 horas na conta \[Inf.].

| Instância | vCPU | RAM | Por hora | Por mês \[Inf.] |
|---|---|---|---|---|
| r6g.xlarge (Graviton, ARM) | 4 | 32 GiB | US$ 0,3216 | US$ 234,77 |
| r7g.xlarge (Graviton, ARM) | 4 | 32 GiB | US$ 0,3409 | US$ 248,86 |
| r6i.xlarge | 4 | 32 GiB | US$ 0,4020 | US$ 293,46 |
| m6g.2xlarge (Graviton, ARM) | 8 | 32 GiB | US$ 0,4896 | US$ 357,41 |
| m6i.2xlarge | 8 | 32 GiB | US$ 0,6120 | US$ 446,76 |
| r6g.2xlarge (Graviton, ARM) | 8 | 64 GiB | US$ 0,6432 | US$ 469,54 |
| r6i.2xlarge | 8 | 64 GiB | US$ 0,8040 | US$ 586,92 |

- O disco EBS gp3 custa US$ 0,152 por GB ao mês: 100 GB saem por US$ 15,20 e 200 GB por US$ 30,40.
- O preço do IP público e do tráfego de saída não foi lido.
- As máquinas Graviton são ARM. Que o Qdrant, o PostgreSQL e a pilha Python do sistema rodem nelas é \[Inf.], e não foi conferido.

### Qdrant Cloud, pela calculadora oficial, na AWS de São Paulo \[13]

Dimensão 768, uma réplica, preço médio aproximado em dólares, "VAT excluded". O cálculo usa 24 horas × 30,5 dias.

| Pontos | Quantização | Vetores em disco | O que a calculadora pede | Preço por mês |
|---|---|---|---|---|
| 9.929.067 | nenhuma | não | 3 nós de 16 GiB e 2 vCPU | US$ 654,19 |
| 9.929.067 | escalar | não | 3 nós de 4 GiB e 0,5 vCPU, mais disco | US$ 174,10 |
| 9.929.067 | escalar | sim | 1 nó de 8 GiB e 1 vCPU, mais 26 GiB de disco | US$ 131,87 |
| 16.407.848 | nenhuma | não | 5 nós de 16 GiB e 2 vCPU | US$ 1.090,31 |
| 16.407.848 | escalar | não | 5 nós de 4 GiB e 0,5 vCPU, mais disco | US$ 285,77 |
| 16.407.848 | escalar | sim | 1 nó de 8 GiB e 1 vCPU, mais 63 GiB de disco | US$ 164,37 |

- **Os dois extremos de contagem.** 9.929.067 são as descrições distintas; 16.407.848 são os itens públicos. Correspondem a um ponto por descrição e a um ponto por item, o que a A7 decide.
- **A estimativa de RAM é menor que a nossa.** Para o cenário B com um ponto por item, a calculadora pede 7 GiB de RAM e 95 GiB de disco. A nossa estimativa era de cerca de 17,5 GB. A diferença não foi investigada; a medição da A7 é quem decide.
- **O Qdrant Cloud só hospeda o Qdrant.** O PostgreSQL, o Django e o modelo de representação continuam precisando de outro servidor.
- **Lei aplicável \[Inf.].** O provedor é uma empresa estrangeira, ainda que os dados fiquem na região de São Paulo. Se isso conta como transferência internacional sob a LGPD não foi pesquisado.

### Comparação no Brasil, com o cenário B \[Inf.]

| | Magalu BV8-32-150 | AWS r6i.xlarge com 200 GB gp3 | Locaweb 2xLarge | Qdrant Cloud com vetores em disco, mais um servidor para o resto |
|---|---|---|---|---|
| Preço por mês | R$ 569,99, com impostos | US$ 323,86, sem impostos | cerca de R$ 675 | US$ 132 a 164 só do Qdrant, mais o servidor |
| RAM | 32 GB | 32 GiB | 32 GB | 8 GiB no Qdrant |
| Disco | 150 GB | 200 GB | 640 GB | o da calculadora |
| Operação | VM | VM | VM com teto mensal | Qdrant gerenciado; o resto, uma VM |

Entre as máquinas virtuais no Brasil, a Magalu é a de menor preço lido, e o único preço com impostos já incluídos. O disco de 150 GB é justo para o cenário B (78 GB) mais o PostgreSQL. A restauração de um snapshot pede o dobro do espaço (seção 3.1), então um disco maior viria de volume extra, cujo preço não foi lido. Não converti dólares em reais, porque nenhuma fonte de câmbio foi consultada.

## 6. Perguntas abertas

1. **Ao autor:** a hospedagem na UE é aceitável, ou deve ser no Brasil? Muda o provedor e o custo.
2. **Ao autor:** qual é o tamanho real do PostgreSQL (JSONB) e da carga útil do Qdrant? São entradas das contas da seção 3.2.
3. **A7:** a medição do int8 com reavaliação contra o FP32 (recall e precisão no top-10). Não feita.
4. ~~**Para conferir:** o preço pago do Qdrant Cloud na calculadora oficial, para o cenário B.~~ Lido em 14/12; ver o complemento 2. A calculadora estima menos RAM do que a seção 3.2, e a diferença fica para a medição da A7.
5. **Ao autor:** o servidor guarda dado real de processo? Se sim, há que escrever a base legal e o registro de tratamento (LGPD, arts. 7º, 37 e 46) antes do teste de campo.
6. **Sem resposta nas fontes:** o desempenho (latência) do cenário B em disco NVMe do AX42, com filtro estruturado. Medir.

## 7. Verificação feita

- As contas da seção 3.2 foram feitas à mão, com as fórmulas de \[1]. **Não conferi com a calculadora de dimensionamento do Qdrant** (https://sizing.qdrant.tech/estimate), indicada em \[1].
- Nenhuma medição foi rodada. Nenhum servidor foi contratado nem aberto.

## 8. Fontes lidas, e o quanto de cada uma

Lidas pela ferramenta de leitura de páginas, em 14/12/2026. **As páginas foram lidas por um leitor de páginas e não diretamente por mim; duas têm trechos só resumidos.** Os metadados e os preços podem mudar.

1. Qdrant, *Capacity planning*, https://qdrant.tech/documentation/capacity-planning/. Lida inteira.
2. Qdrant, *Quantization*, https://qdrant.tech/documentation/guides/quantization/. Textual até o caractere 79.874 de 107.959; o resto, só resumo (não usado).
3. Qdrant, *Optimize*, https://qdrant.tech/documentation/ops-optimization/optimize/. Textual até 39.931 de 59.526; o resto, só resumo (não usado).
4. Qdrant, *Snapshots*, https://qdrant.tech/documentation/snapshots/. Lida inteira.
5. Qdrant, *Pricing* e *Pricing and payments*, https://qdrant.tech/pricing/ e https://qdrant.tech/documentation/cloud-pricing-payments/. Lidas; sem data de atualização na página.
6. Hetzner, páginas de nuvem (https://www.hetzner.com/cloud/, `/general-purpose`, `/cost-optimized`) e de servidores dedicados (`/dedicated-rootserver/matrix-ax`, `ax42`, `ax102`, `ax162`). Sem data de atualização na página. Não vi as demais linhas de dedicados (EX, SX).
7. BRASIL. Lei nº 14.133, de 1º de abril de 2021, art. 24. Planalto, https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14133.htm. Só trechos curtos (caput, inciso I, parágrafo único). **Reler o artigo inteiro no Planalto antes de citar no texto.**
8. BRASIL. Lei nº 13.709, de 14 de agosto de 2018 (LGPD), arts. 5º, I, 6º, VII e VIII, 33, 37, 46 e 48. Planalto, https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm. Só trechos curtos; a página mostra versões empilhadas de alguns artigos. **Reler antes de citar.**

9. Oracle, *Always Free Resources*, https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm, e *Regions*, https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm. Lidas; sem data de atualização. As páginas https://www.oracle.com/cloud/free/ e https://www.oracle.com/cloud/data-regions.html devolveram 403 e não foram lidas.
10. Locaweb, *Tabela de preços Locaweb Cloud 2026*, https://www.locaweb.com.br/locaweb-cloud/precos/. Lida; sem data. AWS (https://aws.amazon.com/ec2/pricing/on-demand/ e https://aws.amazon.com/ebs/pricing/) e Magalu Cloud (https://magalu.cloud/precos/) foram abertas, mas sem preço legível.

11. Magalu Cloud, *Preços* (simulador), https://magalu.cloud/precos/#simulador. Lido em 14/12/2026, com data de referência de 14/12/2026, às 21h18, na própria página.
12. AWS, arquivos de preço carregados pela página https://aws.amazon.com/ec2/pricing/on-demand/: `ec2-ondemand-without-sec-sel`, região South America (Sao Paulo), Linux, e `ebs.json`, ambos em `b0.p.awsstatic.com`, com data de publicação de 14/12/2026, às 21h59 UTC. Lidos em 14/12/2026.
13. Qdrant Cloud, *Capacity & Pricing Preview*, https://cloud.qdrant.io/calculator, com `provider=aws` e `region=sa-east-1`. Lida em 14/12/2026.

## 9. Encontradas e não lidas, sem uso no argumento

**Consensus** (conta paga, sem aviso de limite): uma busca sobre quantização escalar e binária de vetores e recall devolveu 20 artigos. **Nenhum foi lido, e nenhum entra no argumento.** Candidatos, para a medição da A7: Martínez-Gil, *Benchmarking embedding compression as physical design for vector retrieval* (2026); Caspari et al., *CoRECT* (2026), sobre a avaliação de compressão de embeddings em escala; Ko et al., *Low-precision quantization for efficient nearest neighbor search* (2021, arXiv); Gao e Long, *RaBitQ* (2024). Buscas de preço e de legislação não são literatura científica; não usei o Consensus para elas.

**Busca web:** as páginas dos itens 1 a 8 acima, por leitura de página. Não houve busca por termos em mecanismo de busca.
