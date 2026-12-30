---
tipo: pesquisa
titulo: "Arredondamento do valor estimado: casas decimais e sentido (D14, RF25)"
data: 2026-12-16
status: parcial — a norma, os manuais e o Caderno de Logística lidos não tratam de arredondamento; nenhuma literatura encontrada trata do tema; as consequências são aritmética e inferência
---

# Arredondamento do valor estimado

## 1. Contexto e perguntas

O valor estimado é o teto da contratação: proposta acima dele é desclassificada e ele nunca pode ser zero (RN05). As funções do sistema devolvem o valor exato em `Decimal`; a tela da triagem exibe duas casas com arredondamento meio-para-cima, de modo que 10,005 aparece como R$ 10,01 e um valor abaixo de meio centavo aparece como R$ 0,00 (estado do protótipo registrado em 03/11 em `docs/pesquisas/in-65-2021-metodos-do-valor-estimado.md`). O RF25 pede o valor estimado com memória de cálculo exportável. A IN SEGES/ME 65/2021 não fixa casas nem regra (D14, backlog, linha 288).

1. Há orientação oficial (TCU, AGU, manual do Compras.gov.br) sobre casas decimais e sentido do arredondamento?
2. O que muda arredondar para cima ou para baixo?

## 2. Veredito

> **Prática observada em 29/12:** nos relatórios da servidora, o banco de preços arredonda ao
> centavo mais próximo, em 268 de 268 itens com três preços, e usa o valor arredondado no total. É o
> que o sistema já faz. Ver a seção 5 de `docs/pesquisas/media-saneada-no-banco-de-precos.md`.

- **Não encontrei orientação oficial sobre arredondamento.** Procurei nos textos que li: IN 65/2021 (lida), manual de pesquisa de preços do STJ, ed. 2021 (varrido por "arredond", "casas decimais" e "centavo": nenhuma ocorrência), instrumento de padronização da AGU, fev. 2024 (varrido: só aparece "centavos" em exemplos de valor por extenso e de valores de outro contexto), página 4.3.9.3 do TCU (lida em parte). Uma busca web sobre acórdão do TCU trouxe só material alheio. **Isto não prova que não existe.** Revisto em 16/12: o Caderno de Logística de pesquisa de preços, versão 1.0 de 2024, e a 4ª edição do manual do STJ também foram varridos pelas mesmas palavras, sem nenhuma ocorrência. A seção de taxa de risco do Caderno trata de acréscimo ao valor estimado, e não de arredondamento.
- **Nenhuma literatura encontrada.** Uma busca no Consensus sobre o sentido do arredondamento de preço de referência em compras públicas devolveu 20 resultados de teoria de leilões e preço de reserva, nenhum sobre arredondamento. Efeitos de arredondamento de preço de reserva no comportamento de licitante não são tema que a busca tenha achado.
- **Há um argumento textual, na própria IN, a favor de arredondar para baixo:** no art. 6º, § 6º, o valor com base única nos sistemas oficiais "não poderá ser superior à mediana". Arredondar a mediana para cima pode violar a letra da regra; para baixo não. Vale também para o menor preço: o valor não deveria passar do menor cotado [Fonte para o § 6º; extensão ao menor preço é Inf.].
  - **Ressalva de 16/12, conferida na fonte:** o § 6º só vale quando o preço estimado sai com base única no art. 5º, I, que são os sistemas oficiais de governo, como o Painel de Preços. Os preços que o sistema traz vêm do PNCP, que são contratações similares, do art. 5º, II. Para eles o § 6º não se aplica à letra, e o argumento vale só por analogia: o teto não deveria passar do valor apurado.
- **Recomendação: duas casas decimais (centavo), para baixo (truncar), com salvaguarda para valor abaixo de R$ 0,01**, e memória de cálculo mostrando o valor exato e o arredondado (seção 6).

## 3. O que as fontes dizem

- **IN 65/2021 [Fonte, lida]:** nada sobre casas ou sentido. Art. 3º, VII: memória de cálculo do valor estimado e documentos de suporte. Art. 6º, § 6º: base única no art. 5º, I, "não poderá ser superior à mediana do item nos sistemas consultados".
- **STJ, manual de 2021 [Fonte, varrido; perguntas XVII e XVIII lidas]:** a tabela exemplo mostra valores com duas casas (R$ 77,48; R$ 72,90). O manual mostra o resultado; não diz que arredondou, nem como. É ilustração, não regra.
- **AGU, instrumento de padronização, fev. 2024 [Fonte, varrido por palavras]:** o modelo de nota técnica pede o preço estimado "R$ …. (escrever por extenso)", conforme memória de cálculo. Escrever por extenso em reais e centavos pressupõe valor em centavos [Inf.]; não traz regra de arredondamento.
- **TCU, página 4.3.9.3 [Fonte, lida em parte]:** nada sobre arredondamento.
- **Compras.gov.br, Caderno de Logística de pesquisa de preços, versão 1.0, 2024 [Fonte, varrido por "arredond", "casas decimais" e "centavo": nenhuma ocorrência].** O modelo de documento pede o valor estimado, sem regra de casas decimais.
- **Quantas casas o sistema de licitação aceita para preço unitário no edital e na proposta** (é o que importa para o teto comparável com a proposta): **não conferido.** Depende do sistema usado pelo município, que a servidora sabe (seção 7).

## 4. O que muda arredondar para cima ou para baixo

Aritmética [Inf.], sem fonte.

- **Tamanho:** com duas casas, a diferença entre os sentidos é de no máximo R$ 0,01 por unidade (meio centavo entre o arredondamento mais próximo e cada sentido). Em termos relativos: 1% num item de R$ 1,00; 10% num item de R$ 0,10; 0,01% num item de R$ 100,00.
- **Total:** o efeito multiplica pela quantidade. 10.000 unidades vezes R$ 0,01 de diferença: R$ 100,00 no total. O sentido importa mais para itens baratos e de grande quantidade; para itens caros e poucos, é desprezível.
- **Para cima:** o teto fica um pouco acima do valor calculado. Cabe mais proposta sob o teto, menor risco de licitação deserta por teto baixo; mas o teto pode passar da mediana ou do menor preço que a regra do § 6º limita, e a Administração paga até o teto, em tese, um pouco mais.
- **Para baixo:** o teto nunca passa do valor calculado: cumpre o § 6º à letra e é conservador com o dinheiro público; mas uma proposta igual ao valor calculado (por exemplo, R$ 10,005, se o sistema aceitar três casas) fica acima do teto de R$ 10,00 e é desclassificada.
- **Mais próximo (o do protótipo):** metade das vezes sobe, metade desce. Não é sempre conservador nem sempre generoso, e é a única opção que pode violar o § 6º sem que se perceba, porque o sentido do erro varia item a item.
- **Zero:** abaixo de R$ 0,005, "mais próximo" dá R$ 0,00, e abaixo de R$ 0,01, "para baixo" também dá R$ 0,00. A RN05 diz que o valor estimado nunca pode ser zero. Item de preço de fração de centavo existe em compra de insumo a granel; o caso precisa de regra própria (mais casas, ou recusar e pedir revisão da unidade).
- **Total versus unitário:** arredondar o preço unitário e multiplicar pela quantidade dá um total diferente de multiplicar o exato e arredondar o total. A diferença é até quantidade × 0,005. A decisão tem de dizer em que nível se arredonda (item, total do item, total da contratação) e usar um só.

## 5. Alternativas

**A. Duas casas, meio-para-cima (o que o protótipo exibe).**
- Prós: convenção usual de exibição, esperada por quem lê; nenhum código novo.
- Contras: erra nos dois sentidos; pode passar da mediana (§ 6º); dá R$ 0,00 para valor abaixo de meio centavo; a tela e o valor guardado divergem se a decisão não ficar escrita.
- Custo: nulo no código.

**B. Duas casas, para baixo (truncar para o centavo).**
- Prós: nunca ultrapassa o valor calculado, a mediana ou o menor preço; cumpre o § 6º à letra; simples de explicar ("desprezam-se as frações de centavo"); o sentido do erro é sempre o mesmo e dá para reproduzir.
- Contras: teto até R$ 0,0099 menor, o que pesa só em item muito barato; precisa de regra para valor menor que R$ 0,01.
- Custo: baixo (`quantize` com `ROUND_FLOOR`; teste do limite e do zero).

**C. Duas casas, para cima.**
- Prós: evita teto abaixo de um preço de mercado por fração de centavo; nunca dá zero (se o valor for positivo).
- Contras: pode violar o § 6º; paga um pouco mais.
- Custo: baixo.

**D. Manter o valor exato e exibir duas casas.**
- Prós: nenhum erro de arredondamento no cálculo; a memória de cálculo reproduz exato.
- Contras: o teto não é um valor em reais e centavos, e o edital e o mapa precisam de valor fechado; tela e documento divergem; é o que a regra de "fonte única" evita se cada lugar arredondar à sua maneira.
- Custo: médio (definir onde fechar o valor).

**E. Casas e sentido do sistema de licitação do município.**
- Prós: o teto fica comparável com a proposta no sistema que vai julgar.
- Contras: depende de informação não conferida (seção 3); varia por sistema.
- Custo: nulo no código, depende de consulta.

## 6. Recomendação e o que a mudaria

**Recomendação: alternativa B, com a regra de fonte única do projeto.**

1. Um só lugar fecha o valor (função única, `Decimal`, `quantize` com `ROUND_FLOOR` a R$ 0,01), e tela, memória de cálculo e mapa derivam dele (regra de fonte única do projeto: derive, não repita).
2. Arredondar o preço unitário estimado e calcular o total do item como unitário × quantidade, sem novo arredondamento (o total já tem duas casas). Registrar na memória o valor exato antes do arredondamento e o sentido adotado.
3. Se o valor exato for menor que R$ 0,01, não gerar teto de R$ 0,00: sinalizar o item (RN05) e pedir à servidora decisão (mais casas ou revisão da unidade de fornecimento). É decisão de regra de negócio, não de implementação, e sobe ao autor se aparecer.
4. Motivo: é a única opção que cumpre sem exceção a letra do § 6º e o espírito de teto não maior que o apurado; os efeitos colaterais (teto até um centavo menor) só pesam em item barato e de grande quantidade, e isso se verifica caso a caso.

**O que mudaria a recomendação:**
- A servidora ou o sistema do pregão exigirem outro sentido ou mais casas (alternativa E): seguir o sistema, porque o teto precisa ser comparável com a proposta lá.
- O Caderno de Logística vigente ou um acórdão do TCU orientar o contrário: seguir o oficial.
- A amostra real de itens do município mostrar muitos itens com valor abaixo de R$ 1,00 e grandes quantidades, o que tornaria a perda de até um centavo material: reavaliar C ou D para esses itens, medindo a diferença total sobre a lista real (sem versionar o dado).

## 7. Perguntas para a servidora (24/12)

Sem dado real de licitação.

1. Ao fechar o valor estimado no banco de preços e no sistema do pregão, quantas casas decimais o sistema aceita para o preço unitário e para o total? Os dois aceitam mais de duas?
2. Como a senhora arredonda hoje a média ou a mediana: pelo próprio banco, à mão, para cima, para baixo, ao centavo mais próximo?
3. O banco de preços já arredonda sozinho? Mostra o valor exato e o arredondado?
4. Já houve problema de proposta igual ao valor calculado desclassificada por fração de centavo, ou de item com preço de fração de centavo (compra a granel)?

## 8. Fontes e pendências

**Lida inteira:** IN SEGES/ME 65/2021, arts. 3º, 5º (caput) e 6º.
**Lidas em parte ou varridas por palavras:** manual de pesquisa de preços do STJ, ed. 2021; instrumento de padronização da AGU, fev. 2024; página 4.3.9.3 do portal do TCU.
**Varridos depois, em 16/12:** Caderno de Logística de pesquisa de preços do Compras.gov.br, versão 1.0 de 2024; manual do STJ, 4ª edição.
**Consensus:** uma busca (arredondamento de preço de referência e preço de reserva em compras públicas), 20 resultados, nenhum sobre arredondamento.
**Busca web:** uma, sobre arredondamento em acórdão do TCU, sem resultado útil; declarada como complementar.

Nada foi escrito em `refs.bib`.
