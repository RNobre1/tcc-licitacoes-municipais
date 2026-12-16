---
tipo: pesquisa
titulo: "Conferência das quatro fontes que o texto do TCC I ainda cita como pendentes"
data: 2026-12-15
status: concluída em 16/12/2026 — as quatro fontes lidas inteiras e citadas no texto
---

# Conferência das quatro fontes pendentes do TCC I

## Atualização de 16/12/2026

Os PDFs de Cooper (1968) e de Sauro e Lewis (2010) chegaram pelo acesso da universidade, e os dois foram lidos inteiros. As quatro pendências saíram do texto:

| # | Fonte | Onde entrou em `03-metodologia.tex` ou `04-desenvolvimento.tex` |
|---|---|---|
| 1 | Hertzum (2024) | "alongaria a tarefa, em efeito moderado", na observação do banco de preços |
| 2 | Cooper (1968) | posição esperada sob ordem aleatória da busca simulada (C31) e, também, o valor esperado nos empates de escore |
| 3 | Sauro e Lewis (2010), com Fuhr (2017, p. 35) | assimetria do tempo de tarefa e média geométrica no critério de R3; Fuhr, já citado, sustenta a média geométrica para comparação relativa |
| 4 | Yu et al. (2024) | o modelo adotado pelo sistema, como preprint |

Os quatro fichamentos e o de Motulsky et al. (2025) estão com `verificado: true`, conferidos nos PDFs da editora ou do arXiv. Motulsky ficou fora do texto: Sauro e Lewis cobrem a assimetria e a média geométrica, e Fuhr cobre a razão. O que segue abaixo é o registro de 15/12, mantido como estava.

## 1. Contexto e pergunta

O texto do TCC I tem quatro `\pendente` que pedem fonte: Hertzum (2024), Cooper (1968), a fonte da assimetria do tempo de tarefa e da média geométrica, e o artigo do Arctic-Embed 2.0. A regra do projeto é que a fonte só entra se foi lida inteira e se os metadados vêm da fonte primária. A pergunta, para cada uma: o texto integral existe e foi lido, o trecho sustenta a frase do texto, e qual é a entrada de bibliografia.

## 2. Resumo

| # | Fonte | Texto integral | Sustenta a frase do texto? | Situação |
|---|---|---|---|---|
| 1 | Hertzum (2024) | **Lido inteiro** | **Em parte:** a direção (a tarefa fica mais lenta), com efeito moderado em desvios-padrão; não dá minutos nem porcentagem | Pode entrar com a redação ajustada |
| 2 | Cooper (1968) | **Não** (acesso fechado; o Consensus não tem cópia) | Não verificável | **Não entra.** Ver a seção 4 |
| 3 | Assimetria do tempo e média geométrica | Sauro e Lewis (2010): **não**. Motulsky et al. (2025): **lido inteiro** | Motulsky sustenta média geométrica e razão; **nenhuma fonte lida sustenta a assimetria do tempo de tarefa** | Metade entra, metade espera. Ver a seção 5 |
| 4 | Arctic-Embed 2.0 | **Lido inteiro** (preprint) | Sim, para o que é o modelo; não para qualidade em português | Pode entrar como preprint, com `VERIFICAR` |

Fichamentos (todos `verificado: false`, por faltar a conferência na página da editora): `TCC/papers/hertzum-2024-pensar-alto-concorrente-ou-retrospectivo.md`, `TCC/papers/yu-2024-arctic-embed-2.md`, `TCC/papers/motulsky-2025-dados-lognormais.md`.

## 3. Hertzum (2024)

**O que a fonte diz.** Meta-análise de 29 estudos (42 comparações) entre pensar alto durante a tarefa (CTA) e depois dela (RTA). No tempo da tarefa, nove estudos e 270 usuários: efeito geral −0,43, IC 95% [−0,64; −0,21]; o sinal negativo significa tempo maior com CTA. O autor conclui que "CTA significantly prolonged tasks compared to performing them without verbalizing the thought process" (seção 4.1.2) e classifica o efeito como "moderado" (tabela 7, seção 5.1). A taxa de sucesso não muda (0,04; [−0,06; 0,14]).

**O que a fonte não diz.**
- Não dá o efeito em minutos nem em porcentagem; é 0,43 desvio-padrão.
- Não compara pensar alto com silêncio como tal: compara duas formas de pensar alto, e usa o tempo do RTA (sem falar durante a tarefa) como contraste. O autor avisa que a revisão "não é um exame da validade do pensar alto" (seção 5.4).
- Foi feita com testes de usabilidade em laboratório, avaliador presente, sites e aplicativos simples.
- A metade da frase do texto que diz que a fala "empurraria a razão a favor do sistema" é raciocínio do projeto sobre o desenho do R3 (a fala só caberia nos itens feitos como hoje). **[Inf.]** Fica sem citação.

**Redação sugerida (não aplicada):** "Pedir que ela falasse enquanto trabalha alongaria a tarefa, em efeito moderado \cite{hertzum2024thinkaloud}, e, como a fala só caberia nos itens feitos como hoje, empurraria a razão a favor do sistema."

**Entrada de bibliografia proposta**, no estilo do `refs.bib`. Campos conferidos: autor, título, periódico, ano, DOI, volume 31, número 3 (Crossref); mês de junho (data de publicação do registro). **A conferir na página da editora:** número do artigo e páginas (o registro dá "1–29", que é a contagem de páginas do artigo, não paginação do volume).

```bibtex
% VERIFICAR: número do artigo e páginas na página da ACM. Texto lido na versão
% do autor (95.249 caracteres); conferidos no registro do DOI em 15/12/2026:
% autor, título, periódico, volume, número, data e DOI.
@article{hertzum2024thinkaloud,
  author       = {Hertzum, Morten},
  title        = {Concurrent or Retrospective Thinking Aloud in Usability Tests:
                  A Meta-Analytic Review},
  journal      = {ACM Transactions on Computer-Human Interaction},
  volume       = {31},
  number       = {3},
  year         = {2024},
  month        = jun,
  doi          = {10.1145/3665327},
  keywords     = {pensar-alto, tempo-de-tarefa, avaliacao, meta-analise},
}
```

## 4. Cooper (1968)

**Situação:** o artigo é de acesso fechado na Wiley; o Consensus bloqueou a leitura ("not open access") e não há cópia aberta localizada. Pela regra, **não entra**.

**Metadados do registro do DOI (Crossref, 15/12/2026), sem texto:** COOPER, William S. Expected search length: a single measure of retrieval effectiveness based on the weak ordering action of retrieval systems. *American Documentation*, v. 19, n. 1, p. 30–41, jan. 1968. DOI 10.1002/asi.5090190108. Editor: Wiley.

**O que vale dizer sobre a fórmula do texto, sem Cooper.**
- A expressão `(N + 1)/(r + 1)` para a posição esperada do primeiro relevante, com `r` relevantes em `N` documentos em ordem aleatória, **é uma derivação do projeto**, conferida por enumeração de todas as colocações em casos pequenos (nota `busca-exata-como-linha-de-base.md`, seção 3.1). **[Inf.]**
- Ela coincide algebricamente com o que a literatura chama comprimento esperado de busca para um relevante: o número esperado de não relevantes antes do primeiro relevante é `(N − r)/(r + 1)`, e `(N − r)/(r + 1) + 1 = (N + 1)/(r + 1)`. **[Inf.]**
- O que Raghavan, Bollmann e Jung (1989) relatam de Cooper, e que já consta na nota, é a ideia de que os `r` relevantes formam `r + 1` intervalos para o nível final; o texto que li não traz a equação. A frase é de segunda mão, e só pode ser citada como "segundo Raghavan et al.".

**Opções:**

| | Opção | Prós | Contras | Custo |
|---|---|---|---|---|
| a | Obter o PDF pelo acesso institucional (Periódicos CAPES, via a conta da UFOPA) e ler | Resolve de vez; Cooper é a origem | Depende do Rafael, ou de quem tem o acesso | Baixo |
| b | Citar Raghavan et al. (1989) como fonte secundária da definição, e declarar a fórmula como derivação própria | Pode ser feito agora | Segunda mão; a leitura do artigo foi parcial (0 a 39.925 de 80.455 caracteres) e a equação não veio | Baixo |
| c | Não citar Cooper e escrever "comprimento esperado de busca" como termo, com a derivação | Nada para conferir | Perde a ascendência | Zero |

**Recomendação:** (a), e enquanto isso o `\pendente` fica. Se o acesso não vier até o fechamento do texto, (b), com a fórmula dita como derivação própria. **O que mudaria:** se o artigo, ao ser lido, definir o comprimento em outra unidade (por exemplo, o número de não relevantes e não a posição), o texto precisa dizer qual é a unidade usada, mas o texto já escreve a posição, e a conversão acima vale.

Não foi lido: Bollmann e Raghavan (1988), SIGIR, DOI 10.1145/62437.62457 (acesso aberto no registro, mas o Consensus não tem o texto); registro Crossref: BOLLMANN, P.; RAGHAVAN, V. V., "A utility-theoretic analysis of expected search length", p. 245–256, 1988.

## 5. Assimetria do tempo de tarefa e média geométrica

**Sauro e Lewis (2010)**, "Average task times in usability tests: what to report?", CHI 2010, DOI 10.1145/1753326.1753679, p. 2347–2350 (Crossref). **Sem texto integral:** o Consensus bloqueou ("not open access"), a cópia no site dos autores deu 404, e a página da ACM não foi autorizada no navegador. **Não entra.** O resumo, que só serve para conversar, diz que os tempos de tarefa em estudos de usabilidade têm assimetria positiva, que a mediana amostral é um estimador viesado da mediana populacional e que a média geométrica erra menos (13% de erro e 22% de viés a menos) em simulações com 61 tarefas de amostra grande. É a fonte certa para as duas metades do `\pendente`; falta o PDF, pelo acesso institucional.

**Motulsky, Head e Clarke (2025)**, lido inteiro. Sustenta: (i) a média geométrica estima a mediana populacional de dados lognormais melhor que a mediana amostral; (ii) o efeito entre condições se expressa como razão de médias geométricas, com intervalo assimétrico; (iii) em dados pareados, usa-se a razão por unidade, em logaritmo, com teste t de uma amostra; (iv) deve-se evitar "porcentagem de redução" e "vezes", por ambíguos. **Não sustenta** que tempo de tarefa seja assimétrico; ao contrário, **diz que é incomum que tempos ou durações sejam lognormais**, e cita a distribuição gama para tempos de espera. Isso não derruba a escolha do projeto (a razão de médias geométricas continua sendo uma razão consistente, e o gráfico de pontos confere), mas **o texto não deve afirmar "o tempo é lognormal"**. Deve dizer que se adota a razão de médias geométricas, por ser a escala natural de um efeito multiplicativo, e que se confere a forma pelo gráfico.

**Outras fontes lidas em parte, que não sustentam a frase:** Rousselet e Wilcox (2020), *Meta-Psychology*, DOI 10.15626/MP.2019.1630, lido de 0 a 39.269 de 96.203 caracteres. Trata tempos de reação (não tempo de tarefa), mostra que a mediana amostral tem viés em amostra pequena e que a mediana é "mediana-não-viesada", e conclui que nem média nem mediana bastam para comparar distribuições assimétricas. Serve como contraponto honesto, e não como fonte de apoio. Não lidos: Cordes (1993) e Rummel (2014, 2017), sem texto aberto.

**Opções:**

| | Opção | Prós | Contras | Custo |
|---|---|---|---|---|
| a | Obter Sauro e Lewis (2010) pelo acesso institucional e citá-lo para a assimetria e a média geométrica; Motulsky et al. para a razão | As duas metades com a fonte certa | Depende do acesso | Baixo |
| b | Citar só Motulsky et al. para a razão e a média geométrica, e tirar do texto a afirmação sobre a assimetria do tempo | Pode ser feito agora | O texto perde a frase sobre a cauda à direita | Baixo |
| c | Manter o `\pendente` até haver cópia de Sauro e Lewis | Nada falso no texto | O texto fica com marcador | Zero |

**Recomendação:** (a). Até lá, (c) para a assimetria e (b) para a razão: já dá para citar Motulsky et al. onde o texto diz que o efeito é uma razão de médias geométricas. **O que mudaria:** se o PDF de Sauro e Lewis mostrar que o resultado vale só para amostras grandes de tarefas (o resumo fala em "large-sample usability tasks"), a citação precisa vir com essa ressalva, porque o R3 tem cerca de 35 itens por condição.

**Entrada proposta (Motulsky et al.).** Campos do registro do Consensus (DOI, ano); volume, número e artigo a conferir na editora:

```bibtex
% VERIFICAR: volume, número e número do artigo na página da editora. Texto lido
% inteiro (116.104 caracteres). Autores e título conferem com o cabeçalho.
@article{motulsky2025lognormal,
  author       = {Motulsky, Harvey J. and Head, Trajen and Clarke, Paul B. S.},
  title        = {Analyzing Lognormal Data: A Nonmathematical Practical Guide},
  journal      = {Pharmacological Reviews},
  year         = {2025},
  doi          = {10.1016/j.pharmr.2025.100049},
  keywords     = {estatistica, media-geometrica, razao},
}
```

**Entrada de Sauro e Lewis, só para quando houver cópia** (dados do registro do DOI; nada conferido contra o PDF):

```bibtex
% VERIFICAR TUDO: sem texto lido. Registro do DOI: título "Average task times in
% usability tests", p. 2347-2350, 10/04/2010. O título completo, com o subtítulo
% "what to report?", vem do Consensus e do pedido, não da editora.
@inproceedings{sauro2010averagetasktimes,
  author       = {Sauro, Jeff and Lewis, James R.},
  title        = {Average Task Times in Usability Tests: What to Report?},
  booktitle    = {Proceedings of the SIGCHI Conference on Human Factors in Computing Systems},
  pages        = {2347--2350},
  year         = {2010},
  doi          = {10.1145/1753326.1753679},
}
```

## 6. Arctic-Embed 2.0

**O que a fonte diz.** Relatório de treino dos modelos de pesos abertos `snowflake-arctic-embed-m-v2.0` e `-l-v2.0`. O modelo médio tem 113 milhões de parâmetros sem contar os de embedding, 768 dimensões, nDCG@10 de 0,554 no MTEB Retrieval e de 0,534 no CLEF (tabela 1). Truncado a 256 dimensões, mantém 99% do MTEB (seção 3.2). Pesos em Apache 2.0.

**O que não diz.** Não avalia português: o CLEF cobre inglês, francês, italiano, alemão e espanhol (apêndice D). O português só entra no pré-treino (apêndice B). A frase do texto, "o finalista da bateria no subconjunto de ajuste", é do projeto; o artigo não a sustenta e o texto não deve citá-lo para ela.

**Natureza da fonte:** preprint no arXiv (2412.04506, v1 de 03/12/2024, atualizada em 14/12/2024); o registro do arXiv não traz referência de periódico. Não verifiquei se há edição publicada em evento.

**Redação sugerida (não aplicada):** "O sistema adota o Arctic-embed-M v2.0 \cite{yu2024arctic}, também de pesos abertos, o finalista da bateria no subconjunto de ajuste." Com uma frase sobre o que o artigo é, se o texto quiser, por exemplo: "modelo de 113 milhões de parâmetros, 768 dimensões, descrito em relatório técnico dos autores".

```bibtex
% VERIFICAR: se existe versão publicada em evento; página do arXiv. Texto lido
% inteiro (32.169 caracteres). Autores (ordem) e título conferem com o arXiv em
% 15/12/2026. Preprint, sem revisão por pares.
@misc{yu2024arctic,
  author        = {Yu, Puxuan and Merrick, Luke and Nuti, Gaurav and Campos, Daniel},
  title         = {Arctic-Embed 2.0: Multilingual Retrieval Without Compromise},
  year          = {2024},
  eprint        = {2412.04506},
  archiveprefix = {arXiv},
  doi           = {10.48550/arXiv.2412.04506},
  keywords      = {modelo-de-embedding, multilingue, preprint},
}
```

## 7. Perguntas abertas

1. Alguém com acesso institucional (Periódicos CAPES) pode baixar Cooper (1968) e Sauro e Lewis (2010)? Sem isso, as duas ficam como `\pendente`.
2. A página da ACM (Hertzum) e a da Elsevier (Motulsky) precisam ser abertas por quem pode autorizar o navegador ou à mão: número do artigo, páginas e volume.
3. Existe versão publicada do Arctic-Embed 2.0 em evento? Se existir, a entrada muda de `@misc` para `@inproceedings`.

## 8. Fontes lidas, e o quanto

Pelo Consensus (`get_full_text`), salvo indicação:

1. HERTZUM, M. Concurrent or retrospective thinking aloud in usability tests: a meta-analytic review. *ACM TOCHI*, 2024. DOI 10.1145/3665327. **Lido inteiro** (95.249 caracteres).
2. YU, P. et al. Arctic-Embed 2.0. arXiv:2412.04506. **Lido inteiro** (32.169).
3. MOTULSKY, H. J.; HEAD, T.; CLARKE, P. B. S. Analyzing lognormal data. *Pharmacological Reviews*, 2025. **Lido inteiro** (116.104).
4. ROUSSELET, G. A.; WILCOX, R. R. Reaction times and other skewed distributions. *Meta-Psychology*, 2020. **Lido em parte** (0 a 39.269 de 96.203). Não citado como apoio.

**Encontradas e não lidas (sem texto no Consensus):** Cooper (1968); Sauro e Lewis (2010), inclusive a cópia indexada em separado; Bollmann e Raghavan (1988); Church (2010), dissertação sobre modelos combinatórios para coleções com ordem fraca; Agata et al. (1998); de Vries et al. (2004); Cordes (1993); Rummel (2014, 2017).

**Metadados:** os de Hertzum, Cooper, Sauro e Lewis e Bollmann e Raghavan vêm do registro do DOI no Crossref; o do Arctic-Embed 2.0, da interface do arXiv; os de Motulsky, do cabeçalho do texto e do Consensus. Nenhum foi conferido na página da editora: a ACM não foi autorizada no navegador e não tentei de novo.

**Busca na web, em complemento:** só o Crossref, o arXiv e um pedido ao site dos autores de Sauro e Lewis (404). Nenhuma fonte do argumento veio da web.
