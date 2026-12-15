# UC01 — Importar demanda

| | |
|---|---|
| **Ator** | Operador, o servidor do setor de licitações |
| **Requisitos** | RF42, implementado; RF01, RF15 e RF39, ainda não |
| **Regras de negócio** | RN16, unidade de fornecimento de vocabulário fechado |
| **Decisões** | Formato dos números digitados (D12, 15/12/2026); remoção de item guarda as consultas (15/12/2026) |

O caso de uso traz para o sistema os itens de um processo de contratação. Há
três caminhos previstos: importar os documentos de formalização de demanda
(RF01, com a correção do RF39), importar uma planilha (RF15) e digitar na tela
(RF42). Este documento descreve o terceiro, que é o implementado. É por ele que
os itens reais entram para a sessão de medição do tempo de triagem e para o
teste de campo. Os outros dois ganham fluxo aqui quando forem implementados.

## Pré-condição

O operador entrou no sistema com a sua conta. Toda tela exige autenticação
(RNF10).

## Fluxo principal: cadastrar processo e itens pela tela

1. O operador abre **Processos de contratação** e escolhe **Novo processo**.
2. Informa o **objeto do processo** e escolhe **Criar processo**.
3. O sistema cria o processo e abre a página dele, ainda sem itens.
4. Em **Adicionar item**, o operador informa:
   - o **nome do item**, opcional;
   - a **descrição completa**, obrigatória;
   - a **quantidade**, obrigatória, no formato brasileiro;
   - a **unidade de fornecimento**, escolhida numa lista fechada;
   - a **secretaria demandante**, opcional.
5. O operador escolhe **Adicionar item**. O sistema grava o item e o mostra na
   tabela do processo, com a quantidade escrita com vírgula e a unidade pelo
   nome.
6. O operador repete o passo 4 para cada item. Cada linha da tabela leva à
   **Triagem** daquele item, que é o UC04.

## Fluxos alternativos

**A1. Campo obrigatório vazio.** Sem objeto, descrição, quantidade ou unidade, o
sistema não grava e mostra a mensagem junto do campo, mantendo o que já foi
digitado. Espaços sozinhos contam como vazio.

**A2. Quantidade fora do formato.** A quantidade é lida no formato brasileiro:
ponto só para milhar e vírgula para a parte decimal. `1.500` é mil e quinhentos,
`1.234,50` é mil duzentos e trinta e quatro e meio, e `1,5` é um e meio. O que
não fecha com esse formato, como `1.5`, `27.00` ou `0.500`, é recusado com a
mensagem "use vírgula para os centavos e ponto só para milhar, como em
1.234,50", em vez de ser lido errado sem aviso. A quantidade também precisa ser
maior que zero e ter no máximo quatro casas decimais.

**A3. Unidade fora da lista.** A unidade vem de vocabulário fechado, com a
embalagem como unidade própria (RN16): caixa e pacote não se confundem com
unidade, e o conteúdo da embalagem vai na descrição. Um valor fora da lista é
recusado.

**A4. Editar item.** Na tabela do processo, **Editar** abre o mesmo formulário
preenchido. As mesmas regras valem, e **Salvar alterações** volta ao processo.

**A5. Remover item.** **Remover** pede confirmação e mostra a descrição do item.
Confirmado, o item sai do processo. As consultas de busca feitas na triagem dele
continuam guardadas, com uma cópia do texto do item, porque são dado da medição
do tempo de triagem.

**A6. Processo de demonstração.** Os processos marcados **Demonstração** vêm
carregados com o sistema e são só de leitura. Neles não aparece o formulário de
item, nem as ações de editar e remover, e qualquer tentativa de alterar é
recusada. A triagem dos itens continua disponível.

## O que este caso de uso não faz

- Não lê documento de demanda nem planilha. São os caminhos do RF01 e do RF15.
- Não valida a descrição contra item composto ou descrição insuficiente, nem
  confere a coerência com a dotação orçamentária. Isso é o UC02.
- Não une itens iguais vindos de secretarias diferentes. Isso é o UC03.
