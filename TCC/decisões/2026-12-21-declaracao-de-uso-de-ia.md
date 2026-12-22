---
tipo: decisão
data: 2026-12-21
status: aceita
tags: [etica, declaracao-de-ia, texto, repositorio, norma]
---

# O uso de IA é declarado no texto, e a regra do repositório muda

## Contexto

O trabalho usa assistentes de IA, ao menos desde agosto de 2026: na redação do texto, na
programação, nos scripts de medição e análise e na busca e leitura de
literatura. As ideias, as decisões de método e de escopo, o protocolo de
avaliação, a interpretação dos resultados e os julgamentos às cegas são do
autor, que revisa o que fica e confere cada referência na fonte.

Até 21/12, o repositório público não mencionava IA, por escolha do autor de
16/08. A decisão de 15/10 sobre os veículos de publicação já separava essa
escolha da honestidade acadêmica na submissão: declarar onde o veículo exigir,
com descrição honesta e específica
([[2026-10-15-veiculos-de-publicacao]]).

Em 21/12, a orientadora avisou por mensagem que há regulamentação para o ensino
superior e que o autor deve verificar como declarar o uso. Ela disse imaginar
que ele não esteja só copiando e colando. A norma foi lida nos artigos citados
abaixo, e não por inteiro, e a investigação está em
`docs/pesquisas/declaracao-de-uso-de-ia.md`. A Resolução veio da cópia oficial
do MEC; a Portaria, da cópia da ABMES com o cabeçalho do DOU, até a busca do
DOU voltar a funcionar.

O que a norma diz, nos artigos lidos:

- **Resolução CNE/CP nº 1, de 11/11/2026**, em vigor desde a publicação. O
  art. 28 manda declarar o uso de IA na pesquisa científica sempre que a
  contribuição for relevante para a elaboração de textos, a análise de dados, a
  revisão bibliográfica, a programação ou outras etapas; a autoria e a
  responsabilidade ficam com o pesquisador. O art. 10, § 1º, põe no estudante a
  responsabilidade pela verificação, a transparência quanto ao uso e a autoria
  compatível com a contribuição humana. O art. 27 manda cada instituição criar
  política própria, com prazo de doze meses (art. 46).
- **Portaria Capes nº 494, de 10/12/2026.** Vale para a pós-graduação e não
  vincula o TCC de graduação, mas serve de régua: o art. 14 pede declarar no
  próprio trabalho os sistemas usados e a finalidade, e o art. 30 veda a IA que
  substitua ou oculte a participação intelectual substancial do autor.
- **UFOPA:** nenhuma política de IA encontrada em duas buscas. Isso não prova
  que não exista.

## Opções consideradas

| Opção | Prós | Contras |
|---|---|---|
| A. Declarar no texto, nomeando a ferramenta, as finalidades e o que é do autor, e mudar a regra do repositório | Cumpre o art. 28 da Resolução e a régua da Capes; o texto e o repositório dizem a mesma coisa; a banca lê o que de fato aconteceu | O uso de IA fica público no repositório |
| B. Declaração genérica, sem nomear a ferramenta | Menos exposição | Não atende ao que a Portaria pede (sistema e finalidade); descrever de menos é tão problemático quanto não declarar |
| C. Não declarar | Nenhum | Contraria a Resolução, se o TCC conta como pesquisa científica, e a orientação recebida |

## Decisão

**Escolhida:** A, decidida pelo autor em 21/12.

- O texto do TCC traz uma declaração de uso de IA com os sistemas usados, o
  período, as finalidades nas quatro categorias do art. 28 e nas demais que
  existirem, o que é do autor, a revisão e a conferência de referências que
  ele faz e a responsabilidade integral dele.
- A declaração tem de bater com a prática real e com o histórico do projeto
  (git, notas de sessão, decisões). Nenhum percentual entra sem medição.
- `texto/`, `docs/`, o `README.md` e as notas do vault podem mencionar o uso de
  IA quando ele for relevante.
- Continua igual: os commits têm autoria única do autor, sem trailer de
  coautoria; os arquivos de configuração de assistentes seguem fora do
  versionamento; o código não marca quem escreveu o quê.

**Local da declaração no texto: subseção da metodologia, confirmada pelo autor
em 21/12.** O guia da UFOPA não prevê elemento próprio para isso, e a subseção
descreve como o trabalho foi feito sem criar elemento novo fora da norma. Se a
UFOPA ou o curso tiverem modelo, segue-se o da instituição.

**Quando entra: antes da reunião de 22/12, decidido pelo autor em 21/12**, para
a orientadora já ver a declaração no PDF de entrega. Os fatos vieram do
histórico e das respostas do autor no mesmo dia: parte do código foi escrita à
mão por ele, com um agente no papel de tutor; a leitura integral das fontes foi
feita com apoio da IA, e a dele acontece antes da versão final; o texto é
redigido em rascunho pela IA e revisado, ajustado e aprovado por ele. A pedido
dele, a declaração também diz que documentos reais da prefeitura passaram por
essas ferramentas.

**Revisão do mesmo dia, depois de o autor ler o PDF:** ele pediu que o texto
não mencionasse o tutor e dissesse só que ele escreve à mão parte do código. Os
testes que o tutor escrevia continuam declarados, porque a frase da programação
passou a dizer que agentes implementaram a maior parte dos testes automatizados;
antes ela dizia que os testes eram definidos pelo autor, o que descrevia de mais
a parte dele.

## Justificativa

A Resolução é a norma vigente e cobre exatamente os usos que o trabalho tem. A
hipótese de que um TCC de *Design Science Research* é "pesquisa científica" no
sentido do art. 28 ainda não foi confirmada pela instituição; mesmo sem ela, a
orientação pediu a declaração, e a Portaria da Capes dá o formato mínimo.
Manter o repositório calado enquanto o texto declara criaria duas versões do
mesmo fato.

## Consequência

- O registro do uso de IA fica público no repositório, em troca de coerência
  entre o texto, o repositório e o que o autor diz à orientação.
- A declaração entrou no texto em 21/12, na subseção "Uso de inteligência
  artificial" da metodologia, com teste em `tests/test_declaracao_de_ia.py`. O
  que a orientadora disser em 22/12 entra como revisão.
- O `README.md` ganha uma seção curta que aponta para a declaração.
- A tabela de decisões firmes de `docs/projeto.md` ganha uma linha.
- Ficam abertos no backlog: conferir a norma da UFOPA, a literatura sobre
  declaração de uso, o modelo de declaração da Capes (art. 39 da Portaria) e a
  política de cada periódico antes de submeter.

## Critério de revisão

- A UFOPA ou o curso publicarem política ou modelo de declaração.
- A orientadora objetar à forma ou ao local da declaração.
- A Capes editar o modelo de declaração previsto no art. 39 da Portaria 494.
- O fim do prazo de adequação das instituições, por volta de 12/11/2027.

## Documentos reais lidos pelas ferramentas, decidido na noite de 21/12

O autor decidiu só declarar, sem anonimizar antes. Documento real novo continua
podendo passar pelas ferramentas como está, e a declaração do texto já diz que
os documentos da prefeitura passaram por elas. O orçamento sigiloso continua
nunca passando. O ponto não vai à orientação.

- **Alternativas recusadas:**
  - anonimizar à mão antes, apagando nome, CPF, assinatura, telefone e e-mail
    de pessoas e mantendo o conteúdo técnico;
  - não passar mais documento real, só versão sintética.
- **Risco aceito:** alguém apontar a vedação do glossário da Resolução CNE/CP
  nº 1/2026, que no uso individual de IA veda pôr dado pessoal de terceiros em
  plataforma externa.
- **Critério de revisão:**
  - a UFOPA publicar política própria;
  - a orientação levantar o ponto.

## Adendo de 22/12: a orientação viu a declaração

O autor mostrou a declaração na reunião de 22/12. A orientação considerou o
tamanho adequado, cerca de uma página, e o conteúdo suficiente: a declaração
diz o que foi usado e de que forma, que é o que a resolução pede.

- **Posição.** A declaração fica por ora na última seção da metodologia. A
  resolução não diz onde ela vai, e o autor não achou orientação da UFOPA. Para
  a orientação, a metodologia é o lugar mais lógico. Um capítulo próprio ou a
  introdução não caberiam.
- **A instituição.** A UFOPA ainda não tem política de uso de IA. Segundo a
  orientação, fazer essa política é meta da Pró-Reitoria de Planejamento
  (Proplan) para 2027.
- **Critério de revisão acrescentado:** mudar a posição se, até a defesa, a
  instituição publicar orientação sobre ela.

## Backlinks

- [[2026-10-15-veiculos-de-publicacao]]
- `docs/pesquisas/declaracao-de-uso-de-ia.md`
