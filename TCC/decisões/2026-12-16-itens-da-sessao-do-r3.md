---
tipo: decisão
data: 2026-12-16
status: aceita pelo autor; vai à orientação em 22/12
tags: [avaliação, r3, protocolo, sessão]
---

# Itens da sessão do R3 tirados dos relatórios do conjunto de avaliação

## Contexto

O protocolo do teste de tempo, decidido em 08/12, tirava os itens da sessão do
R3 de processos encerrados mais antigos. Os três relatórios do conjunto de
avaliação ficavam de fora, assim como os itens que a servidora julgou em 06/12.
A lista desses processos antigos seria pedida a ela (C34), e era ela que
segurava o sorteio da sessão.

Em 16/12 o autor propôs tirar os itens dos relatórios que ela já mandou. Os
motivos foram dois: ela dificilmente lembra, em janeiro, os preços que escolheu
meses antes, e a lista nova dependia dela num período em que a data da sessão
ainda não está fixada.

Os relatórios já trazem o que a sessão precisa de cada item: o nome, a
descrição completa, a unidade e a quantidade.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Lista nova de processos antigos, como em 08/12 | Menos lembrança dos preços; itens fora de tudo que já foi medido | Depende da servidora; o sorteio espera a lista; a sessão fica apertada se ela voltar cedo para Prainha |
| B. Relatórios, só a partição de medição, sem os itens julgados e sem os do palpite | Não depende dela; o sorteio sai logo depois da reunião; os itens não serviram para escolher o modelo | Processos mais recentes; ela já cotou esses itens; o R1 e o R3 passam a ser medidos sobre a mesma amostra de itens |
| C. Relatórios, medição e ajuste | Mais itens elegíveis | A partição de ajuste serviu para escolher o modelo e ajustar o BM25, o que favorece um pouco o sistema |
| D. Lista nova, com os relatórios como reserva | Tenta a lista antes de abrir mão dela | Mantém a dependência e acrescenta um prazo de corte |

## Decisão

**Escolhida:** B. Os itens da sessão do R3 são sorteados entre os itens da
partição de medição do conjunto de avaliação. Saem os 7 itens que a servidora
julgou em 06/12 e os 11 itens da medição que estão entre os 20 do palpite de
preço (C33). Ficam 121 itens elegíveis.

O resto do protocolo de 08/12 não muda:

- de 30 a 40 itens, sorteados com semente gravada antes da sessão;
- metade "com o sistema" e metade "como hoje", agora dentro de cada relatório;
- blocos de cerca de cinco itens, com a ordem sorteada aos pares;
- a proibição de duplicar a cotação antiga no banco de preços e de consultar o
  relatório antigo durante a sessão.

## Justificativa

- **A lembrança tende a jogar contra o sistema, e não a favor.** No "como hoje",
  lembrar os termos de busca e os fornecedores encurta a parte mais demorada,
  que é ler a lista sem ordem do banco. Com o sistema, a lista já vem ordenada,
  e a lembrança encurta menos. Isso é inferência, e não medição. Se estiver
  certa, o R3 fica conservador: um resultado favorável ao sistema sai apesar da
  lembrança. A pesquisa de 16/12 não achou estudo que teste esse arranjo, e o
  contra-argumento fica de pé: lembrar o preço escolhido pode ajudar tanto ou
  mais com o sistema, e então o viés seria nulo. Pela aritmética da pesquisa,
  uma diferença de cerca de 10 pontos na ajuda da lembrança entre as condições
  já desloca a razão observada o bastante para cruzar o limiar de 0,80.
- **O sorteio dentro de cada relatório** reparte entre as duas condições a
  lembrança que houver. Esse argumento já estava no protocolo de 08/12.
- **A partição de medição** não serviu para escolher o modelo nem para ajustar
  o BM25, e por isso não dá vantagem ao sistema.
- **A dependência sai do caminho crítico.** A sessão acontece antes de a
  servidora voltar para Prainha, e a data dessa volta só se sabe por volta de
  24/12.

A checagem na literatura está em
`docs/pesquisas/repeticao-de-itens-na-sessao-do-r3.md`. Nada do que foi lido
obriga a reabrir a decisão, e o critério de revisão não foi acionado. A
pesquisa recomendou anotar, item a item, se ela lembrava do item, para medir a
interação entre lembrança e condição. **O autor escolheu não anotar (16/12):**
a lembrança fica como limitação declarada.

## Consequência

- A C34 se reduz a uma pergunta: se o banco de preços guarda e exporta a data e
  a hora de cada preço incluído, que é o critério de revisão da C19. O autor
  pergunta em pessoa, depois de 22/12 e antes da sessão.
- O sorteio espera só o de acordo da orientação em 22/12. Antes dele, falta
  fixar o tamanho da amostra, entre 30 e 40, e gravar a semente.
- Relatório com menos de dois itens elegíveis fica fora do sorteio, porque não
  se divide entre as duas condições.
- O texto declara como limitações a lembrança possível e o fato de o R1 e o R3
  serem medidos sobre a mesma amostra de itens. A direção do viés entra como
  inferência, com o contra-argumento. Se o R3 sair inconclusivo ou refutado, o
  texto diz que a sessão não separa o efeito do sistema do efeito da
  lembrança.
- O palpite de preço vem depois dos itens cronometrados. Pesquisar itens do
  mesmo relatório pode ajudar o palpite, que já é declarado como limite
  inferior do erro.

## Critério de revisão

- **Se a orientação não aceitar,** volta a lista de processos antigos, pedida
  em pessoa por volta de 24/12.
- **Se a literatura mostrar que repetir a tarefa meses depois favorece mais a
  condição com o sistema,** a decisão é reaberta antes do sorteio.
- **Depois do sorteio,** nada muda nos itens.

## Adendo de 22/12: a orientação aceitou

Na reunião de 22/12, o autor explicou à orientação como será a sessão, e ela
não fez objeção. Não volta a lista de processos antigos, e o sorteio dos itens
pode ser feito.

Na mesma noite, o autor fixou a amostra em 40 itens, divididos em proporção aos
elegíveis de cada relatório, e os blocos em até três itens. Ver
[[2026-12-22-intervalo-blocos-e-amostra-do-r3]].

## Backlinks

- [[2026-12-08-protocolo-do-teste-de-tempo]]
- [[2026-12-15-desenho-da-observacao-do-banco-de-precos]]
- [[2026-12-14-limiar-do-r3]]
