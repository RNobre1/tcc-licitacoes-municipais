# UC04 — Triar candidatos a preço de referência

| | |
|---|---|
| **Ator** | Operador, o servidor do setor de licitações |
| **Requisitos** | RF16, RF17, RF20, RF23, RF40 e RF43, implementados, o RF17 com filtros que o operador liga; RF18, RF21 e RF32, ainda não |
| **Regras de negócio** | RN06, mínimo de três preços; RN07, janela de doze meses; RN16, unidade de fornecimento |
| **Decisões** | Ordenação dos candidatos (RF23); texto da consulta (C22); reescrita da busca (15/12/2026); formato dos números digitados (D12); decisões da triagem no banco (15/12/2026) |

O caso de uso parte de um item já cadastrado (UC01) e termina com os preços que
o operador aceitou como comparáveis a ele. O sistema busca na base nacional de
contratações os itens de descrição mais próxima pelo significado, mostra cada
candidato com a evidência que sustenta a decisão, e o operador aceita ou
descarta um a um. As decisões ficam guardadas, e a triagem pode ser retomada em
outro dia.

## Pré-condição

O operador entrou no sistema com a sua conta, e o item existe num processo de
contratação.

## Fluxo principal

1. Na página do processo, o operador escolhe **Escolher preços** na linha do item.
2. O sistema faz a primeira busca com o texto do item: o nome, quando houver,
   seguido da descrição completa, quando o nome ainda não aparece nela (C22).
   Esse texto nunca é cortado. A consulta usada fica registrada no item.
3. A busca vale só para contratações dos últimos doze meses (RN07), e a tela
   informa o período buscado.
4. O sistema mostra os 20 candidatos mais parecidos, e o operador pode passar às
   páginas seguintes, de 20 em 20, até 100. Cada linha traz:
   - a descrição integral do item contratado;
   - o órgão, a data e o link para o edital no Portal Nacional de Contratações
     Públicas;
   - a unidade e a quantidade contratadas;
   - o preço unitário homologado, ou a marca **estimado** quando só há o valor
     estimado;
   - a semelhança com o item demandado.
5. O operador aceita ou descarta cada candidato com **Aceitar** ou
   **Descartar**. A linha recebe o carimbo da decisão sem recarregar a página, e
   a decisão é gravada no banco.
6. A cada decisão, o painel **Valor estimado** se refaz com os aceitos: média,
   mediana, menor valor e quantos preços entraram no cálculo. Com menos de três
   preços, o painel avisa que a pesquisa exige justificativa (RN06).

## Fluxos alternativos

**A1. Reescrever a consulta (RF43).** Quando o texto do item não encontra bons
candidatos, o operador edita as **Palavras da busca** e escolhe **Buscar**. A
nova consulta é registrada no item, e só é registrada outra vez quando muda.
Uma consulta reescrita é limitada a 500 caracteres, e a tela avisa quando isso
acontece. **Voltar ao texto do item** refaz a busca com o texto original.

**A2. Informar o preço esperado (RF23).** O operador digita o **Preço
esperado**, no formato brasileiro (D12), e busca de novo. Os candidatos passam a
ser ordenados primeiro pela faixa de semelhança e, dentro de cada faixa, pela
proximidade de valor: quantas vezes o preço do candidato está acima ou abaixo
do esperado, contadas em escala logarítmica para que o dobro e a metade fiquem à
mesma distância. Cada linha mostra essa razão, como em "1,25× acima". As duas
dimensões aparecem separadas e não viram um escore único. Um preço esperado fora
do formato é ignorado, com aviso. A ordem por preço vale dentro de cada página:
as páginas continuam sendo formadas pela semelhança. O valor pode ser sigiloso
(Lei 14.133/2021, art. 24) e fica só no banco do computador que hospeda o sistema,
no registro da lista mostrada (D33).

**A2a. Limitar a lista.** O operador pode ligar cinco filtros, válidos juntos. No
primeiro item de um processo, todos estão desligados:

- **Localidade da compra:** o Brasil, uma região do país, um estado ou uma região
  do Pará. A busca acontece só dentro dela.
- **Faixa de preço:** de um valor até outro, ou só um dos dois. Vale para o preço
  mostrado na linha. Faixa que não faz sentido é ignorada, com aviso.
- **Unidade:** a do item ou outra da lista fechada, com todas as grafias dela.
- **Quantidade comprada:** de um número até outro, ou só um dos dois.
- **Só homologados**, os preços com resultado publicado.

As faixas, a unidade e o filtro de homologados percorrem os 200 candidatos mais parecidos. A
lista mostrada fica registrada com os filtros que estavam ligados (D33).

Ao abrir outro item do mesmo processo pela primeira vez, a localidade e o filtro de
homologados continuam como estavam no último item. A página avisa quais ficaram
ligados e oferece tirá-los. As palavras, o preço esperado, a unidade e as faixas não
passam adiante, porque são de cada item.

**A2b. Candidatos menos parecidos.** Uma linha na lista marca onde começa a faixa
baixa de semelhança e pede para conferir a descrição. A ordem não muda.

**A3. Aceito que não entra no cálculo.** Um candidato aceito fica **fora do
cálculo**, com o motivo na linha, quando a unidade é diferente da do item
(RN16), quando o preço é só estimado, quando a contratação de origem tem
orçamento sigiloso, ou quando não há preço.

**A3a. Confirmar uma unidade equivalente.** Quando o único motivo é a unidade, o
operador pode confirmar que a descrição traz a mesma embalagem. Ele vê as duas
unidades lado a lado e escreve a justificativa, e o preço entra no cálculo. O mapa
mostra a unidade de origem e a justificativa. A confirmação pode ser desfeita, e
deixa de valer se a unidade do item mudar.

**A4. Mudar uma decisão.** Os dois botões continuam disponíveis depois da
decisão. A decisão nova substitui a anterior.

**A5. Retomar outro dia (RF40).** As decisões ficam no banco, ligadas ao item, e
não à sessão do navegador. Depois de sair, de a sessão expirar ou de entrar por
outro navegador, a triagem reabre com os carimbos e o painel como estavam.

**A6. Aceito fora da lista atual.** Depois de uma consulta reescrita, em outra
página ou com o filtro ligado, um candidato aceito antes pode não estar na lista.
Ele continua no cálculo, e a tela o mostra num bloco próprio, "Preços que você já
aceitou e não estão nesta lista", com o órgão, o preço, a unidade, a data, o edital e os botões para manter ou
descartar.

**A7. Busca sem resultado ou com falha.** Sem candidatos, a tela diz por quê: a
descrição está vazia, o índice está vazio, o período buscado não está coberto
pelo índice, o modelo ou o índice semântico estão indisponíveis, ou nenhum item
foi encontrado. Quando o preço homologado de algum candidato não pôde ser
consultado no portal a tempo, a tela avisa.

**A8. Ver só preços homologados.** O operador marca **Só homologados**, e a lista
passa a trazer só candidatos com esse preço. Para formá-la, o sistema percorre até
200 candidatos, na ordem da semelhança. O resultado de muitos deles ainda não foi
consultado no portal. A tela consulta quantos couber em três segundos, aparece, e
continua a consulta sozinha, com uma barra que mostra quantos faltam. Os preços que
chegam entram na lista quando o operador clica em **Mostrar os que chegaram**. Se o
portal não responder a algum, a barra diz quantos e oferece tentar de novo.

## O que este caso de uso ainda não faz

- Não sugere a faixa de quantidade nem o recorte geográfico de cada item: quem liga
  esses filtros é o operador (RF17).
- Não distingue produto de serviço (RF18).
- Não aponta as especificações do item que a descrição do candidato não permite
  verificar (RF21).
- O cálculo do valor estimado pelo critério escolhido e o mapa de cotação são o
  UC05.
