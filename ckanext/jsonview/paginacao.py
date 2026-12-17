"""Leitura paginada de arquivos JSON grandes, sem carregar o arquivo inteiro.

Este módulo não importa o CKAN de propósito: só depende do ``ijson``, o que o
deixa testável fora do container e reaproveitável em scripts.

Vocabulário:

- **caminho**: onde está a lista a paginar, com pontos entre as chaves, no
  estilo do usuário. ``""`` é a lista na raiz (``[{...}, {...}]``); ``"dados"``
  é a lista em ``{"dados": [...]}``; ``"resposta.registros"`` desce dois níveis.
- **prefixo**: o mesmo endereço na sintaxe do ``ijson``, que sempre termina em
  ``item`` (``"item"``, ``"dados.item"``, ...).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import IO, Any, Optional

import ijson

# Lido de uma vez só quando o arquivo não tem lista paginável (ou é inválido).
TRECHO_PADRAO = 1024 * 1024


class CaminhoInvalido(ValueError):
    """O caminho pedido não aponta para uma lista dentro do arquivo."""


@dataclass
class Pagina:
    modo: str  # "lista" ou "trecho"
    caminho: Optional[str] = None
    offset: int = 0
    limit: int = 0
    itens: list[Any] = field(default_factory=list)
    tem_mais: bool = False
    texto: Optional[str] = None
    truncado: bool = False
    erro: Optional[str] = None

    def como_dict(self) -> dict[str, Any]:
        base: dict[str, Any] = {"modo": self.modo}
        if self.modo == "lista":
            base.update(
                caminho=self.caminho,
                offset=self.offset,
                limit=self.limit,
                itens=self.itens,
                tem_mais=self.tem_mais,
            )
        else:
            base.update(texto=self.texto, truncado=self.truncado)
        if self.erro:
            base["erro"] = self.erro
        return base


def _mensagem(exc: Exception) -> str:
    """Primeira linha do erro do ijson (o yajl acrescenta um desenho com seta)."""
    linhas = [l.strip() for l in str(exc).splitlines() if l.strip()]
    return linhas[0] if linhas else exc.__class__.__name__


def caminho_para_prefixo(caminho: str) -> str:
    caminho = caminho.strip().strip(".")
    return f"{caminho}.item" if caminho else "item"


def detectar_caminho(arquivo: IO[bytes]) -> Optional[str]:
    """Descobre qual lista paginar, lendo só o começo do arquivo.

    - Raiz é uma lista → ``""``.
    - Raiz é um objeto → a primeira chave de primeiro nível cujo valor é uma
      lista (``{"meta": {...}, "dados": [...]}`` → ``"dados"``).
    - Nada disso → ``None``.

    Para no primeiro achado: não percorre a lista em si. O arquivo volta para a
    posição 0 ao final.
    """
    try:
        eventos = ijson.parse(arquivo)
        for prefixo, evento, _ in eventos:
            if prefixo == "":
                if evento == "start_array":
                    return ""
                if evento != "start_map" and evento != "map_key":
                    return None  # escalar na raiz
                continue
            if evento == "start_array" and "." not in prefixo:
                return prefixo
        return None
    except ijson.JSONError:
        return None
    finally:
        arquivo.seek(0)


def ler_pagina(
    arquivo: IO[bytes], caminho: str, offset: int, limit: int
) -> Pagina:
    """Devolve ``limit`` itens da lista em ``caminho``, a partir de ``offset``.

    Lê um item a mais para saber se há próxima página sem contar o total.
    Os itens anteriores ao ``offset`` são lidos e descartados: o custo cresce
    com a página, mas a memória fica no tamanho de um item.

    Se o JSON quebrar no meio da página, devolve o que conseguiu ler e
    preenche ``erro``.
    """
    pagina = Pagina(modo="lista", caminho=caminho, offset=offset, limit=limit)
    itens = ijson.items(arquivo, caminho_para_prefixo(caminho), use_float=True)
    lidos: list[Any] = []
    try:
        # Acumula um a um (e não com list()) para guardar o que veio antes
        # de um erro de sintaxe.
        for item in itertools.islice(itens, offset, offset + limit + 1):
            lidos.append(item)
    except ijson.JSONError as exc:
        pagina.erro = f"JSON inválido: {_mensagem(exc)}"
        pagina.itens = lidos[:limit]
        return pagina
    pagina.tem_mais = len(lidos) > limit
    pagina.itens = lidos[:limit]
    return pagina


def contar_itens(arquivo: IO[bytes], caminho: str) -> int:
    """Conta os itens da lista em ``caminho``. Percorre o arquivo inteiro."""
    prefixo = caminho_para_prefixo(caminho)
    # Contar pelos eventos evita montar cada item como objeto Python.
    nivel = prefixo[: -len(".item")] if prefixo != "item" else ""
    total = 0
    encontrou = False
    for p, evento, _ in ijson.parse(arquivo):
        if p == nivel and evento == "start_array":
            encontrou = True
        elif p == prefixo and evento in (
            "start_map", "start_array", "string", "number", "boolean", "null",
        ):
            total += 1
    if not encontrou:
        raise CaminhoInvalido(caminho)
    return total


def ler_trecho(arquivo: IO[bytes], limite: int = TRECHO_PADRAO) -> Pagina:
    """Primeiros ``limite`` bytes do arquivo, como texto."""
    bruto = arquivo.read(limite + 1)
    truncado = len(bruto) > limite
    texto = bruto[:limite].decode("utf-8", errors="replace")
    return Pagina(modo="trecho", texto=texto, truncado=truncado)


def paginar(
    arquivo: IO[bytes],
    offset: int,
    limit: int,
    caminho: Optional[str] = None,
    limite_trecho: int = TRECHO_PADRAO,
) -> Pagina:
    """Ponto de entrada: escolhe o caminho (se não veio) e lê a página.

    Sem lista paginável, cai para o modo ``trecho``: os primeiros
    ``limite_trecho`` bytes como texto, que o navegador aguenta mostrar.
    """
    if caminho is None:
        caminho = detectar_caminho(arquivo)
        if caminho is None:
            return ler_trecho(arquivo, limite_trecho)

    pagina = ler_pagina(arquivo, caminho, offset, limit)
    if pagina.itens or offset > 0:
        return pagina

    if pagina.erro:
        # Quebrou antes do primeiro item: mostra o começo do arquivo para a
        # pessoa ver o que há de errado.
        arquivo.seek(0)
        trecho = ler_trecho(arquivo, limite_trecho)
        trecho.erro = pagina.erro
        return trecho

    # Lista vazia e caminho inexistente dão o mesmo resultado no
    # ijson.items; os eventos distinguem (levanta CaminhoInvalido).
    arquivo.seek(0)
    contar_itens(arquivo, caminho)
    return pagina
