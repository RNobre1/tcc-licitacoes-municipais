---
tipo: pesquisa
titulo: "Como medir o R7: tarefa completa sem ajuda, com uma única participante, e qual escala padronizada aplicar"
data: 2026-12-23
status: concluída — recomendação pronta; a decisão é do autor (C44) e vai à orientação em 12/01
---

# Instrumento e critério do R7

## 1. Contexto e pergunta

O R7 da tabela de resultados esperados diz que "o sistema é operável pela servidora sem apoio de equipe de tecnologia". A verificação prevista é a "execução de tarefa completa sob observação, com registro de travamentos e pedidos de ajuda, seguida de instrumento padronizado de avaliação". O texto tem um marcador de pendência: falta escolher o instrumento, com fonte primária.

O cronograma geral prevê o R7 em abril, numa sessão com a servidora sobre o sistema inteiro, já com a geração do ETP e do TR. Há uma razão para olhar antes disso: a primeira vez que ela percorre o fluxo completo acontece uma vez só, e deve ser em janeiro, antes do teste de campo. Depois de cinco a dez cotações, ela já conhece o caminho.

Três perguntas:

1. O que conta como "ajuda" numa tarefa observada, e como isso vira resultado?
2. Qual instrumento padronizado aplicar, em português do Brasil?
3. O que uma única participante permite afirmar?

O fim da nota trata também do R6 (conformidade da pesquisa de preços), que está na mesma lacuna do backlog. O R5 depende da geração das minutas (A4) e fica fora.

## 2. Resumo

- **O critério do R7 é a conclusão sem ajuda, passo a passo, e não a nota da escala.** A definição de ajuda vem do formato comum da indústria, publicado pelo NIST: intervenção direta de quem conduz o teste, dizendo como prosseguir. Consultar a ajuda do próprio sistema não conta.
- **O instrumento recomendado é a *System Usability Scale* (SUS) na versão brasileira validada** (Lourenço, Carmona e Lopes, 2022). Tem dez itens, leva poucos minutos e é a escala mais usada nas avaliações de usabilidade.
- **A nota entra como descrição, sem limiar.** Com uma pessoa não há média nem comparação com referência publicada. Uma conclusão em uma tentativa é compatível com taxas de 2,5% a 100%.
- **Quando: em abril, com o sistema inteiro, é o que decide o R7.** Em janeiro, a mesma tarefa, só com a pesquisa de preços e sem a escala, serve de ensaio para o campo e guarda o registro do primeiro uso.
- **O maior risco é a resposta para agradar.** Quem conduz a sessão é quem fez o sistema. A escala é respondida a sós, antes de qualquer conversa, e a observação tem mais peso que a nota.

## 3. O que conta como ajuda

[Fonte] O NISTIR 7432 (NIST, 2007) descreve a especificação de requisitos de usabilidade compatível com o ISO/IEC 25062, o formato comum para relatórios de teste. O anexo B diz:

- a taxa de conclusão é a proporção de participantes que atingem cada objetivo de forma completa e correta (B.2.1);
- quando o participante não consegue prosseguir, quem conduz às vezes dá ajuda direta de procedimento para o teste continuar; essa intervenção é o *assist* (B.2.3);
- havendo ajuda, os resultados com e sem ajuda são relatados em separado, com o número e o tipo de cada uma (B.2.3);
- consultar recursos do próprio produto que dão informação não é ajuda (B.2.3).

[Inf.] A definição serve ao R7 quase sem adaptação. "Sem apoio de equipe de tecnologia" é a versão da prefeitura para "sem intervenção de quem conduz". O que muda é a unidade: a fonte conta participantes, e aqui há uma só. A contagem passa a ser por passo da tarefa.

## 4. Qual instrumento

| | Instrumento | A favor | Contra |
|---|---|---|---|
| A | **SUS, versão brasileira** | Validada em português do Brasil; dez itens; uso livre, com a única condição de citar a fonte; o item 4 pergunta sobre precisar de uma pessoa técnica, que é o tema do R7; é a escala usada por Siciliani et al. (2023) num sistema de apoio a compras públicas | Os itens não se analisam em separado; não diz o motivo da nota |
| B | Pergunta única de adjetivo ("quão fácil foi?") | Uma pergunta só; há estudo que a aponta tão boa quanto a SUS (Gräve e Buchner, 2024, lido em parte) | Sem versão brasileira validada nas fontes lidas; menos conhecida pela banca |
| C | Questionário próprio | Perguntas sob medida | Uma revisão de 582 estudos de caso aponta o questionário próprio, sem validação, como fraqueza recorrente (Brenes et al., 2026, lido em parte) |
| D | Só a observação, sem escala | Nada a aplicar | Contraria o que o texto promete |

[Fonte] Brooke (1996), o texto original, fixa a forma de aplicar: depois do uso e antes de qualquer conversa sobre ele; resposta imediata, sem pensar muito em cada item; quem não souber responder marca o centro. A nota é uma só, de 0 a 100, e a dos itens isolados não tem significado próprio. O cálculo: nos itens ímpares, posição menos 1; nos pares, 5 menos a posição; a soma vezes 2,5.

[Fonte] Lourenço, Carmona e Lopes (2022) traduziram e adaptaram a escala para o português do Brasil, com 8 especialistas e 100 estudantes avaliando o WhatsApp. O alfa de Cronbach foi 0,76, e a escala se manteve com um único fator. As limitações: uma só universidade, um só aplicativo, só estudantes.

**Cuidado ao calcular.** O artigo brasileiro escreve, para os itens pares, "subtraindo-se 5 do escore". A regra do original é o contrário, 5 menos a posição. Vale a do original.

## 5. O que uma participante permite afirmar

- **Não permite taxa.** Uma conclusão em uma tentativa tem, pelo intervalo exato de 95%, limite inferior de 2,5%. A conta é 0,025 elevado a 1.
- **Não permite comparar a nota.** O 77,1 de Siciliani et al. (2023) é média de 33 servidores. [Inf.] A nota de uma pessoa ao lado da média de um grupo sugere uma comparação que não existe. O mesmo vale para o limiar de 68 e para as faixas de "bom" e "excelente".
- **Permite dizer o que aconteceu.** Esta usuária, neste sistema, concluiu ou não cada passo sem ajuda, e onde travou. É evidência sobre um caso, no mesmo limite que o texto já declara para o R3.
- **O R7 cobre a operação, e não a instalação.** Quem instala e mantém o sistema no teste é o autor. Isso fica escrito ao lado do resultado.

[Fonte] Bispo Júnior (2022) trata do viés de desejabilidade social na pesquisa qualitativa em saúde. Três pontos servem aqui:

- o **efeito de demanda**: quem responde procura agradar e dar a resposta que acredita ser a esperada;
- as medidas de controle incluem confrontar a resposta com outra fonte, como a observação, garantir a privacidade e formular a pergunta de modo a deixar claro que uma resposta desfavorável não é problema;
- quem conhece melhor o entrevistador **tende a dar menos** respostas de conveniência.

O terceiro ponto joga a favor da sinceridade. [Inf.] Só que, na fonte, o entrevistador não é o autor daquilo que se avalia, e aqui é. O efeito de demanda continua plausível, e o sentido dele é favorecer o sistema. Por isso o critério do R7 fica na observação, que depende menos de opinião, e a escala é respondida a sós. Responder a sós é escolha deste protocolo, e não recomendação dessa fonte.

## 6. Protocolo recomendado para o R7

**Quando.** Duas vezes, com papéis diferentes:

| | Janeiro, antes do campo | Abril, com o sistema inteiro |
|---|---|---|
| Papel | Ensaio do fluxo e registro do primeiro uso | **Decide o R7** |
| O que cobre | Pesquisa de preços, do cadastro ao mapa | Pesquisa de preços, ETP e TR |
| Escala SUS | Não | Sim |
| Se ela travar | Conserto antes de congelar a versão do campo (C38) | Refuta o R7 naquela versão |
| Custo | Uns 30 minutos, no fim da sessão do R3 ou noutro dia antes do campo | Uma sessão própria |

Medir só em abril é mais barato, mas perde o primeiro uso e deixa o campo começar sem ela ter emitido um mapa. Medir só em janeiro deixa de fora metade do sistema.

**Tarefa de janeiro.** Um processo sintético, de demonstração, com três itens, entregue num cartão que diz o que obter, e nunca como. Seis passos:

1. entrar no sistema;
2. cadastrar o processo e os três itens;
3. escolher ao menos três preços para cada item;
4. resolver o que o sistema apontar como pendente;
5. encerrar a pesquisa;
6. emitir o mapa de cotação e abrir o PDF.

A assinatura digital fica de fora, porque depende do certificado dela e tem prova própria (D28). Em abril, a tarefa ganha os passos da geração, que se escrevem quando ela existir.

**Durante.** O autor observa calado. Se ela perguntar algo, a primeira resposta é sempre a mesma: "faça como faria se eu não estivesse aqui". O registro, por passo:

| Evento | O que é | Conta contra o R7? |
|---|---|---|
| Ajuda | O autor diz ou mostra como prosseguir | Sim |
| Travamento | Ela declara que não sabe seguir, ou fica três minutos sem avançar | Só se terminar em ajuda ou desistência |
| Esclarecimento do cartão | Dúvida sobre o que se pede, e não sobre o sistema | Não |
| Falha de infraestrutura | Rede, Mac ou PNCP fora do ar | Não; pausa e registra |

Os três minutos são escolha de protocolo, sem fonte.

**Resultado.** Cada passo termina em *sem ajuda*, *com ajuda* ou *não concluído*. Em abril, o R7 é **aceito** se todos os passos terminam sem ajuda e os documentos emitidos estão corretos. Caso contrário, é **refutado nesta versão**, com a lista dos passos que falharam. A regra é dura de propósito: o requisito diz "sem apoio", e uma ajuda já é apoio.

**A escala, em abril.** Logo depois do último passo, antes de qualquer conversa, ela responde à SUS a sós, em outro cômodo ou com o autor fora. A instrução é neutra: não há resposta certa, e nota baixa ajuda a melhorar o sistema. O texto dos itens é o publicado, sem retoque.

**Como se relata.** Primeiro os passos e as ajudas; depois a nota, com o "uma participante" na mesma frase e sem faixa de adjetivo. Também se declara quanto ela já tinha usado o sistema: em janeiro, os itens cronometrados; em abril, todo o teste de campo.

**No teste de campo.** Cada pedido de ajuda dela, em processo real, é anotado com data e motivo. É descrição complementar, e não decide o R7.

## 7. R6: proposta curta, para decidir antes do teste de campo

O sistema já recusa encerrar uma pesquisa com pendência. Medir o R6 com o próprio código do sistema seria circular. A proposta é uma verificação independente, que lê só o arquivo de dados anexado ao PDF emitido e não importa nada do cálculo. Para cada item da pesquisa:

| Requisito | Regra | Verificação |
|---|---|---|
| Três preços ou justificativa | RN06, RN10 | contar os preços usados; com menos de três, exigir a justificativa |
| Validade do preço | RN07 | data do resultado dentro do ano anterior à data da pesquisa (ver abaixo) |
| Procedência resolvível | RN08, RN20 | consultar o endereço gravado no PNCP e comparar o valor |
| Método declarado | RN09, RN20 | refazer a conta a partir dos preços e comparar com o valor impresso |
| Unidade compatível | RN13, RN16 | comparar a unidade do preço com a do item |

O R6 seria aceito se todos os itens de todas as pesquisas emitidas no campo passassem nas cinco verificações, com a tabela por requisito relatada em qualquer caso.

**Que data vale para o ano da RN07.** [Fonte] A IN SEGES 65/2021, art. 5º, II, aceita contratações similares "em execução ou concluídas no período de 1 (um) ano anterior à data da pesquisa de preços". O Caderno de pesquisa de preços entende essa data como a do encerramento e da assinatura (ver `fuso-da-data-da-pesquisa.md`). A norma fala, portanto, da conclusão da contratação, e não da publicação no portal nem do dia em que o preço foi consultado.

O sistema hoje filtra outra coisa: compras **publicadas** no PNCP nos doze meses anteriores ao dia da busca. As duas regras quase coincidem, e a diferença foi medida em 23/12 sobre os resultados guardados no banco do Mac, que são os candidatos das buscas já feitas, e não uma amostra do portal:

| Situação | Resultados | Parte |
|---|---|---|
| Publicados no último ano, com o item no banco | 692 | 100% |
| Desses, com resultado há mais de um ano | 25 | 3,6% |
| Desses, que completariam um ano nos 21 dias seguintes | 7 | 1,0% |

O primeiro caso vem de órgão que publica no portal meses depois de contratar. O segundo é o da pesquisa que fica aberta por semanas, porque o sistema não confere a data de novo no encerramento. Um preço nessas condições ainda pode valer, se o contrato estiver em execução, e isso o PNCP não informa junto do resultado. É a decisão C46 do backlog.

## 8. Recomendação

**R7: tarefa completa com o critério "nenhum passo com ajuda", em abril, mais a SUS brasileira como descrição (alternativa A). Em janeiro, a mesma tarefa como ensaio.** O motivo é que o resultado prometido é operar sem apoio, e isso se observa. A escala cumpre a promessa do texto com um instrumento citável e quase sem custo. Aplicar a escala uma vez basta.

**O que faria a recomendação mudar:**

- a orientação preferir outro instrumento, ou pedir mais participantes; com mais gente de setores de licitação, a taxa e a média passariam a ter sentido;
- a geração do ETP e do TR atrasar além de abril: nesse caso, o R7 se mede só com a pesquisa de preços, e o texto diz isso;
- o critério "nenhuma ajuda" parecer duro demais para o autor ou para a orientação: a alternativa é relatar a contagem sem aceitar nem refutar.

## 9. Fontes e quanto foi lido

**Lidas inteiras:**

1. BROOKE, J. SUS: a "quick and dirty" usability scale. In: *Usability evaluation in industry*. CRC Press, 1996. p. 207–212. DOI 10.1201/9781498710411-35. Lida na cópia que o próprio autor publicou no ResearchGate, sem a paginação do livro. As páginas vêm do registro da editora no Crossref, da reedição digital; outras citações dão 189–194, da edição impressa da Taylor & Francis. **Organizadores, editora e páginas a decidir antes de ir ao `refs.bib`.**
2. LOURENÇO, D. F.; CARMONA, E. V.; LOPES, M. H. B. de M. Tradução e adaptação transcultural da System Usability Scale para o português do Brasil. *Aquichan*, v. 22, n. 2, e2228, 2022. DOI 10.5294/aqui.2022.22.2.8. O registro do Crossref troca os sobrenomes da segunda autora; o PDF traz "Elenice Valentim Carmona".
3. BISPO JÚNIOR, J. P. Viés de desejabilidade social na pesquisa qualitativa em saúde. *Revista de Saúde Pública*, v. 56, 101, 2022. DOI 10.11606/s1518-8787.2022056004164.

**Lidas em parte:**

4. NIST. *Common Industry Specification for Usability: Requirements*. NISTIR 7432, 2007. Lido o anexo B, das medidas. **Ler inteiro antes de citar no texto.**
5. BRENES, J. A. et al. The state of usability, user experience and accessibility (UAUX) evaluation: a systematic review of 582 case studies. *Journal of Engineering Research and Sciences*, 2026. DOI 10.55708/js0507002. Só trechos.
6. GRÄVE, E.; BUCHNER, A. Is less sometimes more? An experimental comparison of four measures of perceived usability. *Human Factors*, 2024. DOI 10.1177/00187208241237862. Só trechos.

**Já no projeto:** Siciliani et al. (2023) e Hertzum (2024), com fichamento em `TCC/papers/`.

**Só resumo, sem uso como apoio:** Hertzum (2026), metanálise da relação entre SUS e desempenho, DOI 10.1080/10447318.2026.2625260; Clark et al. (2021), intervalos da SUS em amostra pequena, DOI 10.1080/10447318.2020.1870831.

Os PDFs das fontes 1 a 4 estão em `TCC/papers/`. As buscas foram feitas no Consensus; o relatório do NIST e o capítulo de Brooke vieram da busca na web, porque não são artigos indexados com texto.
