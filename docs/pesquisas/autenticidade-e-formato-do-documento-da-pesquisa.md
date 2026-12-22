---
tipo: pesquisa
titulo: "Autenticidade (RF27) e formato da procedência (RF26) do documento da pesquisa de preços, sem servidor no ar depois do campo"
status: in_progress
metodologia_tier: L2
source_diversity: 8
primary_source_ratio: 0.75
citation_density: 0.85
triangulation_coverage: 0.60
latency_min: 90
evidence_grades:
  primary_claim: A
  secondary_claim: C
autor: pilot+claude+researcher
criado: 2026-12-22
relacionado:
  - docs/tasks/backlog.md (C37)
  - docs/requisitos/README.md (RF26, RF27, RF28, RN08, RN21)
  - docs/pesquisas/fuso-da-data-da-pesquisa.md (D7)
  - code/pricing/candidates.py (link do portal)
tags: [research, autenticidade, assinatura-eletronica, carimbo-do-tempo, rf26, rf27, c37]
---

# Autenticidade e formato do documento da pesquisa de preços (RF26 e RF27)

> **Como ler.** `[n]` aponta para a referência n da seção 13. `[Inf.]` marca
> uma inferência minha, que nenhuma fonte afirma. A tabela da seção 5 diz o
> que foi lido inteiro, o que foi lido em trechos e o que ficou só no resumo.
>
> **A decisão é do Rafael**, e as duas escolhas, a do RF26 e a do RF27, tocam
> processo real. Esta nota recomenda, mas não decide.

---

## 1. Contexto

O C37 faz o sistema fechar a pesquisa de preços antes do teste de campo. A
servidora sai com um documento que vai, por inteiro, para um processo real
(RN08). Faltam três peças:

- **RF26**, o mapa de cotação: cada preço com a procedência resolvida até o
  registro de origem no PNCP. Preço cuja procedência não se resolve é recusado.
- **RF27**, a verificação de autenticidade: quem recebe o documento, inclusive
  o controle externo, confere se ele corresponde ao que foi registrado no
  sistema.
- **RN21**, a prática local: o relatório anexado traz um mecanismo de
  verificação de autenticidade. No banco de preços comercial em uso, esse
  mecanismo é um *link* de consulta, conforme a sessão de 06/12 registrada em
  `docs/requisitos/README.md`.

A **restrição dura** é que a verificação não pode depender do Mac do autor
ligado depois de janeiro, porque o sistema não fica no ar. Um *link* de
consulta como o do banco comercial está, portanto, fora. Duas outras
restrições vêm da política de dados: o orçamento sigiloso não sai do Mac, e
dado de processo real não vai para o repositório, que é público.

Pela D7, a data da pesquisa é a do encerramento e da assinatura do documento
[Caderno do MGI, ver a nota da D7]. Ou seja, **a assinatura é também o evento
que fixa a data que a RN07 usa**.

## 2. Pergunta central

Que combinação de mecanismos permite a quem recebe o documento da pesquisa
conferir a autoria, a integridade e a correspondência com o registro, sem
servidor do sistema no ar, dentro do que a norma admite para um município e
sem expor dado sigiloso? Em que formato cada preço deve trazer a sua
procedência?

## 3. Subperguntas

| # | Subpergunta | Escopo |
|---|---|---|
| 3.1 | O que a Lei 14.133, a Lei 14.063/2020, o Decreto 10.543/2020 e a MP 2.200-2/2001 dizem sobre documento eletrônico e assinatura, e o que vale para um município? | Planalto |
| 3.2 | Um PDF assinado pela servidora com a assinatura avançada do gov.br, conferido no VALIDAR do ITI, atende? | Páginas do ITI e do gov.br |
| 3.3 | O que cada alternativa técnica do RF27 prova e o que não prova: assinatura gov.br, resumo SHA-256, carimbo do tempo e registro público | ITI (DOC-ICP-11.01), OpenTimestamps, literatura |
| 3.4 | O que diz a literatura sobre integridade e autenticidade de documento eletrônico, carimbo do tempo e validade longa? | Consensus, três buscas |
| 3.5 | Como apresentar a procedência de cada preço (RF26) com o que é público e documentado? | Manuais do PNCP; Compras.gov.br |

## 4. Metodologia aplicada

- **Nível:** L2.
- **Ferramentas:**
  - Planalto e páginas do gov.br impressas em PDF pelo Chrome sem interface;
  - `pdftotext` sobre os PDFs;
  - Consensus, com três buscas de 20 resultados; uma delas foi feita na D7 e
    foi reaproveitada;
  - três buscas web, declaradas: as páginas do ITI sobre o VALIDAR, os
    documentos DOC-ICP do carimbo do tempo e os manuais do Painel de Preços.
    Toda afirmação da nota vem da fonte primária aberta depois da busca, e
    não do resumo da busca.
- **Subagentes:** nenhum.
- **Revisão adversarial:** não rodou. O revisor é o coordenador.

## 5. Fontes consultadas

| # | Fonte | Tipo | Leitura | O que contribui |
|---|---|---|---|---|
| 1 | Lei 14.063/2020 (Planalto) | primária | inteira até o art. 10; o resto não trata do tema | Níveis de assinatura (art. 4º); cada ente fixa o nível mínimo (art. 5º) |
| 2 | Decreto 10.543/2020 (Planalto) | primária | arts. 1º a 4º | Regulamenta a Lei 14.063 só para a administração federal |
| 3 | MP 2.200-2/2001 (Planalto) | primária | art. 10 | Documento eletrônico é documento; outro meio de prova de autoria e integridade vale se admitido (§ 2º) |
| 4 | Lei 14.133/2021, art. 12 (`TCC/papers/`) | primária | art. 12 inteiro; art. 176 | Atos preferencialmente digitais; assinatura ICP-Brasil "permitida" |
| 5 | ITI, "Assinatura eletrônica avançada", atualizada em 23/06/2025 | primária | inteira | Assinatura gov.br: conta prata ou ouro, certificado gratuito com validade de 1 ano |
| 6 | SGD, "Assinatura eletrônica" (etapas do serviço gov.br) | primária | inteira | Aceita PDF de até 100 MB; conferência no VALIDAR; o documento impresso não tem validade |
| 7 | ITI, termo de uso do VALIDAR | primária | inteira | Confere integridade e autoria de assinatura avançada gov.br e qualificada, mas não a veracidade do conteúdo |
| 8 | ITI, IN 17/2020, DOC-ICP-11.01 v1.1 (Rede de Carimbo do Tempo) | primária | inteira | Carimbo ICP-Brasil baseado nas RFC 3161 e 3628, com relógio auditado |
| 9 | OpenTimestamps, página oficial | primária | inteira | Carimbo ancorado no Bitcoin; calendários gratuitos; só o resumo sai da máquina |
| 10 | Manual de Integração do PNCP v2.6, "Consultar resultados de item" (`TCC/papers/`, da D7) | primária | página inteira | Endereço documentado do resultado do item; campos de identificação |
| 11 | Manual de Consulta do PNCP 2.0 (`TCC/papers/`, da D7) | primária | páginas da D7 | `numeroControlePNCP` e a sua máscara; `linkSistemaOrigem` |
| 12 | Haber e Stornetta, 1991, *Journal of Cryptology* | primária | trechos | Carimbar o resumo, e não o documento; carimbo que não se antedata |
| 13 | Gyurák, 2015, AARMS | primária | trechos | PAdES e validade longa: sem carimbo do tempo, a assinatura só se confere enquanto o certificado vale |
| 14 | Boudrez, 2007 (veículo: VERIFICAR) | primária | só resumo | Problemas de arquivo de documento assinado no médio e longo prazo |
| 15 | AGRMNT, 2026, Zenodo (pré-print) | secundária | só resumo | Desenho de evidência com RFC 3161, OpenTimestamps e verificador *offline* |
| 16 | `docs/requisitos/README.md` (levantamento de 06/09 e de 06/12) | primária do projeto | trechos | Prática local: procedência em 100% dos preços, endereço direto em 55,8% e 66,7%; *link* de consulta no banco comercial |

Ficou **sem ler**:

- o tutorial "Pesquisa de Preços Lite" do Compras.gov.br e o manual do Painel
  de Preços. O gov.br devolveu HTML no lugar do PDF;
- o DOC-ICP-11, a visão geral do carimbo, e o DOC-ICP-12. Os endereços
  achados deram 404;
- a tabela de preço de uma Autoridade de Carimbo do Tempo (ACT) credenciada.

## 6. Síntese

### 6.1 A norma (subpergunta 3.1)

**Documento eletrônico é documento.** "Consideram-se documentos públicos ou
particulares, para todos os fins legais, os documentos eletrônicos" (MP
2.200-2, art. 10) [3]. O § 2º do mesmo artigo admite "outro meio de
comprovação da autoria e integridade", inclusive certificado fora da
ICP-Brasil, "desde que admitido pelas partes como válido ou aceito pela pessoa
a quem for oposto o documento" [3].

**A Lei 14.133 prefere o digital e permite a ICP-Brasil, mas não a exige.**
Pelo art. 12, I, os documentos são "produzidos por escrito, com data e local
de sua realização e assinatura dos responsáveis". Pelo inciso VI, os atos são
"preferencialmente digitais, de forma a permitir que sejam produzidos,
comunicados, armazenados e validados por meio eletrônico". O § 2º diz que "é
permitida a identificação e assinatura digital [...] mediante certificado
digital emitido em âmbito da [...] ICP-Brasil" [4]. O verbo é "permitida", e
não "exigida" [Inf.].

**A Lei 14.063 cria três níveis e deixa a escolha ao ente.** São a assinatura
simples, a avançada e a qualificada; esta última usa certificado ICP-Brasil
(art. 4º) [1]. Quem fixa "o nível mínimo exigido para a assinatura eletrônica
em documentos e em interações com o ente público" é um "ato do titular do
Poder [...] de cada ente federativo" (art. 5º) [1]. No caso de Prainha, isso
seria um ato do Prefeito. Pelo § 1º, II, a assinatura avançada "poderá ser
admitida". Pelo § 1º, III, a qualificada é admitida em qualquer interação [1].
A qualificada só é obrigatória em casos que não incluem a pesquisa de preços:
chefes de Poder, notas fiscais e imóveis (art. 5º, § 2º) [1]. O § 4º manda o
ente informar em seu sítio os requisitos para reconhecer a assinatura
avançada [1].

**O Decreto 10.543/2020 não alcança o município.** Ele regulamenta o art. 5º
"na administração pública federal". O art. 2º, parágrafo único, VI, "c",
exclui expressamente as interações sem participação federal que envolvam
"outros entes federativos" [2]. Ele serve, no máximo, como referência do que o
governo federal considera adequado. No art. 4º, II, ele admite a avançada para
"o envio de documentos digitais [...] em atendimento a procedimentos
administrativos" [2].

**Conclusão normativa.** A lei permite o PDF assinado pela servidora com a
assinatura avançada do gov.br, e o decreto federal a usaria para um caso
análogo. Para Prainha, porém, a aceitação **depende de um ato municipal que
não conheço**, ou, na falta dele, da aceitação de quem recebe o documento
(MP 2.200-2, art. 10, § 2º). Por isso a pergunta vai à servidora (seção 11).
A pergunta não é técnica.

### 6.2 Assinatura gov.br e VALIDAR (subpergunta 3.2)

O que a fonte oficial diz:

- a assinatura avançada do gov.br exige conta **prata ou ouro**;
- o certificado é emitido automaticamente e de graça, fica guardado na
  infraestrutura do ITI e **vale 1 ano** [5];
- o serviço assina PDF de até 100 MB e manda conferir a assinatura em
  `validar.iti.gov.br` ou no aplicativo VALIDAR;
- a fonte avisa: "não utilize a função de imprimir o arquivo para salvar [...]
  o documento impresso não possui validade" [6];
- o VALIDAR confere "o status de uma assinatura eletrônica [...] quanto à
  integridade e autoria", inclusive "a assinatura avançada produzida no âmbito
  do portal GOV.BR", mas "não sendo possível conferir a veracidade do conteúdo
  dos documentos submetidos" [7].

**O que isso significa para o RF27:**

- **Prova** que a servidora assinou aquele arquivo e que nenhum byte mudou
  depois.
- **Não depende do Mac:** a conferência é do ITI.
- **Não prova** que o conteúdo corresponde ao que o sistema registrou: o
  VALIDAR diz isso expressamente [7].
- **A data é a lacuna.** A literatura ensina que, sem carimbo do tempo, a
  assinatura só se confere com segurança enquanto o certificado vale; depois,
  é preciso provar a data em que se assinou [13]. Não achei na fonte oficial
  se a assinatura gov.br embute um carimbo do tempo nem como o VALIDAR trata
  um certificado gov.br vencido. Isso fica **VERIFICAR**, e o teste é
  empírico: assinar um PDF de teste e passá-lo no VALIDAR, que mostra o
  relatório da assinatura.

### 6.3 O que cada alternativa prova (subpergunta 3.3)

| Alternativa | Integridade | Autoria | Data | Correspondência com o registro do sistema | Depende do Mac depois? | Custo |
|---|---|---|---|---|---|---|
| **(a)** Assinatura gov.br da servidora no PDF | Sim, do arquivo [7] | Sim, da servidora [5, 7] | Só o horário declarado na assinatura; carimbo não verificado (VERIFICAR) | **Não** [7] | Não | Zero; precisa de conta prata ou ouro |
| **(b)** SHA-256 dos dados canônicos impresso no documento | Sim, dos **dados**, para quem os tem | Não | Não | **Sim**, se a forma canônica estiver publicada e os dados forem entregues | Não para recalcular; sim para obter os dados se não forem anexados | Desenvolvimento: forma canônica e exportação |
| **(c1)** OpenTimestamps | Sim, do resumo | Não | **Sim**: o resumo existia antes do bloco [9, 12] | Só junto com (b) | Não: a prova `.ots` e a cadeia pública bastam [9] | Zero; calendários gratuitos [9] |
| **(c2)** Carimbo do tempo ICP-Brasil | Sim, do resumo | Não; prova a ACT, não o signatário | Sim, com relógio auditado [8] | Só junto com (b) | Não | Pago por carimbo; preço não levantado |
| **(d)** Resumo publicado num registro público | Sim, do resumo | Só de quem publica | Data da publicação | Só junto com (b) | Não | Depende do registro |

Três observações que a tabela não mostra:

1. **(b) só prova algo se quem confere tiver os dados.** O resumo impresso no
   PDF não se confere a partir do próprio PDF. É preciso a mesma entrada
   canônica. Isso pede uma de duas coisas: os dados vão como **anexo
   embutido** no próprio PDF assinado, por exemplo um JSON, e a assinatura
   cobre os dois; ou o sistema documenta a forma canônica e guarda o
   arquivo. O primeiro caminho vale sem o Mac. O segundo não vale [Inf.].
2. **(c) e (d) publicam um resumo, e o orçamento sigiloso entra na conta.**
   Um resumo não revela os dados. Mas se o documento tiver o valor estimado
   sigiloso e quase tudo o mais for conhecido, um atacante poderia testar
   valores até bater o resumo [Inf.]. A defesa padrão é um **sal aleatório**:
   ele entra no resumo e fica só no documento entregue. O sal não vai para
   registro público nem sai do Mac por outro caminho [Inf.].
3. **(d) no repositório do TCC está vetado.** O repositório é público e não
   recebe dado de processo real. O OpenTimestamps já é um registro público em
   que só o resumo sai, e dispensa criar outro [9].

### 6.4 Literatura (subpergunta 3.4)

**Não achei estudo sobre documento de compra pública municipal.** O que existe
cobre o mecanismo, e não o caso:

- **Carimbar o resumo é a solução clássica.** "Time-stamp the data, not the
  medium", com funções de resumo processadas "in lieu of the actual
  documents" [12]. É a base do (c).
- **Assinatura sem prova de data envelhece.** Sem provar a data da
  assinatura, ela "will only be valid, if the certificate is valid too". O
  PAdES acrescenta ao PDF os dados de validação e um carimbo do tempo [13]. É
  o argumento para não depender só do (a), dado o certificado gov.br de um ano
  [5].
- **Arquivo de documento assinado é problema próprio**, de médio e longo
  prazo [14]. Li só o resumo.
- **Desenhos recentes de evidência sem confiar no emissor** combinam RFC 3161,
  OpenTimestamps e verificador *offline* [15]. É pré-print, sem revisão por
  pares; li só o resumo.

**Grau de evidência da literatura: C** para o caso do projeto. Os mecanismos
são consolidados, mas nenhuma fonte avalia o uso por uma prefeitura.

### 6.5 Procedência de cada preço (RF26, subpergunta 3.5)

**O que o PNCP documenta.** Basta um registro público e permanente para
identificar um preço até o resultado do item:

- o **Número de Controle PNCP da contratação**, de máscara
  `99999999999999-1-999999/9999`: CNPJ do órgão, marcador, sequencial e ano
  [11];
- o **número do item**;
- o **sequencial do resultado**.

O endereço documentado do resultado é
`/v1/orgaos/{cnpj}/compras/{ano}/{sequencial}/itens/{numeroItem}/resultados`
[10].

**O endereço legível por pessoa não está documentado.** O sistema já gera
`https://pncp.gov.br/app/editais/{cnpj}/{ano}/{sequencial}`
(`code/pricing/candidates.py`). Esse endereço funciona, mas não encontrei
manual que o garanta [Inf.].

**A prática local.** Todo preço dos processos analisados tem fonte declarada:
órgão, data, modalidade e identificação da contratação. Só 55,8% e 66,7% dos
preços trazem o endereço direto do registro. O resto obriga a buscar à mão
[16]. É esse custo que o RF26 ataca.

**Os bancos comerciais e o Painel de Preços não foram conferidos** na fonte
primária, porque os manuais não abriram (seção 5). Fica como lacuna. Por isso
a proposta abaixo se apoia no que o PNCP documenta, e não em imitar um
produto.

## 7. Afirmações trianguladas

| Afirmação | Fontes | Status | Grau |
|---|---|---|---|
| O município fixa o próprio nível mínimo de assinatura | [1], art. 5º; [2], art. 2º, parágrafo único, VI, "c" | triangulada | A |
| A Lei 14.133 permite, mas não exige, a assinatura ICP-Brasil | [4]; [3], art. 10, § 2º | parcial: leitura do verbo | B |
| O VALIDAR confere a assinatura avançada gov.br, mas não o conteúdo | [7], [6] | triangulada (duas páginas oficiais) | A |
| O certificado gov.br vale 1 ano | [5] | única, oficial | B |
| Sem carimbo do tempo, a validação longa fica frágil | [13], [12]; a [14] só no resumo | parcial | C |
| O OpenTimestamps se confere sem servidor do emissor | [9] | única, documentação do projeto | C |

## 8. Alternativas consideradas

| Alternativa | Por que não sozinha |
|---|---|
| (a) só a assinatura gov.br | Não prova a correspondência com o registro [7]. A data depende do certificado de 1 ano [5, 13]. Pode não ser o nível que Prainha aceita [1] |
| (b) só o SHA-256 impresso | Não prova a autoria. Sem os dados anexados, ninguém recalcula |
| (c2) carimbo ICP-Brasil no lugar do (c1) | Tem mais peso jurídico, mas é pago e exige contrato com uma ACT. Para o teste de campo, o (c1) cobre a data sem custo; a (c2) fica como evolução |
| (d) registro público próprio | Duplica o (c1). No repositório do TCC está vetado |
| *Link* de consulta, como no banco comercial | Exige o servidor no ar, o que viola a restrição dura |

## 9. Limitações conhecidas

- **O ato municipal de Prainha sobre o nível de assinatura não foi achado.** A
  Lei 14.063, art. 5º, § 4º, manda publicá-lo no sítio do ente. Não procurei
  no sítio da prefeitura.
- **Comportamento da assinatura gov.br no tempo:** não sei se embute carimbo
  do tempo nem como o VALIDAR trata um certificado vencido. Pede teste
  empírico.
- **Bancos comerciais e Painel de Preços** não foram conferidos (seção 5).
- **Preço e contratação de ACT ICP-Brasil** não foram levantados.
- **A interação com a D7 não está resolvida.** O Caderno ancora a data da
  pesquisa no encerramento e na assinatura. A prática observada conta a
  validade a partir do **início** da pesquisa [16]. As duas leituras dão
  janelas diferentes, e isso vai para o Rafael junto com a D7.

## 10. Recomendação

**Para o RF27: (a) + (b) com os dados anexados + (c1).** Nessa ordem de
importância:

1. **O sistema gera o PDF** com um bloco de verificação:
   - o resumo SHA-256 da forma canônica dos dados da pesquisa;
   - o nome e a versão da forma canônica;
   - os dados canônicos como **arquivo embutido no PDF**.
2. **A servidora assina o PDF no gov.br.** Isso dá a autoria e a integridade
   do arquivo inteiro, anexo incluído, e se confere no VALIDAR sem o Mac
   [5, 7].
3. **O sistema carimba o resumo no OpenTimestamps** e guarda a prova `.ots`,
   que acompanha o documento. Isso dá a data, independente do certificado de
   um ano [9, 13]. Só o resumo sai do Mac, com sal se houver valor sigiloso
   (6.3).

**Motivo.** É a única combinação em que nenhuma das três perguntas depende do
Mac depois de janeiro:

- **quem assinou** vem do gov.br e do ITI;
- **o documento corresponde ao registro** porque os dados vão no próprio PDF,
  e quem quiser pode recalcular o resumo;
- **quando** vem do Bitcoin, por meio do OpenTimestamps.

Custo em dinheiro zero. O custo de desenvolvimento são a forma canônica, o PDF
com anexo e a chamada ao OpenTimestamps. A chamada ao OpenTimestamps usa
biblioteca nova, o que pede o ok do Rafael.

**Versão mínima, se o prazo apertar:** só (a) + (b), com os dados anexados. A
data fica com a da assinatura, e o (c1) entra depois. Mesmo atrasado, ele
prova existência anterior à data em que for feito.

**Para o RF26.** Cada preço do mapa traz:

| Campo | Fonte |
|---|---|
| Órgão contratante, CNPJ e unidade | PNCP |
| Número de Controle PNCP da contratação | [11] |
| Número do item e sequencial do resultado | [10] |
| Data do resultado (`dataResultado`) | [10] |
| Modalidade | PNCP |
| Descrição do item no registro de origem, unidade e valor unitário homologado | PNCP |
| Endereço do registro (o do portal; e o da API como prova técnica) | `candidates.py` [Inf.]; [10] |
| Data e hora da consulta ao PNCP | Hora legal do Pará, no formato da D7 |

O sistema **recusa** o preço que não tenha os três identificadores: Número de
Controle, item e sequencial do resultado. Essa regra é a tradução direta do
"resolvida até o registro de origem" do RF26.

**O que faria a recomendação mudar:**

- **Prainha exigir assinatura qualificada (ICP-Brasil)**, por ato municipal ou
  por prática do controle. Então (a) vira o certificado ICP da servidora, se
  ela tiver um, e o resto fica igual.
- **O processo ser em papel.** O documento impresso não tem validade como
  assinado [6]. A verificação passaria a ser só o resumo impresso. Então o QR
  code ou o resumo no rodapé ganham peso, e os dados precisam ir por outro
  meio.
- **O teste no VALIDAR mostrar que a assinatura gov.br já traz carimbo do tempo
  confiável.** Então o (c1) vira opcional.
- **Um banco comercial ou o Painel de Preços adotarem campo de procedência que
  o controle externo já espera.** Então o RF26 se alinha a ele.

## 11. Perguntas que só a servidora responde

1. O processo de compras da prefeitura é eletrônico ou em papel? Se for
   eletrônico, em que sistema?
2. A prefeitura aceita, no processo, PDF assinado com a assinatura do gov.br?
   Existe decreto ou portaria municipal sobre o nível de assinatura
   eletrônica? Isso vem da Lei 14.063, art. 5º.
3. A conta gov.br dela é prata ou ouro? Ela já assinou documento por lá?
4. Como o relatório do banco de preços vai hoje para o processo: impresso,
   como PDF, ou com o *link* de consulta? Alguém do controle interno ou do
   Tribunal de Contas dos Municípios do Pará (TCM-PA) já conferiu esse *link*?
   Isso complementa a pergunta de 24/12 sobre o documento sem o certificado do
   banco.
5. Ela conta a validade de 12 meses a partir do dia em que buscou o preço ou do
   dia em que fechou a pesquisa? Essa liga com a D7.

## 12. Registro da revisão adversarial

Não se aplica. A revisão desta nota fica com o coordenador.

## 13. Referências

Os PDFs estão em `TCC/papers/`, que não é versionado.

1. Brasil. [Lei nº 14.063, de 23 de setembro de 2020](https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2020/lei/l14063.htm). Dispõe sobre o uso de assinaturas eletrônicas em interações com entes públicos. PDF: `brasil-2020-lei-14063-assinaturas-eletronicas.pdf`.
2. Brasil. [Decreto nº 10.543, de 13 de novembro de 2020](https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2020/decreto/D10543.htm). Assinaturas eletrônicas na administração pública federal. PDF: `brasil-2020-decreto-10543-assinaturas-eletronicas.pdf`.
3. Brasil. [Medida Provisória nº 2.200-2, de 24 de agosto de 2001](https://www.planalto.gov.br/ccivil_03/mpv/antigas_2001/2200-2.htm). Institui a ICP-Brasil. PDF: `brasil-2001-mp-2200-2-icp-brasil.pdf`.
4. Brasil. Lei nº 14.133, de 1º de abril de 2021. Art. 12. PDF: `brasil-2021-lei-14133.pdf`.
5. ITI. [Assinatura eletrônica avançada](https://www.gov.br/iti/pt-br/assuntos/assinatura-eletronica-avancada). Publicada em 04/03/2024, atualizada em 23/06/2025, consultada em 22/12/2026. PDF: `iti-2025-assinatura-eletronica-avancada-govbr.pdf`.
6. SGD/MGI. [Assinatura Eletrônica](https://www.gov.br/governodigital/pt-br/identidade/assinatura-eletronica). Consultada em 22/12/2026. PDF: `sgd-2026-assinatura-eletronica-govbr-etapas.pdf`.
7. ITI. [Termo de uso e política de privacidade do VALIDAR](https://www.gov.br/iti/pt-br/termo-de-uso-e-politica-de-privacidade-validar). Consultado em 22/12/2026. PDF: `iti-2026-validar-termo-de-uso.pdf`.
8. ITI. [Instrução Normativa ITI nº 17, de 18 de novembro de 2020; DOC-ICP-11.01, v1.1](https://www.gov.br/iti/pt-br/assuntos/legislacao/instrucoes-normativas/IN2020_17_DOCICP11.01_compilada.pdf). Redação da IN ITI nº 19/2021. PDF: `iti-2021-doc-icp-11-01-rede-de-carimbo-do-tempo.pdf`.
9. OpenTimestamps. [Página oficial](https://opentimestamps.org/). Consultada em 22/12/2026. PDF não guardado: é página de projeto e muda.
10. Brasil. MGI. [Manual de Integração do PNCP v. 2.6, "Consultar resultados de item de uma contratação"](https://pncp.gov.br/manual/pt-br/latest/contratacao/consultar_resultados_de_item_de_uma_contratacao.html). PDF: `mgi-2026-manual-integracao-pncp-resultados-de-item.pdf`.
11. Brasil. MGI. [Manual de Consulta do PNCP 2.0](https://pncp.gov.br/manual-consulta/pt-br/latest/index.html), seções 7.1 e 9.4. PDF da seção 9.4: `mgi-2026-manual-consulta-pncp-contratacoes-por-publicacao.pdf`.
12. Haber, S.; Stornetta, W. S. [How to time-stamp a digital document](https://doi.org/10.1007/BF00196791). *Journal of Cryptology*, 1991. DOI 10.1007/BF00196791. Lidos trechos. **VERIFICAR** o volume e as páginas.
13. Gyurák, G. [Long-Term Storage of Digitally Signed Documents](https://doi.org/10.32565/aarms.2015.2.2). *AARMS*, v. 14, n. 2, 2015. DOI 10.32565/aarms.2015.2.2. Lidos trechos. **VERIFICAR** as páginas.
14. Boudrez, F. [Digital signatures and electronic records](https://doi.org/10.1007/s10502-007-9058-2). 2007. DOI 10.1007/s10502-007-9058-2. O Consensus dá o veículo como *Archives and Museum Informatics*. Só resumo; paga, vai para a lista da CAPES. **VERIFICAR** o veículo, o volume e as páginas.
15. AGRMNT LLC. [Verifiable Evidence for Electronic Signatures](https://doi.org/10.5281/zenodo.23863000). Zenodo, 2026. Pré-print, só resumo.
16. `docs/requisitos/README.md`: tabela de conformidade dos processos analisados e quadro de rastreabilidade de RF27 e RF28 com RN07 e RN21.

---

## Registro de versões

| Data | Versão | Mudança | Autor |
|---|---|---|---|
| 2026-12-22 | 0.1 | Versão inicial. | pilot+claude+researcher |
