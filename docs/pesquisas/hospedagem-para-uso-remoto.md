---
tipo: pesquisa
titulo: "Hospedagem para uso remoto: onde o sistema roda para a servidora usá-lo pelo navegador (A8)"
status: decidida pelo autor em 15/12, pelo Mac com Tailscale Funnel (ver TCC/decisões/2026-12-15-hospedagem-do-teste-de-campo.md); requisitos recalculados com a A7 no complemento 3 de 15/12; caminhos gratuitos no complemento 4 de 15/12, que recomenda o Mac com Tailscale Funnel para janeiro
criado: 2026-12-14
autor: Rafael Nobre de Souza
relacionado:
  - docs/tasks/backlog.md
  - docs/pesquisas/armazenamento-da-colecao-nacional.md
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

## Complemento 3 de 15/12/2026: requisitos medidos pela A7

> **Como ler.** Mesmas convenções: \[n] é o que a fonte diz, \[Inf.] é conta ou inferência minha. "Medido" quer dizer medido pela A7 (`docs/pesquisas/armazenamento-da-colecao-nacional.md`, abreviada aqui como "A7"), com a amostra de lá. Os preços foram **lidos em 15/12/2026**, nas páginas oficiais, por um navegador, e mudam; as fontes novas são \[14] a \[20], na seção 8. Esta seção pesquisa e recomenda; não contrata nada, não cria conta e não mede servidor nenhum.

### O que mudou

A medição da A7 derrubou as premissas do cenário B (seção 3.2): o int8 em RAM foi descartado (pede 15,8 GiB de RAM anônima com um ponto por item e 9,6 GiB com um por descrição, e não encolhe o disco, porque o vetor original fica para a reavaliação), e a recomendação da A7 é **FP32 em disco com HNSW**. Com isso, os 17,5 GB de RAM e os 78 GB de disco da seção 3.2, e o servidor de 64 GB (H2, AX42) ou de 128 GB (H4, AX102), **deixam de ser o dimensionamento de referência**. A medição ainda tem limites que passam para cá: amostra de até 2 milhões de pontos, payload com 2 dos 5 campos, filtros sintéticos e disco do Mac (SSD local), não de servidor.

### 1. Requisitos recalculados

**Entradas.** Pontos: 16.407.848 (um por item) ou 9.929.067 (um por descrição distinta). Disco em regime: 3.500 B por ponto, e RAM anônima do Qdrant: 255 B por ponto, ambos medidos em 2 milhões de pontos e extrapolados linearmente pela A7. PostgreSQL: **16 GB**, medido em 15/12 com `pg_database_size` (composição na seção 5). Modelo de consulta: pico de 1.290 MiB de RAM e mediana de 18,6 ms por consulta na CPU do Mac, medidos na A2 (`docs/pesquisas/modelo-do-sistema-arctic.md`, caminho 1). Crescimento: cerca de 3 mil compras por dia, a 13,4 itens por compra (medida de 26/11), dá cerca de **40,2 mil itens por dia** \[Inf.]. Restauração: o destino precisa do dobro do tamanho do snapshot \[4]. Folga de 20% em RAM e disco \[1]. Sistema operacional, imagens de contêiner e arquivos do modelo: **10 GiB, suposição minha**.

**Disco (GiB), com a conta aberta.**

| Parcela | Um ponto por item | Um ponto por descrição | Conta |
|---|---|---|---|
| Qdrant em regime | 53,5 | 32,4 | 3.500 B × N ÷ 2³⁰ (A7) |
| PostgreSQL hoje | 16,0 | 16,0 | medido em 15/12; trato os 16 GB como 16 GiB, por segurança |
| Sistema, imagens, modelo | 10,0 | 10,0 | suposição \[Inf.] |
| **Dia 0** | **79,5** | **58,4** | soma |
| Crescimento do Qdrant até 30/06/2027 (181 dias) | + 23,7 | + 14,3 (teto) | itens: 40,2 mil × 3.500 B = 0,131 GiB por dia; descrições: 0,605 × 40,2 mil × 3.500 B = 0,079 GiB por dia, supondo que as descrições novas sejam distintas na mesma proporção da base \[Inf.] |
| Crescimento do PostgreSQL | + 6,6 | + 7,1 | 16 GB ÷ 16,4 mi de itens = 975 B por item (teto: supõe que o banco inteiro seja de itens) × 40,2 mil = 0,037 GiB por dia; na descrição, mais 0,5 GiB para a chave de descrição e o índice \[Inf.] |
| **Junho de 2027** | **109,8** | **79,8** | soma |
| Com 20% de folga | 131,8 | 95,8 | × 1,2 |
| **Pico da restauração do snapshot** | **133,0** | **90,7** | 10 + 16 + 2 × regime do Qdrant |
| Pico com 20% de folga | 159,6 | 108,9 | × 1,2 |

**Disco recomendado: 160 GiB mínimos com um ponto por item (então, 200 GB), 110 GiB com um ponto por descrição (então, 150 GB).** A sua conta de 200 GB confere para o desenho por item e sobra para o por descrição. O que decide o tamanho **não é o crescimento** (cerca de 30 GiB até junho), e sim o **dobro da restauração**: 2 × 53,5 GiB. Se, em vez de restaurar o snapshot, a pasta de armazenamento do Qdrant for copiada com o contêiner parado e na mesma versão, o pico cai ao regime, e 150 GB bastam nos dois desenhos \[Inf.]; **não testei esse caminho**, e a documentação lida indica o snapshot \[4]. Duas observações: o snapshot de um ponto por item (cerca de 53,5 GiB, tamanho que **suponho** igual ao regime, sem medida) somado à coleção **não cabe nos 72 GiB livres do Mac** (107 GiB); o por descrição ocupa 64,7 GiB e cabe, com folga de 7 GiB \[Inf.]. E o envio: a 50 Mbit/s de subida (**suposição**, a banda real é desconhecida), são 2,6 h para o snapshot por item e 1,5 h para o por descrição.

**RAM (GiB).**

| Parcela | Um ponto por item | Um ponto por descrição | Origem |
|---|---|---|---|
| Sistema e serviços | 1,0 | 1,0 | suposição \[Inf.] |
| Django com gunicorn | 0,5 | 0,5 | suposição \[Inf.] |
| Modelo de consulta (Arctic) | 1,3 | 1,3 | pico medido na A2 (1.290 MiB) |
| PostgreSQL (buffers e conexões) | 1,5 | 1,5 | suposição \[Inf.]: a busca por chave primária toca pouco do banco |
| Qdrant, RAM anônima | 3,9 | 2,4 | 255 B × N ÷ 2³⁰ (A7) |
| Qdrant com 20% de folga | 4,7 | 2,8 | × 1,2 |
| **Soma sem cache de páginas** | **9,0** | **7,1** | |

O que sobra da RAM vira cache de páginas, e é ele que o FP32 em disco usa. A A7 emulou isso limitando o contêiner a 1.280 MB e a 2 GB com 2 milhões de pontos (A7, seção 3.3), o que equivale, na coleção inteira, a **10,5 a 16,4 GiB** para o Qdrant (um ponto por item) e **6,4 a 9,9 GiB** (um por descrição). Nesse intervalo, a mediana do servidor foi de 19 a 27 ms com o `ef` padrão e de 35 a 44 ms com `ef` = 200. Numa máquina de **16 GB**, sobram 16 − 4,3 = **11,7 GiB** para o Qdrant: dentro do intervalo medido no desenho por item e acima dele no por descrição. Numa de **8 GB**, sobram 3,7 GiB: o desenho por item **não cabe** (pede 4,7 só de RAM anônima), e o por descrição cabe, mas com menos cache do que qualquer ponto medido, então a latência **não foi medida** e provavelmente é pior \[Inf.].

**Conclusão sobre a sua conta: 16 GB de RAM é o número que fica dentro do que a A7 mediu; 8 GB é o piso do desenho por descrição, e só serve depois de medir.** Em CPU, **2 vCPU é o mínimo e 4 é o confortável** \[Inf.]: o codificador de consulta leva de 11 a 18 ms no Mac, e numa vCPU de nuvem deve levar algumas vezes mais, o que não importa para 5 a 10 cotações; a rotina noturna de cerca de 40 mil itens (ou menos descrições, no desenho por descrição) cabe em dezenas de minutos pela estimativa do backlog. **Disco:** o Qdrant recomenda SSD local com pelo menos 50 mil IOPS para vetores em disco \[3]; o simulador da Magalu oferece volumes de 1.000 a 20.000 IOPS \[14], a AWS cobra IOPS provisionado de gp3 à parte \[15], e a Locaweb e a Hetzner não informam IOPS nas páginas lidas. **A latência no disco do servidor é, portanto, a incógnita principal e só se resolve medindo** (a pergunta 6 da seção 6 continua valendo).

### 2. Preços lidos hoje, nas páginas oficiais

Conversão apenas para comparar: fechamento PTAX de 14/12/2026 (13h02), cotação de venda, US$ 1 = R$ 5,7686 e € 1 = R$ 6,1961 \[19]; a cotação de 15/12 ainda não tinha boletim. A conversão **não inclui** IOF, spread de cartão nem imposto que a página não traga; é indicativa. Mês de 730 horas onde a fonte só dá preço por hora \[Inf.].

**Magalu Cloud** \[14] — simulador oficial, "com impostos inclusos", data de referência na página: 15/12/2026, 02h48. Classe BV (*Balanced Value*), Linux:

| Máquina | vCPU | RAM | Disco | R$ por mês |
|---|---|---|---|---|
| BV2-8-100 | 2 | 8 GB | 100 GB | 189,99 |
| BV4-8-100 | 4 | 8 GB | 100 GB | 219,99 |
| BV4-8-150 | 4 | 8 GB | 150 GB | 259,99 |
| **BV4-16-100** | 4 | 16 GB | 100 GB | **299,99** |
| BV4-16-150 | 4 | 16 GB | 150 GB | 339,99 |

- A classe BV não tem 16 GB com 2 vCPU, nem 32 GB com 4 vCPU ("Não disponível"), e o disco da BV vai só até 150 GB. A classe DP (*Dedicated Performance*) com disco de 300 GB: DP4-16-300 a R$ 854,40.
- **Disco extra (Block Storage): R$ 0,58 por GiB por mês** (100 GiB = R$ 58,00; 200 = 116,00; 300 = 174,00; 500 = 290,00), igual nas cinco opções de IOPS. O disco do volume sai **mais barato que o embutido** na VM (R$ 0,80 por GB entre BV4-16-100 e BV4-16-150). O simulador mostra o volume também por hora (R$ 0,08 por hora para 100 GiB), o que sugere cobrança horária \[Inf.].
- Tráfego de saída: R$ 0,00 até 2.000 GiB simulados. **IP público: o simulador não mostra preço; não lido.**

**AWS, região de São Paulo (`sa-east-1`)** \[15] — arquivos de preço da própria página, publicados em 14/12/2026 às 21h59 UTC, sob demanda, Linux, **sem impostos**:

| Instância | vCPU | RAM | US$ por hora | US$ por mês |
|---|---|---|---|---|
| t3.large | 2 | 8 GiB | 0,1344 | 98,11 |
| m6i.large | 2 | 8 GiB | 0,1530 | 111,69 |
| r6g.large (Graviton, ARM) | 2 | 16 GiB | 0,1608 | 117,38 |
| **r6i.large** | 2 | 16 GiB | 0,2010 | **146,73** |
| t3.xlarge | 4 | 16 GiB | 0,2688 | 196,22 |
| m6i.xlarge | 4 | 16 GiB | 0,3060 | 223,38 |

- **Disco extra (EBS gp3): US$ 0,152 por GB por mês** (200 GB = US$ 30,40); IOPS provisionado além do padrão: US$ 0,0095 por IOPS por mês. **IPv4 público em uso: US$ 0,005 por hora** (US$ 3,65 por mês), arquivo de 14/12/2026, 17h14 UTC. Tráfego de saída: **não lido**. As instâncias `t3` são de CPU com crédito (*burstable*) e as Graviton são ARM; o Qdrant e a pilha do sistema rodarem em ARM é \[Inf.], não conferido.

**Locaweb Cloud** \[16] — página oficial, **sem data** e **sem dizer se os preços incluem impostos**:

| Máquina | vCPU | RAM | Disco | R$ por mês |
|---|---|---|---|---|
| Large | 2 | 8 GB | 160 GB | 160,00 |
| **xLarge** | 4 | 16 GB | 320 GB | **320,00** |
| 2xLarge | 8 | 32 GB | 640 GB | 640,00 |

- **Obrigatórios, por conta:** NAT Gateway R$ 30,00 por mês e IP público R$ 5,00 por mês. A xLarge sai, então, a **R$ 355,00**. **Disco extra (SSD): R$ 0,30 por GB por mês.** Transferência de dados: "Grátis" na tabela. A página não diz a cidade da região.

**Hetzner (UE, referência)** \[17] — páginas oficiais, **sem IVA**, preço com IPv4 incluído, sem data na página. Nuremberg (NBG1) e Helsinque (HEL1):

| Tipo | CPU | RAM | Disco | NBG1 | HEL1 |
|---|---|---|---|---|---|
| CPX32 | 4 vCPU compartilhados | 8 GB | 160 GB NVMe | € 35,99 | € 30,49 |
| **CPX42** | 8 vCPU compartilhados | 16 GB | 320 GB NVMe | € 69,99 | **€ 59,49** |
| CCX23 | 4 vCPU dedicados | 16 GB | 160 GB NVMe | € 86,49 | € 73,49 |

- **Volume extra: € 0,0572 por GB por mês**, sem IVA, lido no texto da chamada da página. A linha de custo otimizado (CX e CAX) aparece como "not available" nas oito linhas; os CPX e os CCX não trazem esse rótulo, mas a disponibilidade real só aparece ao criar o servidor, o que não fiz.

**Oracle Always Free** \[18] — página de documentação, atualizada em 12/06/2026 segundo a própria página. Instâncias Ampere A1 (ARM): **2 OCPUs e 12 GB** para tenancies Always Free; **200 GB de volume de bloco no total, contando o disco de inicialização** (mínimo de 47 GB por instância); 10 TB por mês de saída. Instância ociosa pode ser reclamada se, em 7 dias, o percentil 95 de CPU, a rede e a memória ficarem abaixo de 20%.
- **Cabe?** Disco: os 200 GB já incluem o disco de inicialização, e os totais da seção 1 também incluem o sistema; o pico de 108,9 GiB (por descrição) cabe com folga e o de 159,6 GiB (por item) cabe com pouca folga. RAM: sobram 12 − 4,3 = 7,7 GiB para o Qdrant, **dentro** do intervalo medido do desenho por descrição (6,4 a 9,9 GiB) e **abaixo** do do desenho por item (10,5 a 16,4 GiB). Um servidor de uso eventual cai na condição de ociosidade \[Inf.]. Região (São Paulo ou Vinhedo) e condições de conta (cartão, destino dos recursos) **não foram confirmadas**, e criar conta está fora do que me foi autorizado. É candidata **só** ao desenho por descrição e **sem depender dela**; além de ser ARM.

### 3. H1 reavaliada: rodar no Mac do autor, exposto por túnel

**O que o Mac tem.** MacBook com Apple M4, 10 núcleos e 16 GiB (`docs/projeto.md`); a VM do contêiner está limitada a 10 CPUs e 8 GiB (A7, seção 2); SSD com **72 GiB livres** em 15/12 (A7). O PostgreSQL de 16 GB está carregado, com os 16,4 milhões de itens. **A coleção final do Qdrant ainda não existe**: a construção do índice definitivo espera as decisões A2 e A7, e a A7 só mediu amostras de até 2 milhões de pontos. Os vetores do Arctic, um por descrição distinta, já estão calculados nos arquivos da bateria, de onde a carga parte. Construí-la leva cerca de 1,9 h (um ponto por descrição) ou 3,1 h (por item), e o por item **não cabe no Mac na carga** (pico de 88,3 GiB contra 72) sem apagar os três modelos não finalistas (A7, seção 5.2).

**O túnel.** Li a página dos *Quick Tunnels* da Cloudflare \[20]: criam uma URL temporária `trycloudflare.com` para um serviço local, **sem conta e sem domínio**; "são para teste e desenvolvimento"; **qualquer pessoa com a URL entra**, a menos que se use a opção `--allowed-mail`, que exige um código de uso único enviado por e-mail (pede `cloudflared` 2026.9.2 ou mais novo); não há garantia de disponibilidade; no máximo 200 requisições simultâneas, com 429 além disso; **sem eventos enviados pelo servidor (SSE)**; o endereço muda a cada execução; o acesso acaba quando o processo para. Para endereço fixo e produção, a página manda criar um Cloudflare Tunnel, **cujo preço e requisitos não li**. A Tailscale (Funnel) foi aberta, mas só o menu foi lido; **não uso**.

**Riscos.**

1. **Disponibilidade.** É um notebook numa rede doméstica, sem redundância: suspensão de energia, tampa fechada, bateria, atualização do sistema, queda de luz ou do provedor de internet. Uma queda **durante a sessão** invalida aquele processo no teste alternado por processo \[Inf.]. O endereço do túnel muda a cada reinício, e a servidora precisa receber o novo.
2. **Concorrência com o resto do trabalho.** O desenho por item soma 9,0 GiB sem cache, mais que os 8 GiB da VM do contêiner; subir o limite é possível porque o Mac tem 16 GiB, mas disputa a memória com o macOS e com qualquer experimento aberto \[Inf.].
3. **Confidencialidade e LGPD.** O orçamento estimado que a servidora digitar pode ser sigiloso (seção 3.4). Num Quick Tunnel, a conexão cifrada termina na Cloudflare, que é uma empresa estrangeira, e a Cloudflare vê o tráfego aberto \[Inf., não li o termo]; o e-mail da servidora também passa por ela, no código de uso único \[20]. É a mesma pergunta do art. 33 que a UE levantava, agora com um provedor de túnel. O disco do Mac passa a guardar dado real e a ficar exposto à internet pela rede doméstica: login obrigatório, `DEBUG` desligado, `ALLOWED_HOSTS`, portas do Qdrant e do PostgreSQL fechadas, disco cifrado \[Inf.].
4. **Rede da servidora.** A rede de uma prefeitura pode bloquear o domínio do túnel \[Inf.]; só um ensaio da rede dela mostra.
5. **Não cobre o TCC II.** Segurar o Mac ligado e exposto até meados de 2027 não é razoável.

**Custo.** R$ 0 em dinheiro: o Quick Tunnel dispensa conta e domínio \[20] e a página não cita preço. Não medi a energia do Mac ligado nem a banda do plano residencial, e não li os termos de uso do serviço de túnel.

**Mitigações que cabem.** Ensaio de um dia, feito da rede da servidora; Mac na tomada e sem suspensão \[Inf.]; `--allowed-mail` com o e-mail dela; **plano B pronto** (snapshot já enviado ao servidor e contrato horário aberto num dia de aviso) \[Inf.]; e, para o teste de janeiro, preferir valores de orçamento já públicos ou sintéticos, se o protocolo permitir. Essa última é decisão do autor (pergunta B abaixo).

### 4. Comparação e recomendação

**Para 16 GB de RAM e cerca de 200 GB de disco (desenho por item, o caso exigente):**

| Opção | vCPU, RAM, disco | Preço de lista | Impostos | R$ por mês (indicativo) | Jurisdição |
|---|---|---|---|---|---|
| H1: Mac e túnel | 10 núcleos, 16 GiB, 72 GiB livres | R$ 0 | n.a. | 0 | Brasil (Mac); túnel estrangeiro |
| **Magalu BV4-16-100 + volume de 100 GiB** | 4, 16 GB, 100 + 100 GB | R$ 299,99 + 58,00 | **inclusos** \[14] | **357,99** | empresa brasileira; região não lida \[Inf.] |
| Locaweb xLarge | 4, 16 GB, 320 GB | R$ 320,00 + 30,00 (NAT) + 5,00 (IP) | não informado | **355,00** | empresa brasileira; a página não diz a cidade \[Inf.] |
| AWS `sa-east-1`, r6i.large + gp3 de 200 GB + IPv4 | 2, 16 GiB, 200 GB | US$ 146,73 + 30,40 + 3,65 = US$ 180,78 | sem impostos | 1.042,85 | Brasil (provedor estrangeiro) |
| AWS `sa-east-1`, m6i.xlarge + gp3 de 200 GB + IPv4 | 4, 16 GiB, 200 GB | US$ 257,43 | sem impostos | 1.485,01 | idem |
| Hetzner CPX42, HEL1 | 8, 16 GB, 320 GB NVMe | € 59,49 | sem IVA | 368,61 | UE (Finlândia) |
| Hetzner CPX42, NBG1 | 8, 16 GB, 320 GB NVMe | € 69,99 | sem IVA | 433,67 | UE (Alemanha) |
| Hetzner CCX23, HEL1, + volume de 40 GB | 4 dedicados, 16 GB, 200 GB | € 73,49 + 2,29 = € 75,78 | sem IVA | 469,53 | UE |
| Oracle Always Free | 2 (ARM), 12 GB, 200 GB com o boot | R$ 0 | n.a. | 0 | não confirmada |

**Para 8 GB de RAM e cerca de 150 GB de disco (só o desenho por descrição, depois de medir):**

| Opção | R$ por mês (indicativo) | Conta |
|---|---|---|
| Magalu BV4-8-100 + volume de 50 GiB | 248,99 | 219,99 + 29,00 |
| Locaweb Large (160 GB incluídos) | 195,00 | 160,00 + 30,00 + 5,00 |
| Hetzner CPX32, HEL1 (160 GB) | 188,92 | € 30,49 |
| AWS t3.large + gp3 de 150 GB + IPv4 | 718,55 | US$ 98,11 + 22,80 + 3,65 = US$ 124,56 |

**Recomendação.**

1. **Janeiro (teste de campo): H1, a R$ 0, com ensaio e plano B, e só se as três condições valerem:** (a) o autor decide que o teste **não digita orçamento sigiloso real**, ou aceita que ele passe por um túnel estrangeiro; (b) o ensaio de um dia, da rede da servidora, passa; (c) a coleção final está construída no Mac. O desenho por descrição cabe no disco do Mac, o por item só apagando os modelos não finalistas.
2. **Destino, e janeiro se uma condição falhar: Magalu BV4-16-100 com um volume de 100 GiB, R$ 357,99 por mês, impostos inclusos** (4 vCPU, 16 GB, 200 GB no total). Até junho de 2027 são **R$ 2.147,94** (6 × 357,99); cada mês contratado a menos poupa R$ 357,99. Se a restauração pedir mais espaço do que os 100 GiB do volume (o pico do Qdrant, por item, é de 107 GiB), um volume temporário extra custa R$ 0,58 por GiB por mês, proporcional às horas de uso \[Inf., cobrança horária inferida do simulador].
3. **Por quê.** (i) A sessão com a servidora é o recurso escasso; R$ 358 por mês é pouco perto do custo de perder um processo do teste. (ii) É a única a informar "impostos inclusos" e, com a AWS, a dar data de referência; a Locaweb é R$ 3 mais barata e traz 320 GB, e é um **empate técnico**: troco por ela se o contrato confirmar impostos incluídos. (iii) Sendo empresa brasileira, o provedor evita, em princípio, a pergunta do art. 33 para a hospedagem, e o TLS pode terminar na própria VM \[Inf.; a região das VMs não foi lida]; a LGPD continua exigindo as medidas das seções 3.4 e 6. (iv) A AWS custa cerca de 3 vezes mais, sem motivo técnico que o justifique aqui. A Hetzner custa quase o mesmo (R$ 368,61), mas na UE, e só se justifica se a medição mostrar que o disco das VMs brasileiras é lento demais (se o NVMe dela for local, o que não li). (v) O Oracle gratuito só tem RAM dentro do medido para o desenho por descrição, pode ser reclamado por ociosidade, é ARM e tem região e conta não confirmadas.
4. **A AX42 e a AX102 (H2 e H4) saem da lista.** Com 3,9 GiB de RAM anônima, 64 GB de servidor sobram.

**O que mudaria a recomendação.**

- A A7 adota o desenho por descrição **e** uma medição no servidor, com 8 GB, dá latência aceitável sob filtro: cai para o Magalu BV4-8-100 com 50 GiB (R$ 248,99) ou a Locaweb Large (R$ 195,00), economia de R$ 109 a R$ 163 por mês.
- A latência medida no disco da VM for alta (por exemplo, mediana acima de 100 ms): Hetzner CPX42 (R$ 368,61), se o autor aceitar a UE, ou outra máquina com disco local.
- O ensaio do Mac falhar, ou o teste exigir orçamento sigiloso real: a VM já em janeiro.
- O TCC II não pedir uso remoto depois de janeiro: não contratar, e a conta fica em R$ 0 ou em um mês de VM.
- Locaweb confirmar impostos incluídos: trocar pela xLarge (R$ 355,00 com 320 GB).
- Os preços podem ter mudado até a contratação: reler no dia.

### 5. Seção 6, item 2, e o que fica ao autor

**Item 2 (tamanho do PostgreSQL e da carga útil do Qdrant), respondido onde dá.**

- **PostgreSQL: 16 GB** em 15/12. Composição medida no mesmo dia: a tabela de itens ocupa 7,6 GB (5,0 de dados e 2,6 de índices); a tabela que liga cada item aos registros brutos, 4,4 GB (1,6 de dados e 2,8 de índices); os registros brutos da API, em `JSONB`, 4,0 GB (1,5 de dados e 2,5 de TOAST). **Falta:** o crescimento diário real; usei 975 B por item como teto.
- **Carga útil do Qdrant:** a A7 mediu 253 B por ponto com **2 dos 5 campos** (índice de payload mais armazenamento, 483 MiB em 2 milhões de pontos), o que dá 3,9 GiB (itens) e 2,3 GiB (descrições). A seção 3.2 supunha 300 B por ponto em disco; o piso medido já chega perto, e a A7 estima que dobrar o payload some cerca de 7% ao disco \[Inf.]. **Falta:** medir com os 5 campos.

**Perguntas que ficam ao autor** (as que mudam política de dados ou escopo vão pelo fluxo de decisão relevante):

- **A.** A hospedagem na UE é aceitável, ou deve ser no Brasil? (A pergunta 1 continua aberta; a recomendação acima a evita para a VM, mas o túnel da H1 e a AWS têm provedor estrangeiro.)
- **B.** O teste de janeiro digita **orçamento sigiloso real**, ou valores já públicos ou sintéticos? É a decisão que separa H1 de VM, e é de política de dados.
- **C.** A7: um ponto por item ou por descrição? Muda o disco mínimo (160 contra 110 GiB), a RAM mínima (16 contra 8 GB), o preço (R$ 357,99 contra R$ 248,99) e se o Mac comporta a carga.
- ~~**D.** A coleção final do Qdrant já existe no Mac?~~ Respondida em 15/12: não; o PostgreSQL e os vetores da bateria estão carregados, e a coleção espera a A2 e a A7 (seção 3).
- **E.** Qual é a banda de subida real do Mac? Usei 50 Mbit/s como suposição.
- **F.** O autor aceita cerca de R$ 358 por mês entre janeiro e junho (R$ 2,1 mil), ou o TCC II dispensa o uso remoto? Contratar exige conta e meio de pagamento em nome do autor, e isso eu não fiz.

### Verificação e limites deste complemento

- **Lido, não medido:** todo preço. **Medido:** só o que vem da A7. **Nenhum servidor foi medido** (latência, disco, restauração de snapshot, CPU do codificador); nenhum foi contratado nem aberto, e nenhuma conta foi criada.
- **Não lido:** IP público da Magalu; região (cidade) das VMs da Magalu e da Locaweb; tráfego de saída da AWS; impostos da Locaweb; IOPS da Locaweb e da Hetzner; preço de um Cloudflare Tunnel e termos de uso do Quick Tunnel; região e conta do Oracle; IOF, spread e IVA nas contas em moeda estrangeira.
- **Suposições minhas que movem o resultado:** 10 GiB de sistema e imagens; 1,5 GiB de PostgreSQL em RAM; snapshot do mesmo tamanho do regime; 50 Mbit/s de subida; 40,2 mil itens por dia; fração de descrições distintas dos itens novos igual à da base; mês de 730 horas.
- As contas do disco e da RAM foram feitas por programa e conferidas à mão; os preços foram transcritos das leituras, e as conversões, calculadas com a cotação de \[19].

## Complemento 4 de 15/12/2026: caminhos gratuitos

> **Como ler.** Mesmas convenções: \[n] é o que a fonte diz, \[Inf.] é conta ou inferência minha. As fontes novas são \[21] a \[35], na seção 8, **lidas em 15/12/2026**, num navegador, nas páginas oficiais e nos arquivos de preço que elas carregam. Onde a fonte é um fórum, e não documentação oficial, eu digo. A conversão em reais usa o fechamento PTAX de 14/12/2026 \[19] (US$ 1 = R$ 5,7686); é indicativa e não inclui IOF, spread de cartão nem imposto que a página não traga. Esta seção pesquisa e recomenda. **Não criei conta, não me inscrevi em nada, não digitei dado meu em formulário algum e não contratei nada.** Nenhum servidor foi medido.

### O que mudou

Em 15/12 decidi a A2 (o Arctic, com o `transformers` 4.57.1) e a A7 (um ponto por item, FP32 em disco com HNSW, `ef` = 200). A coluna "por item" do complemento 3 vira o alvo: **16 GB de RAM** (o Qdrant pede de 10,5 a 16,4 GiB para ficar no regime medido), **disco mínimo de 160 GiB** com restauração de snapshot (200 GB, na prática) e **2 a 4 vCPU**. E fixei o limite de custo: **a solução tem de ser gratuita ou quase**, e isso vale mesmo para um mês só de teste. As VMs pagas do complemento 3, todas acima de R$ 300 por mês, saem da lista. A pergunta passa a ser qual caminho gratuito, ou quase, serve ao teste de campo de janeiro de 2027 (5 a 10 cotações reais, a servidora pelo navegador do computador da prefeitura, de 4 a 6 semanas) e, se der, ao TCC II até julho ou agosto. A sessão do R3 é na minha casa, roda no Mac e não entra aqui.

### 1. Créditos de conta nova

**O que cada programa diz** (leitura de 15/12/2026):

| | Google Cloud, teste gratuito \[29] | AWS, plano gratuito \[31] | Azure for Students \[32] | Oracle, teste gratuito \[27] |
|---|---|---|---|---|
| Crédito | US$ 300 | US$ 100 ao abrir a conta, mais até US$ 100 por atividades (**não li quais**) | US$ 100 | US$ 300 |
| Validade | 90 dias, contados da inscrição | 6 meses, ou até o crédito acabar | 12 meses | **30 dias** |
| Cartão | **Exige** cartão ou outra forma de pagamento; retenção temporária de US$ 0,00 a 1,00, liberada em dias ou até um mês; em alguns países, verificação de conta bancária | "A maioria dos novos clientes" não precisa; "em alguns casos" a AWS pede forma de pagamento para verificar a identidade | **Não exige** | **Exige**: "a maioria dos usuários" precisa de celular e cartão; "não será cobrado a menos que faça upgrade" |
| Cobra sozinho ao acabar | **Não**: a conta de teste é encerrada, os recursos são interrompidos, há 30 dias de carência e depois exclusão. Só cobra se eu fizer upgrade | **Não**: o plano gratuito "não incorre cobrança"; ao expirar, a conta fecha, os dados ficam 90 dias; o upgrade para o plano pago reabre | **Não**: sem upgrade, a assinatura e os produtos são desativados | **Não**, a menos que eu faça upgrade; os recursos pagos criados com o crédito são recuperados pela Oracle |
| Quem pode | Quem nunca pagou ao Google Cloud, ao Maps ou ao Firebase e nunca fez o teste; um por cliente | Só quem nunca teve conta na AWS | Estudante em tempo integral (asterisco sem texto localizado; **não li se a UFOPA entra**); um por pessoa; uso para ensino e pesquisa não comercial ou desenvolvimento e teste de aplicações para esses fins | "Disponível em países selecionados" (**lista não lida**) |
| Máquina de 16 GiB permitida | Sim, sem GPU, sem Windows Server, sem Marketplace e **sem poder pedir aumento de cota** \[29]. O número da cota de vCPU do teste **não li** | **Não confirmado.** Os tipos "Free tier eligible" do EC2 são t3.micro, t3.small, t4g.micro, t4g.small, t8i.micro, t8i.small, t9g.micro, t9g.small, c7i-flex.large e m7i-flex.large; r6i, m6i e t3.xlarge **não estão na lista**. O plano é restrito a serviços que "consumiriam imediatamente todo o saldo", mas não achei frase que proíba um tipo fora da lista | **Provavelmente não** (ver abaixo): regiões e tamanhos restritos por assinatura | Sim: a página diz "todos os serviços da OCI" |
| Região no Brasil | A tabela de preços tem São Paulo (`southamerica-east1`) \[30]; que o teste crie recursos nela, **não testei** (não achei restrição de região na página) | Créditos valem em todas as regiões comerciais \[31]; `sa-east-1` não aparece como excluída | **Brazil South só se estiver na lista da assinatura**, e a lista só se vê depois de criar a conta | `sa-saopaulo-1` e `sa-vinhedo-1` existem \[9]; que a conta nova possa escolhê-las: **não confirmado** (a página diz que as regiões do Free Tier "podem diferir durante a inscrição") |

**Quantas semanas o crédito cobre a máquina de 16 GiB com 200 GB de disco, 24 horas por dia** \[Inf.]. Preços lidos em 15/12/2026; mês de 730 horas; semana de 168 horas.

| Máquina | Preço lido | Por mês | Por semana | O crédito cobre |
|---|---|---|---|---|
| **Google, e2-standard-4** (4 vCPU, 16 GiB), São Paulo, disco balanceado de 200 GiB, IPv4 | VM US$ 0,2127408 por hora (155,30); disco US$ 0,000205479 por GiB-hora, ou US$ 0,15 por GiB-mês (30,00); IPv4 em uso US$ 0,005 por hora (3,65) \[30] | US$ 188,95 (R$ 1.090) | US$ 43,60 (R$ 252) | **6,9 semanas (48 dias)** de US$ 300 |
| Google, e2-highmem-2 (2 vCPU, 16 GiB), mesmos disco e IP | VM US$ 0,1434924 por hora (104,75) \[30] | US$ 138,40 (R$ 798) | US$ 31,94 (R$ 184) | **9,4 semanas (66 dias)** |
| AWS, r6i.large (2 vCPU, 16 GiB) + gp3 de 200 GB + IPv4, `sa-east-1` | Do complemento 3 \[15] | US$ 180,78 (R$ 1.043) | US$ 41,72 (R$ 241) | **2,4 semanas** (US$ 100) a **4,8** (US$ 200) |
| AWS, m6i.xlarge (4 vCPU, 16 GiB) + gp3 + IPv4 | Do complemento 3 \[15] | US$ 257,43 (R$ 1.485) | US$ 59,41 (R$ 343) | 1,7 a 3,4 semanas |
| **Azure, B4as_v2** (4 vCPU, 16 GiB \[33]), Brazil South + Standard SSD E15 + IPv4 estático padrão | VM US$ 0,242 por hora (176,66); disco US$ 35,84 por mês (o E15 é de 256 GiB, \[Inf.]); IPv4 US$ 0,005 por hora (3,65) \[33] | US$ 216,15 (R$ 1.247) | US$ 49,88 (R$ 288) | **2,0 semanas** (US$ 100) |
| Azure, E2as_v5 (2 vCPU, 16 GiB), mesmos disco e IP | VM US$ 0,181 por hora (132,13) \[33] | US$ 171,62 (R$ 990) | US$ 39,60 (R$ 228) | 2,5 semanas |
| **Oracle, VM.Standard.E4.Flex** com 2 OCPU e 16 GB + Block Volume de 200 GB | OCPU US$ 0,025 por hora, memória US$ 0,0015 por GB-hora (54,02); volume US$ 0,0255 por GB-mês (5,10) mais desempenho de 10 unidades por GB, US$ 0,0017 por unidade-GB-mês (3,40, **10 unidades é suposição minha**) \[28]. IP público: **não lido** | US$ 62,52 (R$ 361) | US$ 14,43 (R$ 83) | O crédito de US$ 300 cobriria 20,8 semanas, **mas expira em 30 dias (4,3 semanas)**; no período gasto cerca de US$ 61,7 (R$ 356) |

Leitura:

- **Google Cloud é o único crédito que cobre a máquina de 16 GiB e 4 vCPU pelo tempo do teste** (6,9 semanas, contra 4 a 6 de uso), com cartão e sem cobrança sozinha. A folga é de cerca de uma semana; o ensaio e o plano de restauração do snapshot (53,5 GiB, a 50 Mbit/s suposto, 2,6 h) gastam parte dela. O crédito é em dólar e passa de R$ 1.700; **depois dele o mesmo servidor custa cerca de R$ 1.090 por mês, três vezes a Magalu do complemento 3** (R$ 358). Os 90 dias correm desde a inscrição, então a conta só se abre no dia em que o servidor for necessário. A regra de cobrança de uma VM parada **não li** (\[Inf.]: o disco continua, a VM não); desligar a VM entre as sessões poderia esticar o crédito. A latência no disco balanceado **não foi lida nem medida**; o Qdrant recomenda SSD com pelo menos 50 mil IOPS \[3] e os 20 a 45 ms da A7 foram no SSD do Mac.
- **AWS não serve.** O plano gratuito não lista uma máquina de 16 GiB; para usá-la eu teria de migrar ao plano pago, com cartão, e o crédito de US$ 100 a 200 cobriria de 1,7 a 4,8 semanas. Cobrança além do crédito passaria a ser possível.
- **Azure for Students não serve a este desenho.** Os 12 meses de validade e a ausência de cartão são bons, mas as fontes que li sobre a restrição **são fóruns, não documentação oficial** \[34]: a assinatura de estudante é limitada por política a uns 3 a 5 locais, **diferentes para cada pessoa** (exemplos postados: `switzerlandnorth`, `germanywestcentral`, `polandcentral`, `swedencentral`, `francecentral`; e `northcentralus`, `denmarkeast`, `belgiumcentral`, `mexicocentral`, `norwayeast`; nenhum é `brazilsouth`); há cota regional de 4 vCPU e muitos tamanhos aparecem como indisponíveis; os tamanhos recomendados aos estudantes são B2ats_v2, B2ts_v2 e B2als_v2 (de 1 a 4 GiB), e aumento de cota não é aceito. Isso é **relato de usuários**; só criando a conta se veria a lista da minha assinatura, e isso eu não fiz.
- **Oracle, teste gratuito**, cobriria **30 dias** de uma VM de 16 GB a cerca de US$ 62 por mês de lista. É a mais barata das VMs pagas lidas (R$ 361 por mês, na lista), mas o crédito acaba em 30 dias, e o teste de janeiro dura de 4 a 6 semanas. Depois dos 30 dias o recurso pago é recolhido, a menos que eu migre para o plano pago, e então pagaria o preço de lista. Crédito de US$ 300 no Brasil, região brasileira na conta nova e o preço regional de São Paulo **não confirmei**: a API de preços lida é a lista global, sem região \[28].

### 2. GitHub Student Developer Pack \[35]

Lida em 15/12/2026, sem data na página. **Não há crédito de DigitalOcean, Google Cloud, AWS, Oracle nem Hetzner na lista de ofertas de hoje.** O que aparece de nuvem:

- **Microsoft Azure:** "acesso gratuito a mais de 25 serviços mais US$ 100 de crédito, sem cartão, para estudantes de 18 anos ou mais". É a mesma oferta do Azure for Students da seção 1 \[Inf.]; não somam, e valem as mesmas restrições de região e tamanho.
- Microsoft Visual Studio Dev Essentials: "1 ano de serviços Azure com US$ 200 de crédito no primeiro mês". Condições **não lidas**; fica fora da conta.
- Heroku: crédito de US$ 13 por mês por 24 meses. É plataforma de aplicações; não li limites de memória nem de disco, e não vejo como hospedar o Qdrant de 16 GiB ali \[Inf.].
- MongoDB Atlas, US$ 50 de crédito: é outro banco, não serve ao Qdrant.
- A regra de verificação do estudante (documento da UFOPA) **não li**.

Conclusão: o Pack hoje não traz crédito de nuvem utilizável além do Azure.

### 3. Oracle Always Free: 12 GB cabem no desenho por item?

**Condições lidas** (\[18] e \[27], ambas de 2026; a primeira atualizada em 12/06, a segunda em 29/06):

- Os recursos Always Free ficam na **região principal** da conta e só nela; fora dela, o volume de bloco é cobrado, e a instância Always Free só se cria na região principal \[18]. A página do Free Tier avisa: "na inscrição, escolha a região principal com cuidado" \[27]. Que **São Paulo ou Vinhedo** possam ser a região principal de uma conta Free: **não confirmei**; a página oficial do Free Tier diz que as regiões "podem diferir durante a inscrição" \[27], e a página de regiões de dados da Oracle abriu em outra coisa.
- **Cartão e celular**: exigidos para "a maioria dos usuários"; o cartão "não será cobrado a menos que você faça upgrade" \[27].
- Ampere A1 (ARM): **2 OCPUs e 12 GB** no total da conta; 200 GB de volume de bloco contando o disco de inicialização; se a conta tiver mais A1 do que o limite, as instâncias são desativadas e apagadas em 30 dias \[27]. Pode faltar capacidade na região ("out of host capacity") \[18].
- **Ociosidade** \[18]: a instância "pode ser reclamada" se, **em 7 dias, as três condições valerem ao mesmo tempo**: percentil 95 de CPU abaixo de 20%, rede abaixo de 20% e (só nas A1) memória abaixo de 20%. \[Inf.] Como as três precisam valer juntas, um Qdrant que mantenha mais de 20% da memória (2,4 de 12 GiB) em uso provavelmente a livra do critério; não li se o cache de páginas conta como memória utilizada.

**Cabe?** Com as contas do complemento 3: sobram 12 − 4,3 = **7,7 GiB** para o Qdrant. Para o desenho por item, a RAM anônima do Qdrant (4,7 GiB com folga de 20%) cabe, mas o intervalo em que a A7 mediu 19 a 44 ms é de **10,5 a 16,4 GiB**; 7,7 GiB é 73% do piso medido. **Não cabe no regime medido**, e a leitura do complemento 3 se confirma. Roda fora do medido, com mais disco e menos cache; a latência **não foi medida** e, pela direção do que a A7 mediu, é pior; quanto, só medindo na própria máquina. O disco (200 GB, pico de 159,6 GiB por item) cabe com pouca folga. A máquina é ARM: que o Qdrant, o `transformers` 4.57.1 e o Arctic rodem nela é \[Inf.], **não conferi**. Para o desenho por descrição, os 7,7 GiB ficam **dentro** do intervalo medido (6,4 a 9,9 GiB), como o complemento 3 já dizia; mas a A7 decidiu hoje o desenho por item.

### 4. O Mac como servidor

Condições já registradas no complemento 3 (seção 3) continuam valendo, com uma atualizada: a coleção por item pedia apagar os vetores dos modelos não finalistas (pico de 88,3 GiB contra 72 GiB livres), e isso foi feito em 15/12 (C30), com o disco livre passando a 164 GiB. A RAM da coleção inteira (9,0 GiB sem cache) disputa o macOS, e uma queda durante a sessão invalida aquele processo do teste alternado. Vantagem: **o disco é o SSD do Mac, o mesmo em que a A7 mediu**, então a latência não depende de um volume de nuvem desconhecido.

#### (a) Cloudflare Tunnel nomeado e Cloudflare Access \[23] a \[26]

- **Preço.** Tunnel: "disponível em todos os planos" \[24]. Plano Zero Trust Free: **US$ 0 para sempre**, até 50 usuários; log padrão de até 24 horas; **sem SLA** \[23]. Plano Free de sites e DNS: US$ 0 por mês \[23]. O código de uso único por e-mail é uma opção do Access: "o Access envia um PIN a endereços aprovados"; o PIN vale por 10 minutos e é de uso único \[25]. Limites do Access na página de limites: 500 aplicações, 1.000 e-mails por regra \[25]. **R$ 0**, mais o domínio que já tenho.
- **Cartão.** O guia diz que, para criar a organização Zero Trust, é preciso "selecionar um plano e informar os dados de pagamento; se escolher o Free, esta etapa ainda é necessária, mas não há cobrança" \[25]. **O Access exige cartão mesmo no plano gratuito.** Que o túnel em si dispense a organização Zero Trust, **não li**. Risco de cobrança sozinha: não li regra de mudança automática; o plano pago por usuário só entra se eu o escolher (US$ 7 por usuário por mês, acima de 50 usuários) \[23].
- **Domínio e DNS.** Publicar a aplicação exige "um site adicionado à Cloudflare" \[24], e o Access exige "um domínio ativo na Cloudflare" \[25]. No plano Free só existe a configuração **completa**: os servidores de nome do domínio passam a ser os da Cloudflare \[26]. A configuração por CNAME, que manteria o DNS onde está, é **só dos planos Business e Enterprise** (US$ 200 por mês no Business \[23]) \[26]. **Não sei se o DNS do meu domínio já está na Cloudflare**; se não estiver, a mudança leva todos os registros do domínio (inclusive e-mail) e pede copiá-los antes. Subdomínio de mais de um nível pede certificado avançado, pago \[24]: usar um nível só (por exemplo, `cotacao.dominio`).
- **URL fixa.** Sim: o nome público fica no meu domínio \[24]. O Quick Tunnel, não \[20].
- **Onde o TLS termina: na borda da Cloudflare.** A página de modos de criptografia descreve duas conexões: visitante a Cloudflare e Cloudflare à origem \[26]. Pelo Tunnel, a Cloudflare leva o tráfego até o `cloudflared` no Mac por uma conexão de saída cifrada \[24]. Portanto a Cloudflare **abre o tráfego** do navegador da servidora (login, valores do orçamento) \[Inf., a partir de \[24] e \[26]; não li o termo de uso nem o aditivo de dados]. O e-mail dela também passa pela Cloudflare no código. É empresa estrangeira; a pergunta do art. 33 da LGPD é a mesma.
- **Alertas.** (i) Publicar a aplicação **sem criar a regra do Access deixa o site aberto a qualquer pessoa na internet** \[24]. (ii) O PIN já vem "usado" quando um filtro de e-mail da rede escaneia a mensagem e segue o link, e o remetente `noreply@notify.cloudflare.com` pode ser bloqueado \[25]: **o ensaio na rede da servidora precisa incluir receber o código**. (iii) O Access sozinho não substitui o login do Django; é uma camada a mais.

#### (b) Tailscale Funnel \[21] \[22]

- **Preço.** Plano Personal: **US$ 0, "grátis para sempre"**, até 6 usuários, dispositivos ilimitados \[22]. O Funnel está "disponível em todos os planos" e **em beta** \[21]. Cartão e a exigência de conta de identidade na inscrição: **não li**. **R$ 0.**
- **Limites** \[21]: só nomes do domínio `nome-da-rede.ts.net`; só as portas 443, 8443 e 10000; só TLS; "limites de banda não configuráveis" (**o número não está na página**); o tráfego é público, "para qualquer um acessar". Sobre o macOS a página diz duas coisas que não se encaixam bem: que é preciso uma das variantes de código aberto do aplicativo, e que encaminhar uma porta só funciona com a versão da loja ou a autônoma com extensão de sistema. **Conferir qual variante está instalada antes do ensaio.** **Não há camada de autenticação**: o único controle é o login do Django.
- **URL fixa.** Sim, enquanto o nome da máquina e da rede não mudarem (`maquina.rede.ts.net`); não é um endereço no meu domínio e não pede domínio nem DNS \[21].
- **Onde o TLS termina: no Mac.** A página diz que o Funnel cria "um túnel cifrado" por proxy TCP, que o relé "**não pode decifrar** os dados" e que só funciona com conexões cifradas por TLS \[21]. Os certificados HTTPS são criados pelo Tailscale para o nome da máquina \[21]. \[Inf.] O relé vê só tráfego cifrado e metadados; o conteúdo é aberto no Mac. **Não li** de onde vem a chave privada do certificado nem se o nome da máquina fica visível em registros públicos de certificados.
- **Alertas.** Beta, sem SLA e sem portão por e-mail; é a opção com menos exposição a terceiro e a com menos controle de acesso.

### 5. Opções, em ordem

| # | Opção | R$ em dinheiro | Cobre | Cartão e cobrança automática | Região e jurisdição | TLS termina | Cabe no desenho por item | Depois de janeiro |
|---|---|---|---|---|---|---|---|---|
| 1 | **Mac + Tailscale Funnel** | 0 | Sem relógio; enquanto o Mac estiver ligado e na rede (beta, sem SLA) | Cartão **não li**; plano Personal US$ 0 \[22] | Dados no Mac, no Brasil; relé Tailscale estrangeiro vê só tráfego cifrado | **No Mac** | Sim, no disco medido, liberado pela C30; RAM do Mac disputada | Só enquanto eu mantiver o Mac ligado (não razoável por meses) |
| 2 | **Mac + Cloudflare Tunnel + Access** | 0 (domínio já meu) | Idem, e com URL no meu domínio | **Cartão exigido** no Access, mesmo no Free, sem cobrança no Free | Dados no Mac; Cloudflare estrangeira | **Na Cloudflare** | Idem | Idem; DNS do domínio vai para a Cloudflare |
| 3 | Mac + Quick Tunnel com `--allowed-mail` \[20] | 0 | Ensaio | Sem conta, sem domínio, sem cartão | Cloudflare estrangeira | Na Cloudflare | Idem | Endereço muda a cada execução; não serve à servidora |
| 4 | **Google Cloud, teste** (e2-standard-4, São Paulo) | 0 durante o crédito; depois, R$ 1.090 por mês | **6,9 semanas** de 24 horas; 90 dias no máximo | **Cartão exigido**; não cobra sozinho \[29] | São Paulo; empresa estrangeira | Na própria VM (se eu pôr o proxy), \[Inf.] | **Sim** (4 vCPU, 16 GiB); latência do disco **não medida** | Não: até 90 dias da inscrição |
| 5 | Oracle, teste (E4.Flex, 16 GB) | 0 por 30 dias; depois ~R$ 361 por mês | **4,3 semanas** (30 dias) | Cartão e celular; não cobra sem upgrade | Região brasileira **não confirmada**; estrangeira | Na própria VM, \[Inf.] | Sim | Não: recolhida aos 30 dias |
| 6 | Oracle Always Free (A1, 12 GB) | 0 | Sem prazo; risco de recolhimento por ociosidade \[18] | Cartão e celular | Região brasileira **não confirmada** | Na própria VM, \[Inf.] | **Não, no regime medido** (7,7 de 10,5 a 16,4 GiB); só o desenho por descrição | Cobre o tempo, não a RAM |
| 7 | AWS, plano gratuito | 0 enquanto crédito | 1,7 a 4,8 semanas, só migrando ao plano pago | Sem cartão no plano gratuito, mas 16 GiB exige o plano pago | `sa-east-1`; estrangeira | Na VM | Só no plano pago | 6 meses de validade |
| 8 | Azure for Students | 0 | ~2 semanas, se a região e o tamanho existirem | Sem cartão | Lista de regiões por assinatura, **provavelmente sem Brasil** (fóruns) | Na VM | **Provavelmente não** | 12 meses, mas o crédito é de US$ 100 |
| 9 | GitHub Student Developer Pack | 0 | Só o Azure da linha 8 | Verificação de estudante **não lida** | — | — | Não | — |

### 6. Recomendação, em ordem

1. **Janeiro: Mac e Tailscale Funnel (opção 1), a R$ 0**, com o ensaio de um dia feito da rede da servidora, o Mac na tomada e sem suspensão, e o login do Django como única barreira (senha forte, `DEBUG` desligado, `ALLOWED_HOSTS`, portas do Qdrant e do PostgreSQL fechadas). **Por quê:** é a única opção que custa R$ 0, não pede domínio nem DNS, não li exigência de cartão, usa o SSD em que a A7 mediu e **termina o TLS no Mac**, o que é o ponto mais sensível da política de dados. **Custo:** sem portão por e-mail, beta, banda limitada sem número publicado, e a URL termina em `.ts.net`.
2. **Alternativa à 1, se eu quiser o portão com código por e-mail e a URL no meu domínio: Mac e Cloudflare Tunnel com Access (opção 2).** Custa R$ 0, **exige cartão** no cadastro do Zero Trust (sem cobrança no Free), **exige mover o DNS do domínio para a Cloudflare** (e copiar os registros antes), e **o TLS termina na Cloudflare**, que abre o tráfego. É o caso em que o ganho de segurança de acesso se paga com a decisão de dados.
3. **Plano B, se o ensaio falhar ou o Mac não servir: Google Cloud, teste gratuito (opção 4), aberto só no dia da necessidade.** R$ 0 por 6,9 semanas com 4 vCPU e 16 GiB; cartão exigido, sem cobrança sozinha; o snapshot de 53,5 GiB vai por envio. Depois dos 48 dias de uso contínuo, ou dos 90 dias da inscrição, o servidor deixa de existir; a conta mensal depois disso é de cerca de R$ 1.090, acima do limite de custo.
4. **Plano B2: Oracle, teste de 30 dias (opção 5)**, só se a região brasileira e o crédito no Brasil forem confirmados; cobre 4,3 semanas, menos que o teste de 6.
5. **Oracle Always Free só se a A7 voltar ao desenho por descrição e depois de medir a latência na própria máquina** (opção 6).
6. **Fora:** AWS (16 GiB não é elegível no plano gratuito, 1,7 a 4,8 semanas se migrar), Azure for Students (regiões e tamanhos restritos, 2 semanas) e GitHub Pack (sem crédito de nuvem utilizável).

**O que cada uma cobre além de janeiro (TCC II, até julho ou agosto).** **Nenhuma opção gratuita sustenta um servidor de 16 GiB ligado de fevereiro a agosto.** O Mac não tem relógio, mas depende de mim; o Oracle Always Free cobre o prazo e não a RAM; o Google cobre 48 dias; o resto, menos. Para o TCC II, reavaliar em fevereiro com o que o teste de janeiro mostrar: janelas de uso agendadas no Mac, um índice só do recorte do teste (por exemplo, as UFs e os anos necessários, o que **é decisão de escopo** e eu **não medi**) ou, só então, uma VM paga.

**O que mudaria a recomendação.**

- O ensaio da rede da servidora falhar (bloqueio do domínio `ts.net`, ou o PIN da Cloudflare não chegar): passo à 2, depois à 3.
- O DNS do meu domínio já estar na Cloudflare: a opção 2 perde o custo de mudança e fica mais barata de adotar; continua exigindo cartão.
- O teste de janeiro usar só valores públicos ou sintéticos: a pergunta de jurisdição some, e a opção 2 deixa de ser problema de dados.
- A política de dados exigir empresa e região brasileiras: **nenhuma opção gratuita que li atende**; entram as pagas do complemento 3 (Magalu R$ 358, Locaweb R$ 355), acima do limite de custo.
- Preço, cota ou lista de regiões diferirem no cadastro real: reler no dia; nenhum valor aqui foi confirmado numa conta.

**Para o autor decidir (as de política de dados vão pelo fluxo de decisão relevante).**

- **A.** Aceito que o orçamento sigiloso real passe por provedor estrangeiro (Cloudflare, Tailscale como relé, ou Google na VM)? Ou o teste de janeiro usa valores públicos ou sintéticos? É a mesma pergunta B do complemento 3, agora com o preço da opção gratuita.
- **B.** O DNS do meu domínio está na Cloudflare? Aceito movê-lo?
- **C.** Aceito pôr um cartão (de limite baixo) no Google ou na Cloudflare, sem cobrança prevista? O Google e a Cloudflare dizem que não cobram; eu não consegui verificar isso numa conta.
- **D.** O Mac fica ligado, na tomada e sem suspensão durante as janelas de uso?

### Verificação e limites do complemento 4

- **Lido, não medido:** todo preço e toda condição, em 15/12/2026. **Nada foi confirmado numa conta**: cotas de vCPU, regiões da conta nova, tamanhos permitidos e condições de cartão só aparecem depois do cadastro, que eu não fiz.
- **Não lido:** número de cota de vCPU do teste do Google; regra de cobrança de VM parada; atividades que dão os US$ 100 extras da AWS; lista de países do crédito da Oracle; região principal brasileira na conta Free; condições de cartão e de identidade do Tailscale; se criar o Tunnel da Cloudflare dispensa a organização Zero Trust; termo de uso e aditivo de dados da Cloudflare e da Tailscale; de onde vem a chave do certificado do Funnel; número do limite de banda do Funnel; texto do asterisco de elegibilidade e lista de países do Azure for Students; regra de verificação do GitHub Pack; IOPS dos discos do Google, do Azure e da Oracle; se o preço do IPv4 do Google em São Paulo é o da tabela de Iowa; preço regional da Oracle em São Paulo (a API é global); IP público da Oracle.
- **Fontes que não são oficiais:** os fóruns da Microsoft sobre o Azure for Students \[34].
- **Suposições minhas que movem o resultado:** mês de 730 horas e semana de 168; máquina ligada 24 horas por dia; disco balanceado de 200 GiB no Google, Standard SSD E15 de 256 GiB no Azure, 10 unidades de desempenho por GB na Oracle; o crédito da Oracle cobrir a VM de lista; a cotação PTAX de 14/12.
- As contas de custo foram feitas por programa e conferidas à mão; os preços foram transcritos das leituras e as conversões, calculadas com a cotação de \[19].

## 6. Perguntas abertas

1. **Ao autor:** a hospedagem na UE é aceitável, ou deve ser no Brasil? Muda o provedor e o custo.
2. **Ao autor:** qual é o tamanho real do PostgreSQL (JSONB) e da carga útil do Qdrant? São entradas das contas da seção 3.2. **Respondida em parte em 15/12:** PostgreSQL de 16 GB e piso de 253 B por ponto no Qdrant; ver a seção 5 do complemento 3, que diz o que falta.
3. **A7:** a medição do int8 com reavaliação contra o FP32 (recall e precisão no top-10). Não feita.
4. ~~**Para conferir:** o preço pago do Qdrant Cloud na calculadora oficial, para o cenário B.~~ Lido em 14/12; ver o complemento 2. A calculadora estima menos RAM do que a seção 3.2, e a diferença fica para a medição da A7.
5. **Ao autor:** o servidor guarda dado real de processo? Se sim, há que escrever a base legal e o registro de tratamento (LGPD, arts. 7º, 37 e 46) antes do teste de campo.
6. **Sem resposta nas fontes:** o desempenho (latência) do cenário B em disco NVMe do AX42, com filtro estruturado. Medir. **Em 15/12:** o cenário B e o AX42 saíram da lista; a medição que falta é a do FP32 em disco no servidor escolhido (complemento 3, seção 1).
7. **Ao autor:** as perguntas A a F da seção 5 do complemento 3 (política de dados do teste de janeiro, desenho por item ou por descrição, estado da coleção no Mac, banda de subida, orçamento mensal).

## 7. Verificação feita

- As contas da seção 3.2 foram feitas à mão, com as fórmulas de \[1]. **Não conferi com a calculadora de dimensionamento do Qdrant** (https://sizing.qdrant.tech/estimate), indicada em \[1].
- Nenhuma medição foi rodada. Nenhum servidor foi contratado nem aberto.

## 8. Fontes lidas, e o quanto de cada uma

Lidas pela ferramenta de leitura de páginas, em 14/12/2026. **As páginas foram lidas por um leitor de páginas e não diretamente por mim; duas têm trechos só resumidos.** Os metadados e os preços podem mudar.

As fontes 14 a 20 foram lidas em 15/12/2026 num navegador, diretamente no texto das páginas e nos arquivos de preço que elas carregam, sem resumo intermediário.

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

14. Magalu Cloud, *Preços* (simulador), https://magalu.cloud/precos/. Lido em 15/12/2026; a página informa "impostos inclusos" e "data de referência em 15/12/2026 às 02:48". O componente usa *shadow DOM*; foram lidas 48 combinações de vCPU (2, 4, 8), RAM (8, 16, 32, 64), disco (100, 150, 300, 500) e as duas classes, o Block Storage com 100, 200, 300 e 500 GiB nas cinco opções de IOPS, e o tráfego de saída de 150 a 2.000 GiB. O simulador arredonda a combinação pedida para a máquina existente mais próxima (por exemplo, 2 vCPU com 32 GB virou BV2-16-100).
15. AWS, arquivos de preço carregados pela página https://aws.amazon.com/ec2/pricing/on-demand/, em `b0.p.awsstatic.com/pricing/2.0/meteredUnitMaps/`: `ec2/USD/current/ec2-ondemand-without-sec-sel/South America (Sao Paulo)/Linux/index.json` (publicação 14/12/2026, 21h59 UTC; 771 entradas na região, filtradas por Linux, sem software pré-instalado, sem licença, de 2 a 8 vCPU e de 8 a 32 GiB), `ec2/USD/current/ebs.json` (mesma data; gp3 em São Paulo) e `vpc/USD/current/vpc.json` (publicação 14/12/2026, 17h14 UTC; IPv4 público em uso). Lidos com `fetch` dentro da página, em 15/12/2026. Os arquivos não trazem imposto.
16. Locaweb, *Tabela de preços Locaweb Cloud 2026*, https://www.locaweb.com.br/locaweb-cloud/precos/. Lida em 15/12/2026; sem data na página. Tabela de máquinas Linux, recursos de rede e armazenamento adicional. A nota de rodapé sobre o mês de 672 horas está na linha das máquinas Windows.
17. Hetzner, páginas de nuvem https://www.hetzner.com/cloud/regular-performance/, `/general-purpose/`, `/cost-optimized/` e `/block-storage/`. Lidas em 15/12/2026; sem data de atualização na página. Os preços ficam em elementos de texto ocultos ("excl. VAT"), por localização; usei NBG1 e HEL1. O preço do volume vem do texto da chamada da página de armazenamento em bloco.
18. Oracle, *Always Free Resources*, https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm. Lida em 15/12/2026; a página diz "Updated 2026-06-12". Trechos sobre a forma A1, o volume de bloco, o tráfego de saída e a ociosidade.
19. Banco Central do Brasil, PTAX, serviço Olinda: `https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/CotacaoMoedaDia`, parâmetros `moeda` (USD, EUR) e `dataCotacao`. Lido em 15/12/2026. Boletim "Fechamento PTAX" de 14/12/2026 (13h02): USD compra 5,7680 e venda 5,7686; EUR compra 6,1943 e venda 6,1961. Para 15/12/2026 não havia boletim.
20. Cloudflare, *Quick Tunnels*, https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/. Lida em 15/12/2026; a página diz "Last updated Dec 3, 2026". Lida inteira. A página da Tailscale sobre o Funnel (https://tailscale.com/kb/1223/funnel) foi aberta, mas só o menu foi lido; não é fonte.

As fontes 21 a 35 foram lidas em 15/12/2026 num navegador, diretamente no texto das páginas e nos arquivos de preço que elas carregam. Nenhuma conta foi criada e nenhum dado meu foi digitado.

21. Tailscale, *Tailscale Funnel*, https://tailscale.com/docs/features/tailscale-funnel. Lida inteira; a página diz "Last validated: Jan 20, 2026" e que o Funnel está em beta.
22. Tailscale, *Pricing*, https://tailscale.com/pricing. Lida; sem data. Plano Personal: US$ 0, "free forever", até 6 usuários.
23. Cloudflare, *Plans*, https://www.cloudflare.com/plans/, e *Zero Trust & SASE Plans*, https://www.cloudflare.com/plans/zero-trust-services/. Lidas; sem data na página.
24. Cloudflare, *Cloudflare Tunnel*, https://developers.cloudflare.com/tunnel/ ("Last updated Nov 18, 2026"; "Available on all plans"); *Cloudflare Tunnel* (Cloudflare One), https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/ (Nov 18, 2026); *Create a tunnel (dashboard)*, https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/get-started/create-remote-tunnel/ (Jun 23, 2026). Lidas.
25. Cloudflare, *Get started* (Cloudflare One), https://developers.cloudflare.com/cloudflare-one/setup/ (Oct 12, 2026); *Publish a self-hosted application to the Internet*, https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/ (Dec 9, 2026); *One-time PIN login*, https://developers.cloudflare.com/cloudflare-one/integrations/identity-providers/one-time-pin/ (Dec 7, 2026); *Account limits*, https://developers.cloudflare.com/cloudflare-one/account-limits/ (Dec 9, 2026). Lidas.
26. Cloudflare, *DNS setups*, https://developers.cloudflare.com/dns/zone-setups/ (Aug 25, 2026); *Primary setup (Full)*, .../full-setup/ (Aug 14, 2026); *CNAME setup (Partial)*, .../partial-setup/ (Oct 15, 2026); *Encryption modes*, https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/ (Dec 15, 2026). Lidas.
27. Oracle, *Oracle Cloud Infrastructure Free Tier*, https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm ("Updated 2026-06-29"), e *Oracle Cloud Free Tier*, https://www.oracle.com/cloud/free/ (sem data). A página de perguntas frequentes da documentação (`freetier_topic-Frequently_Asked_Questions.htm`) respondeu "page not available"; a página de regiões de dados (https://www.oracle.com/cloud/data-regions.html) abriu em outra página e não foi lida. A página *Always Free Resources* foi relida e é a mesma de \[18].
28. Oracle, lista de preços pública usada pelo estimador de custos, https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/?currencyCode=USD, campo `lastUpdated` "2026-12-10T17:15:23Z". Peças B93113 (Compute - Standard - E4 - OCPU), B93114 (memória), B91961 (Block Volume, armazenamento) e B91962 (Block Volume, unidades de desempenho). A lista não traz região.
29. Google Cloud, *Recursos gratuitos do Google Cloud e opção de teste*, https://docs.cloud.google.com/free/docs/free-cloud-features, e *Cotas de alocação*, https://docs.cloud.google.com/compute/resource-usage. Lidas na versão em português do site, que traz aviso de tradução automática; sem data de atualização na página.
30. Google Cloud, preços: *Preços de VMs de uso geral*, https://cloud.google.com/products/compute/pricing/general-purpose (tabelas E2, com a região "Sao Paulo (southamerica-east1)" escolhida no seletor da própria página); *Preços de disco e imagem*, https://cloud.google.com/compute/disks-image-pricing (mesmo seletor, São Paulo); *Preço de rede*, https://cloud.google.com/vpc/network-pricing (endereço IP externo; **tabela exibida para Iowa, não conferida para São Paulo**). Lidas; sem data na página.
31. AWS, *Choosing a plan*, https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html; *Free Tier usage for Amazon EC2*, https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html; *Nível gratuito da AWS*, https://aws.amazon.com/pt/free/; *Perguntas frequentes sobre o nível gratuito*, https://aws.amazon.com/pt/free/free-tier-faqs/ (respostas recolhidas, lidas pelo texto da página). Lidas; sem data nas páginas.
32. Microsoft, *Azure for Students*, https://azure.microsoft.com/en-us/free/students/. Lida, incluindo as respostas recolhidas; sem data. O asterisco de "full-time university students*" não tem texto localizado.
33. Microsoft, API pública de preços de varejo do Azure, https://prices.azure.com/api/retail/prices, com filtros `armRegionName` = `brazilsouth`, Linux, `Consumption`, em dólar; *Basv2 size series*, https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/general-purpose/basv2-series, e *Easv5 size series*, https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/memory-optimized/easv5-series (vCPU e memória). Lidos.
34. **Fóruns, não documentação oficial.** Microsoft Tech Community, *SKU, quota and policy restrictions on Azure for Students and Free Subscriptions*, https://techcommunity.microsoft.com/discussions/microsoft-learn-for-educators/sku-quota-and-policy-restrictions-on-azure-for-students-and-free-subscriptions/4525160 (03/06/2026), e Microsoft Q&A, *Is it possible to request access for certain regions on my Azure for Students subscription?*, https://learn.microsoft.com/en-us/answers/questions/6020145/is-it-possible-to-request-access-for-certain-regio (29/09/2026), mais o resultado da busca da própria Microsoft Learn sobre o tema. Respostas de educadores e de um moderador voluntário; a Microsoft **não publica** o mecanismo exato.
35. GitHub, *GitHub Student Developer Pack*, https://education.github.com/pack. Lida; sem data na página.

## 9. Encontradas e não lidas, sem uso no argumento

**Consensus** (conta paga, sem aviso de limite): uma busca sobre quantização escalar e binária de vetores e recall devolveu 20 artigos. **Nenhum foi lido, e nenhum entra no argumento.** Candidatos, para a medição da A7: Martínez-Gil, *Benchmarking embedding compression as physical design for vector retrieval* (2026); Caspari et al., *CoRECT* (2026), sobre a avaliação de compressão de embeddings em escala; Ko et al., *Low-precision quantization for efficient nearest neighbor search* (2021, arXiv); Gao e Long, *RaBitQ* (2024). Buscas de preço e de legislação não são literatura científica; não usei o Consensus para elas.

**Busca web:** as páginas dos itens 1 a 8 acima, por leitura de página. Não houve busca por termos em mecanismo de busca.
