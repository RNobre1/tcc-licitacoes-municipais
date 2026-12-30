"""Manifesto das abreviaturas e siglas do texto do TCC.

FONTE ÚNICA. Este módulo é o único lugar do repositório onde as siglas
utilizadas no texto são declaradas com suas formas por extenso, junto das
exceções explícitas e justificadas (unidades, símbolos, numerais, formatos,
identificadores e nomes próprios de métodos ou produtos).

Dele deriva automaticamente:

  - ``texto/comum/siglas-lista.tex``  (relação alfabética em LaTeX)

Nunca edite o arquivo gerado à mão: edite este manifesto e rode
``python scripts/gerar_siglas.py``. O teste ``tests/test_siglas.py`` falha se
o disco divergir do manifesto ou se o texto violar a regra de primeira menção.

Fonte normativa: UNIVERSIDADE FEDERAL DO OESTE DO PARÁ. Sistema Integrado de
Bibliotecas. Guia para a elaboração e apresentação da produção acadêmica da
Ufopa. 3. ed. rev. e atual. Santarém: Ufopa, 2025 (seções 2.8 e 3.2.9.3).
"""

from __future__ import annotations

from dataclasses import dataclass

TITULO_LISTA = "LISTA DE SIGLAS"


@dataclass(frozen=True)
class Sigla:
    """Uma sigla ou abreviatura listada nos elementos pré-textuais."""

    sigla: str
    extenso: str
    italico: bool = False
    """Indica se a forma por extenso é estrangeirismo grafado em itálico."""

    def extenso_latex(self) -> str:
        """Devolve a forma por extenso formatada para a lista em LaTeX."""
        if self.italico:
            return rf"\textit{{{self.extenso}}}"
        return self.extenso


@dataclass(frozen=True)
class Excecao:
    """Token técnico ou notacional que não integra a lista de siglas."""

    termo: str
    categoria: str
    motivo: str


# --- Siglas e abreviaturas do texto -------------------------------------------

TODAS: tuple[Sigla, ...] = (
    Sigla(
        sigla="API",
        extenso="Interface de programação de aplicações",
    ),
    Sigla(
        sigla="IA",
        extenso="Inteligência artificial",
    ),
    Sigla(
        sigla="IBGE",
        extenso="Instituto Brasileiro de Geografia e Estatística",
    ),
    Sigla(
        sigla="ICP-Brasil",
        extenso="Infraestrutura de Chaves Públicas Brasileira",
    ),
    Sigla(
        sigla="IN",
        extenso="Instrução normativa",
    ),
    Sigla(
        sigla="IR",
        extenso="Recuperação de informação",
    ),
    Sigla(
        sigla="JSON",
        extenso="JavaScript Object Notation",
        italico=True,
    ),
    Sigla(
        sigla="MAD",
        extenso="Desvio absoluto mediano",
    ),
    Sigla(
        sigla="MRR@20",
        extenso="Posto recíproco médio nos vinte primeiros",
    ),
    Sigla(
        sigla="P@10",
        extenso="Precisão nos dez primeiros resultados",
    ),
    Sigla(
        sigla="PDF",
        extenso="Portable Document Format",
        italico=True,
    ),
    Sigla(
        sigla="PNCP",
        extenso="Portal Nacional de Contratações Públicas",
    ),
    Sigla(
        sigla="Serpro",
        extenso="Serviço Federal de Processamento de Dados",
    ),
    Sigla(
        sigla="TCC",
        extenso="Trabalho de Conclusão de Curso",
    ),
)

# --- Exceções explícitas (com motivo) -----------------------------------------

EXCECOES: tuple[Excecao, ...] = (
    Excecao(
        termo="A4",
        categoria="formato",
        motivo=(
            "Formato padronizado de papel (ISO 216), em 'papel sulfite A4'; "
            "distinto do código de decisão A4."
        ),
    ),
    Excecao(
        termo="BM25",
        categoria="método",
        motivo=(
            "Nome próprio da função de ranqueamento lexical, introduzido com "
            "descrição e referência na primeira menção conforme a regra do "
            "projeto para nomes de método."
        ),
    ),
    Excecao(
        termo="C4",
        categoria="modelo",
        motivo=(
            "Nome do modelo arquitetural C4, cujos quatro níveis (contexto, "
            "contêineres, componentes e código) são explicitados na mesma frase."
        ),
    ),
    Excecao(
        termo="COSINE",
        categoria="identificador de código",
        motivo=(
            "Constante do enumerador de distância vetorial do Qdrant "
            "(Distance (COSINE)) na figura do modelo de dados."
        ),
    ),
    Excecao(
        termo="E5",
        categoria="modelo",
        motivo=(
            "Sufixo do nome próprio do modelo de representação textual "
            "multilingual-E5, introduzido com descrição e citação na primeira "
            "menção conforme a regra do projeto para nomes de método."
        ),
    ),
    Excecao(
        termo="GET",
        categoria="verbo HTTP",
        motivo="Método HTTP nas chamadas de consulta da API nas figuras de sequência.",
    ),
    Excecao(
        termo="GPT",
        categoria="produto",
        motivo=(
            "Nome próprio da família de modelos da OpenAI, em enumeração "
            "paralela a Claude e Gemini, já caracterizada como 'assistentes "
            "baseados em grandes modelos de linguagem'."
        ),
    ),
    Excecao(
        termo="HTMX",
        categoria="produto",
        motivo=(
            "Nome próprio da biblioteca de software, introduzido com sua "
            "categoria na primeira menção ('biblioteca HTMX'), em paralelo a "
            "Django, PostgreSQL e Qdrant."
        ),
    ),
    Excecao(
        termo="ICP",
        categoria="parte de sigla",
        motivo=(
            "Primeira parte da sigla ICP-Brasil, que está no manifesto; a "
            "varredura separa o termo no hífen."
        ),
    ),
    Excecao(
        termo="II",
        categoria="numeral",
        motivo=(
            "Algarismo romano empregado na numeração de incisos legais "
            "('art. 5º, II') e etapas ('TCC II')."
        ),
    ),
    Excecao(
        termo="JSONB",
        categoria="tipo de dado",
        motivo=(
            "Identificador de tipo de dado binário do PostgreSQL, derivado de "
            "JSON (no manifesto); aparece primeiro como identificador de tipo "
            "nas figuras de sequência e do modelo de dados, sendo glosado "
            "depois na prosa ('formato binário de documentos JSON')."
        ),
    ),
    Excecao(
        termo="JSONField",
        categoria="identificador de código",
        motivo=(
            "Nome de classe de campo do Django na figura do modelo de dados "
            "(RawRecord.params e payload), derivado de JSON (no manifesto)."
        ),
    ),
    Excecao(
        termo="PK",
        categoria="identificador de código",
        motivo=(
            "Marcador de chave primária (primary key) nas tabelas da figura "
            "do modelo de dados («PK»)."
        ),
    ),
    Excecao(
        termo="POST",
        categoria="verbo HTTP",
        motivo="Método HTTP na ação de decisão da figura de sequência da triagem.",
    ),
    Excecao(
        termo="SHA-256",
        categoria="método",
        motivo=(
            "Nome próprio do algoritmo criptográfico de resumo, introduzido com "
            "glosa na primeira menção ('resumo criptográfico SHA-256')."
        ),
    ),
)


def ordenadas() -> list[Sigla]:
    """Devolve as siglas em ordem alfabética (guia da UFOPA, §3.2.9.3)."""
    return sorted(TODAS, key=lambda item: item.sigla.casefold())


def por_sigla(sigla: str) -> Sigla:
    """Devolve a entrada correspondente a ``sigla``. Erro claro se não existir."""
    for item in TODAS:
        if item.sigla == sigla:
            return item
    disponiveis = ", ".join(s.sigla for s in ordenadas())
    raise KeyError(f"sigla '{sigla}' não existe no manifesto. Disponíveis: {disponiveis}")
