---
tipo: decisão
data: 2026-12-16
status: aceita pelo autor; a aceitação do documento no processo depende da servidora
tags: [teste-de-campo, pesquisa-de-preços, rf25, rf26, rf27, rf28, cronograma]
---

# Fechar a pesquisa de preços no sistema antes do teste de campo

## Contexto

O teste de campo de janeiro alterna processos reais entre o banco de preços e
o sistema. São de 5 a 10 cotações, com a condição do primeiro processo sorteada
na moeda.

Em 16/12 o autor apontou um problema que o protocolo de 08/12 não tratava. Num
processo sorteado para o sistema, a servidora precisa sair com o documento da
pesquisa de preços pronto para juntar ao processo. Hoje o sistema só faz a
triagem dos candidatos: não calcula o valor estimado, não produz a memória de
cálculo e não gera o mapa de cotação. Sem isso, ela teria de refazer o mesmo
processo no banco de preços para ter o documento.

A IN SEGES 65/2021, no art. 3º, diz o que o documento da pesquisa contém, no
mínimo:

- a descrição do objeto;
- o agente responsável;
- a caracterização das fontes consultadas;
- a série de preços coletados;
- o método estatístico;
- as justificativas da metodologia, em especial para desconsiderar valores;
- a memória de cálculo e os documentos que lhe dão suporte;
- a justificativa da escolha dos fornecedores, na pesquisa direta.

A prática local acrescenta duas exigências. A primeira é anexar o relatório
íntegro, com a procedência de cada preço (RN08). A segunda é um mecanismo de
verificação de autenticidade no relatório (RN21).

A sessão do R3 mede o tempo de decisão por item e não precisa do documento.
Só o teste de campo precisa.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Fechar a pesquisa no sistema antes do teste de campo | Ela usa o sistema de ponta a ponta; o R6 pode ser medido em processo real; o RF28 registra sozinho o início e o fim de cada pesquisa | Cerca de quatro semanas de desenvolvimento até meados de janeiro; D13 e D14 precisam fechar antes; o processo pode não aceitar um documento que não venha do banco |
| B. Campo híbrido: escolher no sistema e emitir o relatório no banco | Pouco desenvolvimento | Só funciona se o banco aceitar preço digitado de fonte externa; o lançamento entra no tempo medido |
| C. Ela faz o processo duas vezes | Nenhum desenvolvimento | Dobra o trabalho dela. O "como hoje" não se contamina, porque são outros processos; mas o tempo "com o sistema" passa a incluir o refazer |
| D. Sem teste de campo | O Mac não precisa ficar ligado em janeiro | O texto perde o uso real; o campo era só descritivo, mas é o que mostra o sistema em processo de verdade |

## Decisão

**Escolhida:** A. Antes do teste de campo, o sistema passa a fechar a pesquisa:

- o valor estimado, pelo método escolhido, com a memória de cálculo exportável
  (RF25);
- o mapa de cotação, com a procedência de cada preço resolvida até o registro
  do PNCP (RF26);
- o registro do início e do encerramento de cada pesquisa (RF28);
- uma verificação de autenticidade simples, por resumo criptográfico do
  documento (RF27). Ela não pode depender do Mac ligado depois do teste, porque
  o Mac só fica ligado em janeiro.

O desenvolvimento começa em 19/12, em paralelo com a janela de leitura do
autor, e mira meados de janeiro.

## Justificativa

- **Sem o documento, o "com o sistema" não existe na prática.** O processo real
  precisa da pesquisa materializada, e refazer no banco anula o teste.
- **Os requisitos já eram essenciais.** A decisão muda a ordem do trabalho, e
  não o escopo: RF25, RF26, RF27 e RF28 estavam na especificação desde
  setembro.
- **O RF28 resolve a medida de tempo do campo.** Com ele, o tempo com o sistema
  sai da mesma forma que o do banco, pela datação automática, sem depender de
  mensagem no WhatsApp.
- **O R6, a conformidade da pesquisa com a norma, passa a ser medido em
  processo real**, e não só em exemplo sintético.

## Consequência

- D13, o critério de preço discrepante, e D14, o arredondamento, precisam
  fechar antes do RF25. A pesquisa das duas foi encomendada em 16/12.
- Em 24/12, o autor pergunta à servidora:
  - se o processo aceita o documento gerado pelo sistema, com os preços do PNCP
    e os links de cada um, sem o certificado do banco de preços;
  - como ela trata hoje o preço fora da curva e o arredondamento;
  - se o banco guarda a hora de cada preço (C34).
- **Se o documento não ficar pronto até a volta dela para Prainha,** o teste de
  campo espera, e o Mac fica ligado mais tarde. O campo não acontece com
  trabalho dobrado.
- **Se o processo não aceitar o documento sem o certificado do banco,** o
  caminho é a transcrição, e não refazer a pesquisa:
  - ela escolhe os preços no sistema, que entrega a lista do que foi escolhido
    com o órgão, o número da compra e o item no PNCP;
  - no banco de preços, ela localiza exatamente esses registros, ou inclui o
    preço como fonte externa, e emite o relatório com o certificado;
  - não é buscar de novo, é localizar o que já se sabe que existe, e por isso
    leva bem menos que a busca original;
  - o tempo é medido em duas partes, a escolha no sistema (RF28) e a
    transcrição no banco (datação do banco), e as duas são relatadas, porque o
    custo real do sistema, nesse cenário, inclui a transcrição;
  - o "como hoje" não se contamina, porque são outros processos;
  - o documento do sistema continua sendo gerado e serve para medir o R6, sem
    ir para o processo.

  Isso depende de duas respostas dela: se o banco localiza uma compra pelo
  órgão e pelo número, e se aceita preço digitado de fonte externa. Se nenhuma
  das duas for possível, a decisão volta ao autor.
- O documento vai para processo real de compra pública. A responsabilidade pela
  pesquisa continua sendo da servidora, que é o agente responsável do art. 3º,
  II, e ela confere o documento antes de juntar. Isso vai à orientação em
  22/12, por tocar a ética e a conformidade.
- A trilha de auditoria completa, com a reconstituição da pesquisa (RF29, RF30
  e RF32), não é pré-requisito do campo. Ela segue depois, junto com a
  geração.

## Critério de revisão

- A servidora dizer que o processo só aceita o relatório do banco de preços.
- A orientação objetar ao uso do documento em processo real.
- O fechamento não ficar pronto até uma semana antes da volta dela.

## Backlinks

- [[2026-12-08-protocolo-do-teste-de-tempo]]
- [[2026-12-15-hospedagem-do-teste-de-campo]]
- [[2026-12-16-itens-da-sessao-do-r3]]
