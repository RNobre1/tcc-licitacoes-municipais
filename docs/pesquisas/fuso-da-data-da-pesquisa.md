---
tipo: pesquisa
titulo: "Fuso de referência da data de uma pesquisa de preços (D7): em que hora legal se lê o início, o encerramento e a janela de 12 meses"
status: in_progress
metodologia_tier: L2
source_diversity: 7
primary_source_ratio: 0.80
citation_density: 0.90
triangulation_coverage: 0.70
latency_min: 75
evidence_grades:
  primary_claim: A
  secondary_claim: B
autor: pilot+claude+researcher
criado: 2026-12-22
relacionado:
  - docs/tasks/backlog.md (D7, C37)
  - docs/requisitos/README.md (RF28, RN07, RN08)
  - code/config/settings.py (TIME_ZONE = "UTC", USE_TZ = True)
  - code/ingestion/management/commands/fetch_pncp.py (PNCP_TIMEZONE)
  - docs/pesquisas/mad-zero-no-criterio-de-discrepante.md
tags: [research, auditoria, fuso-horario, pncp, rf28, d7]
---

# Fuso de referência da data de uma pesquisa de preços (D7)

> **Como ler.** `[n]` aponta para a referência n da seção 13. `[Inf.]` marca
> uma inferência minha, que nenhuma fonte afirma. `[Med.]` marca uma medição
> feita para esta nota, com o procedimento descrito. Quando uma fonte foi lida
> só em trechos ou só no resumo, isso está dito na tabela da seção 5.
>
> **A decisão é do Rafael.** Esta nota apresenta alternativas e uma
> recomendação, mas não decide.

---

## 1. Contexto

O RF28 registra o início e o encerramento de cada pesquisa de preços. O início
não muda, e alterar um preço depois do encerramento move o encerramento para a
data da alteração. O sistema guarda instantes em UTC (`USE_TZ = True`,
`TIME_ZONE = "UTC"`). Duas regras, porém, dependem da **data civil** e não do
instante:

- a **RN07**, segundo a qual um preço só vale se estiver nos doze meses
  anteriores à data da pesquisa (Lei 14.133/2021, art. 23, § 1º, II);
- a **RN08**, que exige reproduzir a pesquisa como ela era na data em que foi
  realizada.

Um mesmo instante cai em datas diferentes conforme o fuso em que é lido. Uma
pesquisa encerrada às 22h de 30/12 em Prainha-PA é 31/12 em UTC. O backlog
registrou isso como a decisão D7, que é relevante porque afeta a trilha de
auditoria. A D7 bloqueia as datas do RF28, a última parte da C37 antes do
teste de campo.

Decidir errado custa pouco agora e caro depois. Uma data gravada no documento
assinado e juntada a um processo real não se corrige sem retificação.

## 2. Pergunta central

Dado que o sistema guarda instantes em UTC, em que fuso a data da pesquisa
(início, encerramento e âncora da janela de 12 meses) deve ser lida e exibida
para ser fiel à norma e ao órgão, e a que custo de manutenção caso o horário de
verão volte?

## 3. Subperguntas

| # | Subpergunta | Escopo da busca |
|---|---|---|
| 3.1 | Qual é a hora legal no Pará hoje, e há horário de verão? | Planalto: Decreto 2.784/1913 compilado, Leis 11.662/2008 e 12.876/2013, Decretos 6.558/2008 e 9.772/2019, Decreto-Lei 4.295/1942 |
| 3.2 | A Lei 14.133, a IN SEGES/ME 65/2021 ou o PNCP fixam hora ou fuso para as datas do processo? | Textos já guardados em `TCC/papers/`; Caderno de Logística de pesquisa de preços; manuais do PNCP |
| 3.3 | Em que fuso a API pública do PNCP entrega as datas? O carimbo traz deslocamento? | Manual de Consulta do PNCP 2.0, Manual de Integração v. 2.6, chamada real à API em 22/12/2026 |
| 3.4 | Há literatura sobre data e hora em trilha de auditoria (ISO 8601 com deslocamento, fuso local contra UTC)? | Consensus (obrigatório), três buscas |

## 4. Metodologia aplicada

- **Nível:** L2. É pergunta de norma, com uma parte empírica pequena.
- **Ferramentas:**
  - Planalto e os manuais do PNCP, impressos em PDF pelo Chrome sem interface,
    porque o servidor do Planalto recusa o `curl`;
  - `pdftotext` sobre os PDFs já guardados;
  - Consensus, com três buscas de 20 resultados e leitura de trechos;
  - duas buscas web, declaradas: uma para achar a URL do Decreto 2.784/1913
    compilado e outra para achar o manual de consulta do PNCP. Nenhuma
    afirmação da nota vem só da busca web;
  - chamadas à API pública de consulta do PNCP, para ver o formato do carimbo;
  - `zoneinfo` do Python, para o histórico das zonas IANA.
- **Subagentes:** nenhum.
- **Revisão adversarial:** não rodou. O revisor é o coordenador.

## 5. Fontes consultadas

| # | Fonte | Tipo | Leitura | O que contribui |
|---|---|---|---|---|
| 1 | Decreto 2.784/1913, texto compilado (Planalto) | primária | inteira | Os fusos legais. O Pará está no segundo fuso, Greenwich −3 |
| 2 | Lei 12.876/2013 (Planalto) | primária | inteira | Redação vigente do art. 2º do Decreto 2.784, com o Pará listado no segundo fuso |
| 3 | Lei 11.662/2008 (Planalto) | primária | inteira | Passou o oeste do Pará de −4 para −3. Foi revogada pela 12.876, que manteve o Pará em −3 |
| 4 | Decreto 9.772/2019 (Planalto) | primária | inteira | Encerra a hora de verão no território nacional |
| 5 | Decreto 6.558/2008, com redações até 2013 (Planalto) | primária | inteira | Lista dos estados com hora de verão até 2019. O Pará nunca constou |
| 6 | Decreto-Lei 4.295/1942 (Planalto) | primária | art. 1º | A hora de verão se institui por decreto (art. 1º, I, "b", e § 2º) |
| 7 | Decreto 10.546/1913, regulamento da hora legal (Planalto) | primária | inteira | Fusos originais e o Observatório Nacional como gerador da hora legal (redação do Decreto 4.264/2002). Revogado em 1991 |
| 8 | Lei 14.133/2021 (`TCC/papers/`) | primária | busca por "hora", "data e hora", "Brasília" e "prazo" | Art. 23, § 1º, II e III; art. 183 |
| 9 | IN SEGES/ME 65/2021 (`TCC/papers/`) | primária | busca pelos mesmos termos | Art. 3º e art. 5º, III |
| 10 | Caderno de Logística – Pesquisa de Preços, v. 1.0, MGI, 2024 (`TCC/papers/`) | primária (orientação oficial) | inteira em leitura anterior; trechos relidos | A data da pesquisa é a do **encerramento e assinatura** do documento |
| 11 | Manual de Consulta do PNCP 2.0, página "Consultar contratações por data de publicação" | primária | página inteira | Campos de data e o tipo Data/Hora; só as datas de proposta dizem "horário de Brasília" |
| 12 | Manual de Integração do PNCP v. 2.6, página "Consultar resultados de item de uma contratação" | primária | página inteira | `dataResultado` é só data; o campo de cotação em moeda estrangeira usa "timestamp without zone" com um campo de fuso à parte |
| 13 | API de consulta do PNCP, chamadas de 22/12/2026 | primária (medição) | — | Formato real do carimbo e distribuição das horas |
| 14 | Clarke et al., 2014, IEEE JBHI | primária | trechos | Carimbo com hora local e deslocamento UTC; erros de horário de verão em dados guardados |
| 15 | Nordvik e Axelsson, 2022, FSI: Digital Investigation | primária | trechos | Carimbo sem deslocamento leva a interpretação errada em perícia |
| 16 | Paula et al., 2022, Planejamento e Políticas Públicas | primária | trechos | O fim do horário de verão em 2019 e os aparelhos que mudaram a hora sozinhos no Enem 2019 |
| 17 | Tiwari et al., 2025, MSR | primária | só resumo | Fuso horário é a maior causa de defeitos de data e hora em 151 bugs de projetos Python |
| 18 | Sharma e Bormann, 2024, RFC 9557 | primária | só resumo | Extensão do RFC 3339 que leva o nome do fuso junto ao deslocamento |

## 6. Síntese

### 6.1 Hora legal no Pará (subpergunta 3.1)

**O briefing cita o Decreto 10.546/2020, mas ele não trata de fuso.** É um
decreto de remanejamento de cargos do Ministério da Economia, já revogado pelo
Decreto 11.344/2023. O número 10.546 que trata da hora legal é de **1913**: o
regulamento da Lei 2.784/1913, revogado pelo Decreto de 15/02/1991 [7]. A
norma vigente dos fusos é o **Decreto (com força de lei) 2.784, de 18 de junho
de 1913**, com a redação da Lei 12.876/2013 [1, 2].

**O Pará inteiro está no segundo fuso, "hora de Greenwich menos três horas".**
É a redação do art. 2º, "b", dada pela Lei 12.876/2013, que lista o Pará e o
Amapá nominalmente [1, 2]. Até 2008, a parte do Pará a oeste da linha
Jari–Xingu ficava no terceiro fuso, −4. A Lei 11.662/2008 a passou para −3 [3].
A Lei 12.876/2013 revogou a 11.662, mas manteve o Pará no segundo fuso [2].

**Não há horário de verão.** O Decreto 9.772/2019 encerrou a hora de verão em
todo o território nacional [4]. Mesmo antes dele, o Pará não constava da lista
do Decreto 6.558/2008 em nenhuma das suas redações [5]. Se a hora de verão
voltar, ela vem por **decreto**, com base no Decreto-Lei 4.295/1942 (art. 1º,
I, "b", e § 2º) [6], e o decreto escolhe os estados.

**As zonas IANA concordam com isso** [Med.]. Pelo histórico calculado com o
`zoneinfo` do Python:

| Zona | Deslocamento atual | Última mudança |
|---|---|---|
| `America/Belem` | −3 | Fev/1988, último horário de verão |
| `America/Santarem` | −3 | Jun/2008, a Lei 11.662 |
| `America/Sao_Paulo` | −3 | Fev/2019, último horário de verão |

`America/Santarem` é a zona IANA do **oeste do Pará** e cobre Santarém e, pela
posição, Prainha [Inf.]. Prainha fica a oeste da foz do Jari e do Xingu, na
antiga área de −4. A pertença exata do município à zona não foi conferida
numa fonte oficial.

**Consequência prática.** Hoje, Prainha, Santarém, Belém e Brasília marcam a
mesma hora, UTC−3. As quatro alternativas da seção 8 só divergem em dois
casos: se a hora de verão voltar para uma parte do país, ou para datas
anteriores a 2008.

### 6.2 O que a norma de compras diz sobre hora e fuso (subpergunta 3.2)

**Nenhuma das três normas fixa fuso.** Nem a Lei 14.133/2021, nem a IN 65/2021,
nem o Caderno de pesquisa de preços falam em "horário de Brasília" ou em fuso
nas passagens sobre pesquisa de preços e prazos [8, 9, 10]. O que elas
exigem:

- **Data e hora de acesso** para preço tirado de mídia, tabela ou sítio
  eletrônico: Lei 14.133, art. 23, § 1º, III, e § 2º, II [8]; IN 65, art. 5º,
  III [9]; Caderno, item 7.3 do checklist [10]. A norma pede a hora, mas não
  diz em que fuso.
- **Janela de um ano anterior à data da pesquisa de preços** para contratações
  similares: Lei 14.133, art. 23, § 1º, II [8]; IN 65, art. 5º, II [9].
- **O que é a data da pesquisa.** Diz o Caderno: "Entende-se por data da
  pesquisa de preços a data de encerramento da pesquisa e assinatura do
  documento" [10]. É o dado mais importante desta nota para o RF28: **a âncora
  da janela da RN07 é a data do encerramento**, que é uma data civil, a do dia
  em que o agente assina.
- **Prazos.** O art. 183 conta prazos em dias e, nos dias úteis, só os dias com
  expediente "no órgão ou entidade competente". Prorroga o prazo se o
  expediente "for encerrado antes da hora normal" [8]. O critério é o
  expediente do órgão, e portanto a hora local dele [Inf.]. O art. 183 não
  trata da pesquisa de preços.

**O PNCP fala em horário de Brasília só para as propostas.** O manual de
consulta diz "horário de Brasília" apenas em `dataAberturaProposta` e
`dataEncerramentoProposta` [11]. A regulamentação do PNCP em si, as portarias
da SEGES e o decreto que institui o portal, **não foi lida**. Fica como lacuna
na seção 9.

### 6.3 Fuso das datas na API do PNCP (subpergunta 3.3)

**O carimbo vem sem deslocamento.** Na chamada de 22/12/2026, o formato dos
campos foi este [Med.]:

| Campos | Formato |
|---|---|
| `dataInclusao`, `dataPublicacaoPncp`, `dataAtualizacao`, `dataAtualizacaoGlobal`, `dataAberturaProposta`, `dataEncerramentoProposta` | `AAAA-MM-DDTHH:MM:SS`, sem `Z` e sem `±hh:mm` |

O manual chama esses campos só de "Data/Hora" [11]. No resultado do item,
`dataResultado` é **só data** e `dataInclusao` é "Data e Hora" [12].

**O PNCP sabe representar fuso, e escolheu não fazê-lo nesses campos.** O
campo de cotação em moeda estrangeira é descrito como "timestamp without
zone", acompanhado de um campo próprio, `timezoneCotacaoMoedaEstrangeira`, no
formato `UTC±hhmm` [12]. Os outros campos de data não têm esse par.

**O fuso implícito é, muito provavelmente, o de Brasília** [Med.] [Inf.]. O
manual não diz isso para os campos de publicação, inclusão e atualização. A
medição sustenta a inferência:

1. Às 19:00 UTC de 22/12, que são 16:00 em Brasília, o carimbo de atualização
   mais recente do dia, entre 3.546 registros da modalidade 8, era 14:51. Se o
   carimbo fosse UTC, o portal teria ficado quatro horas sem atualizar no meio
   de uma tarde útil. Se fosse hora de Brasília, o atraso seria de uma hora,
   compatível com a defasagem da indexação.
2. Numa amostra de 250 publicações de 16/12/2026, as horas foram todas de 02h
   a 16h, com nada entre 17h e 23h. Lidas como hora de Brasília, cabem no
   expediente. Lidas como UTC, seriam publicações a partir das 23h da véspera
   e nada depois das 13h, o que não é plausível.

O código já assume isso: `fetch_pncp.py` declara `PNCP_TIMEZONE =
ZoneInfo("America/Sao_Paulo")`. **Fica registrado que é inferência, e não
contrato documentado do portal.**

**Consequência.** Interpretar o carimbo do PNCP é um fato separado da D7. O
carimbo do PNCP é hora de Brasília sem deslocamento e vem de órgãos do país
inteiro. A data da pesquisa do sistema é a data civil do órgão que pesquisa.
As duas coisas precisam de constantes distintas e não devem ser fundidas.

### 6.4 Literatura sobre data e hora em trilha de auditoria (subpergunta 3.4)

**Não achei nada sobre a pergunta exata**, o fuso de referência da data em
documento de compra pública ou em processo administrativo. Foram três buscas
no Consensus, de 20 resultados cada. O que existe é adjacente e converge em
três pontos:

1. **Guardar o instante e registrar a hora local com o deslocamento.** Clarke
   et al. propõem que o carimbo leve a hora local e o deslocamento em relação a
   UTC, sobre uma base de tempo contínua [14]. Também relatam erros quando
   dados guardados atravessaram uma mudança de horário de verão: a regra
   corrente foi aplicada a carimbos anteriores à mudança [14].
2. **Carimbo sem deslocamento é ambíguo para quem o lê depois.** Na perícia de
   sistemas de arquivos, quando o campo de deslocamento não é usado, o
   investigador "não pode presumir nada" sobre o fuso do carimbo [15]. É o
   caso dos campos do PNCP.
3. **No Brasil, a mudança de regra por decreto já quebrou relógios.** Em 2019,
   o Decreto 9.772 extinguiu o horário de verão, mas aparelhos ainda
   programados pelo Decreto 9.242/2017 adiantaram a hora sozinhos no primeiro
   dia do Enem 2019. Segundo os fabricantes citados no artigo, foi porque a
   base IANA dos aparelhos não estava atualizada [16]. É o risco de depender da
   base de fusos do sistema operacional quando a regra muda por decreto.

Tiwari et al. classificam 151 defeitos de data e hora em projetos Python. Os
erros de fuso são a maior causa [17], mas li só o resumo. A RFC 9557 estende o
RFC 3339 para levar o nome do fuso além do deslocamento [18]. O Consensus não
tem o texto dela, que fica como leitura pendente.

**Grau de evidência da literatura: C.** São trechos, domínios vizinhos e
nenhum estudo do caso administrativo. Nenhuma das fontes sustenta sozinha a
recomendação. Elas sustentam só o formato de exibição da seção 10.

## 7. Afirmações trianguladas

| Afirmação | Fontes | Status | Grau |
|---|---|---|---|
| O Pará está em UTC−3, sem horário de verão | [1], [2], [4], [5], zonas IANA [Med.] | triangulada | A |
| Hora de verão nova viria por decreto, que escolhe os estados | [6], [5], [4] | triangulada | A |
| A Lei 14.133 e a IN 65 não fixam fuso para a data da pesquisa | [8], [9], [10] | parcial: ausência verificada por busca de termos | B |
| A data da pesquisa é a do encerramento e da assinatura | [10] | única: orientação oficial do MGI, não norma | B |
| O carimbo do PNCP vem sem deslocamento | [11], [12], [Med.] | triangulada | A |
| O carimbo do PNCP está em hora de Brasília | [Med.], `fetch_pncp.py`; o manual só afirma para as propostas [11] | parcial: inferência | C |
| Registrar o deslocamento evita leitura ambígua depois | [14], [15], [16] | parcial: domínios vizinhos | C |

## 8. Alternativas consideradas

Em todas as alternativas, **o banco continua guardando o instante em UTC**. Não
há motivo para mudar isso, e o Django já faz assim. A pergunta é só em que
fuso o instante vira **data civil**, para o documento, para a janela da RN07 e
para o "encerramento" do RF28.

| | (a) `America/Belem` | (b) `America/Sao_Paulo` | (c) data em UTC | (d) `America/Santarem` |
|---|---|---|---|---|
| **O que é** | Hora legal do Pará, pela capital | Horário de Brasília | O dia do instante em UTC | Hora legal do oeste do Pará, a zona IANA de Santarém e Prainha |
| **Hoje** | UTC−3 | UTC−3 | UTC+0 | UTC−3 |
| **Prós** | Fiel à hora legal do órgão. Sem horário de verão desde 1988 | Igual ao fuso implícito do PNCP e ao `fetch_pncp.py` | Zero configuração, nunca muda | A mais precisa geograficamente, e igual à (a) desde 2008 |
| **Contras** | Zona da capital, não a do município. Diferença só antes de 2008 | É o fuso de outro lugar: amarra a data do órgão à regra de outros estados | Pesquisa encerrada entre 21h e 23h59 em Prainha ganha a data do dia seguinte. Contradiz a assinatura do documento [10] | Nome pouco conhecido. Precisa de uma linha explicando por que não é Belém |
| **Custo** | Uma constante | Uma constante, já existe no código para outra função | Nenhum agora, mas datas erradas em documento real | Uma constante |
| **Se o horário de verão voltar** | Só muda se o decreto incluir o Pará, e o tzdata acompanha | **Diverge do Pará** se o decreto incluir São Paulo e não o Pará, como em 2008–2019 [5]. Pesquisa encerrada às 23h30 em Prainha sairia datada do dia seguinte | Não muda, mas o erro de 3 horas continua | Igual à (a) |

**(e) Gravar a data civil no momento do evento, digitada ou confirmada pela
servidora.** Esta alternativa saiu da pesquisa. Descartei porque o RF28 move o
encerramento sozinho quando um preço é alterado. Uma data digitada à mão
deixaria de ser trilha de auditoria. Fica como complemento possível: exibir a
data calculada para a servidora conferir antes de assinar.

**(f) Fuso configurável por órgão.** Esta alternativa também saiu da pesquisa.
Seria o certo se o sistema atendesse órgãos de outros fusos. Hoje o único
órgão é Prainha. Seria código especulativo (YAGNI), e fica como critério de
revisão na seção 10.

## 9. Limitações conhecidas

- **Regulamentação do PNCP não lida.** Faltam as portarias da SEGES sobre o
  portal e o decreto que o institui. Pode haver nelas a declaração de que os
  carimbos estão em horário de Brasília, o que transformaria a inferência da
  seção 6.3 em fato. Não muda a recomendação, que não depende disso.
- **A pertença de Prainha à zona `America/Santarem` é inferência por
  posição.** O `zone1970.tab` descreve a zona como "Pará (west)", sem lista de
  municípios.
- **A medição do fuso do PNCP é indireta**: horas de atualização e
  distribuição de uma amostra de 250 publicações de um dia, numa só
  modalidade. É boa para separar UTC de Brasília, uma diferença de três
  horas. Não serviria para separar Brasília de Manaus.
- **A literatura foi lida em trechos**, e nenhum trabalho trata do caso
  administrativo. A RFC 9557 não foi lida.
- **`dataResultado` é só data, num fuso desconhecido**, o do órgão de origem
  do preço. Comparar essa data com a data da pesquisa na janela de 12 meses
  tem incerteza de até um dia na borda. Isso independe da D7 e vale registrar
  na regra da RN07 [Inf.].
- **O texto oficial do Planalto "não substitui o publicado no DOU".** Não
  conferi as publicações no Diário Oficial.

## 10. Recomendação

**Recomendo a (d), `America/Santarem`, como o fuso de referência da data
civil da pesquisa.** Na prática hoje, ela é a hora legal do Pará, UTC−3. O
instante continua em UTC no banco. A data de início, a data de encerramento e
a âncora da janela da RN07 saem da conversão desse instante para a zona do
órgão, numa constante única em `code/`, separada da `PNCP_TIMEZONE`, que
continua `America/Sao_Paulo` para ler o carimbo do portal. Se o nome
"Santarem" incomodar no texto, a (a), `America/Belem`, é equivalente desde
2008, e a escolha entre as duas é de redação.

**Motivo:**

1. A orientação oficial ancora a data da pesquisa na **assinatura do
   documento** [10], e quem assina é a servidora em Prainha, sob a hora legal
   do Pará [1, 2].
2. É a única opção que **não muda de data se o horário de verão voltar só em
   parte do país**, como foi de 2008 a 2019 [5]. A (b) mudaria.
3. A (c) já erra hoje, três horas por dia.

**Formato de exibição.** Na literatura, o deslocamento explícito é o que
permite reler o carimbo sem adivinhar [14, 15]. O documento da pesquisa
exibiria assim:

- **Corpo do documento:** `Encerrada em 22/12/2026, às 15h42 (hora legal do
  Pará, UTC−3)`.
- **Bloco de auditoria ou de verificação:** o instante em ISO 8601 com
  deslocamento, `2026-12-22T15:42:07-03:00`, e o nome da zona IANA.

O deslocamento é **calculado** pela base de fusos no instante do evento,
nunca escrito à mão. Se a regra mudar, os documentos antigos continuam certos.
Isso só vale se o `tzdata` estiver atualizado, que é a lição do Enem 2019
[16].

**O que mudaria a recomendação:**

- **A servidora ou o processo exigirem horário de Brasília** no documento,
  por exemplo porque o banco de preços comercial ou o controle interno assim
  datam. Então muda para a (b), com o aviso do risco do horário de verão. É
  pergunta para a servidora.
- **Um decreto de horário de verão que inclua o Pará.** Não muda a escolha: a
  zona acompanha. Muda só a necessidade de atualizar o `tzdata` no Mac antes
  da data.
- **O sistema passar a servir órgão de outro fuso.** Então muda para a (f),
  com o fuso por órgão.

## 11. Desdobramentos

- [ ] Decisão do Rafael sobre a D7, e nota em `TCC/decisões/`.
- [ ] Pergunta para a servidora, se ele quiser confirmar: o documento de
      pesquisa que vocês juntam ao processo hoje data em horário de Brasília
      ou de Prainha? Isso só importa se o horário de verão voltar.
- [ ] Ler a regulamentação do PNCP para confirmar o fuso dos carimbos (6.3).
- [ ] Registrar na RN07 a incerteza de um dia de `dataResultado` (seção 9).
- [ ] Ler a RFC 9557 inteira no site da IETF, se o formato com o nome da zona
      entrar no texto.
- [ ] Termo novo no `code/GLOSSARY.md`, se a constante ganhar nome de
      domínio.

## 12. Registro da revisão adversarial

Não se aplica. A revisão desta nota fica com o coordenador.

## 13. Referências

Os PDFs das normas e dos manuais estão em `TCC/papers/`, que não é versionado.

1. Brasil. [Decreto nº 2.784, de 18 de junho de 1913](https://www.planalto.gov.br/ccivil_03/decreto/historicos/dpl/dpl2784-1913.htm). Determina a hora legal. Texto compilado no Planalto, consultado em 22/12/2026. PDF: `brasil-1913-decreto-2784-hora-legal.pdf`.
2. Brasil. [Lei nº 12.876, de 30 de outubro de 2013](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2013/lei/l12876.htm). Altera o Decreto nº 2.784/1913 e revoga a Lei nº 11.662/2008. DOU de 31/10/2013. PDF: `brasil-2013-lei-12876-fusos-horarios.pdf`.
3. Brasil. [Lei nº 11.662, de 24 de abril de 2008](https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2008/lei/l11662.htm). DOU de 25/04/2008. Revogada. Lida no Planalto; PDF não guardado, porque a redação vigente está em [1] e [2].
4. Brasil. [Decreto nº 9.772, de 25 de abril de 2019](https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2019/decreto/D9772.htm). Encerra a hora de verão no território nacional. DOU de 26/04/2019, edição extra, retificado em 29/04/2019. PDF: `brasil-2019-decreto-9772-fim-horario-de-verao.pdf`.
5. Brasil. [Decreto nº 6.558, de 8 de setembro de 2008](https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2008/decreto/d6558.htm). Institui a hora de verão em parte do território nacional. Revogado pelo Decreto nº 9.772/2019. Lido no Planalto; PDF não guardado.
6. Brasil. [Decreto-Lei nº 4.295, de 13 de maio de 1942](https://www.planalto.gov.br/ccivil_03/decreto-lei/1937-1946/del4295.htm). Art. 1º, I, "b", e § 2º. Lido só o art. 1º.
7. Brasil. [Decreto nº 10.546, de 5 de novembro de 1913](https://www.planalto.gov.br/ccivil_03/decreto/antigos/d10546.htm). Regulamento da Lei nº 2.784/1913. Revogado pelo Decreto de 15/02/1991. Lido no Planalto; PDF não guardado.
8. Brasil. Lei nº 14.133, de 1º de abril de 2021. Arts. 23 e 183. PDF: `brasil-2021-lei-14133.pdf`.
9. Brasil. Instrução Normativa SEGES/ME nº 65, de 7 de julho de 2021. Arts. 3º e 5º. PDF: `brasil-2021-in-seges-65.pdf`.
10. Brasil. MGI/SEGES/DELOG. [*Pesquisa de preços*. Caderno de Logística, versão 1.0](https://www.gov.br/compras/pt-br/agente-publico/cadernos-de-logistica/midia/caderno-de-pesquisa-de-precos-2023_final.pdf). Brasília: DELOG/SEGES/MGI, 2024. PDF: `brasil-2024-caderno-pesquisa-de-precos.pdf`.
11. Brasil. MGI. [Manual de Consulta do PNCP 2.0, "Consultar contratações por data de publicação"](https://pncp.gov.br/manual-consulta/pt-br/latest/catalogo_de_servicos/consultar_contratacoes_por_data_de_publicacao.html). Consultado em 22/12/2026. PDF: `mgi-2026-manual-consulta-pncp-contratacoes-por-publicacao.pdf`.
12. Brasil. MGI. [Manual de Integração do PNCP v. 2.6, "Consultar resultados de item de uma contratação"](https://pncp.gov.br/manual/pt-br/latest/contratacao/consultar_resultados_de_item_de_uma_contratacao.html). Consultado em 22/12/2026. PDF: `mgi-2026-manual-integracao-pncp-resultados-de-item.pdf`.
13. API pública de consulta do PNCP, `GET /api/consulta/v1/contratacoes/publicacao` e `/atualizacao`, modalidade 8, chamadas de 22/12/2026 entre 18:59 e 19:05 UTC. Só o formato e a hora foram usados; nenhum registro é citado.
14. Clarke, M.; Schluter, P. S. et al. [Designing Robust and Reliable Timestamps for Remote Patient Monitoring](https://doi.org/10.1109/JBHI.2014.2343632). *IEEE Journal of Biomedical and Health Informatics*, 2014. DOI 10.1109/JBHI.2014.2343632. Lidos trechos. **VERIFICAR** a lista completa de autores, o volume e as páginas.
15. Nordvik, R.; Axelsson, S. [It is about time – Do exFAT implementations handle timestamps correctly?](https://doi.org/10.1016/j.fsidi.2022.301476) *Forensic Science International: Digital Investigation*, 2022. DOI 10.1016/j.fsidi.2022.301476. Lidos trechos. **VERIFICAR** o volume e o número do artigo.
16. Paula, S. da R.; Pacheco, V. B. et al. [The Impact of the clock bug on absenteeism: an analysis for the edition of Enem 2019](https://doi.org/10.38116/ppp63art3). *Planejamento e Políticas Públicas*, n. 63, jul./set. 2022. DOI 10.38116/ppp63art3. Lidos trechos. **VERIFICAR** a lista completa de autores.
17. Tiwari, S.; Chen, S. et al. [It's About Time: An Empirical Study of Date and Time Bugs in Open-Source Python Software](https://doi.org/10.1109/MSR66628.2025.00020). MSR 2025. DOI 10.1109/MSR66628.2025.00020. Só resumo. **VERIFICAR** os autores e as páginas.
18. Sharma, U.; Bormann, C. [Date and Time on the Internet: Timestamps with Additional Information](https://doi.org/10.17487/RFC9557). RFC 9557, abr. 2024. DOI 10.17487/RFC9557. Só resumo.

---

## Registro de versões

| Data | Versão | Mudança | Autor |
|---|---|---|---|
| 2026-12-22 | 0.1 | Versão inicial. | pilot+claude+researcher |
