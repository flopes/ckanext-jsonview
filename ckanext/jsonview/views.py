# encoding: utf-8
"""Rota que entrega uma página do JSON: a "URL que já traz o JSON paginado".

    GET /dataset/<id>/resource/<resource_id>/json
        ?offset=0     primeiro item da página (começa em 0)
        &limit=50     itens por página (teto: ckanext.jsonview.max_itens_por_pagina)
        &caminho=     lista a paginar, ex. "dados" ou "resposta.registros";
                      omitido = detectar sozinho
        &contar=1     devolve só {"total": N}; percorre o arquivo inteiro

Resposta (modo "lista"):
    {"modo": "lista", "caminho": "dados", "offset": 0, "limit": 50,
     "itens": [...], "tem_mais": true, "total": 1234 | null,
     "tamanho_arquivo": 52428800, "contagem_automatica": false}

Sem lista paginável, ``"modo": "trecho"`` com ``texto`` (começo do arquivo) e
``truncado``. Erros: ``{"erro": "..."}`` com 400, 403 ou 404.
"""
from __future__ import annotations

import json
import logging
import os
from collections import OrderedDict
from typing import Any, Optional

import ijson
from flask import Blueprint, Response

import ckan.lib.uploader as uploader
import ckan.plugins.toolkit as tk

from ckanext.jsonview import paginacao

log = logging.getLogger(__name__)

jsonview = Blueprint("jsonview", __name__)


def _resposta(dados: dict[str, Any], status: int = 200) -> Response:
    return Response(
        json.dumps(dados, ensure_ascii=False, default=str),
        status=status,
        mimetype="application/json",
    )


def _erro(mensagem: str, status: int) -> Response:
    return _resposta({"erro": mensagem}, status)


def _inteiro(nome: str, padrao: int, minimo: int, maximo: Optional[int] = None) -> int:
    bruto = tk.request.args.get(nome)
    if bruto in (None, ""):
        return padrao
    valor = int(bruto)  # ValueError tratado por quem chama
    if valor < minimo or (maximo is not None and valor > maximo):
        raise ValueError(nome)
    return valor


# Total de itens por (arquivo, versão, caminho). Contar percorre o arquivo
# inteiro; o arquivo de um recurso só muda num novo upload, que troca o mtime.
# Cada worker do uWSGI tem a sua cópia, o que basta para o caso de uso.
_TOTAIS: "OrderedDict[tuple, int]" = OrderedDict()
_MAX_TOTAIS = 256


def _chave_total(caminho_arquivo: str, caminho: str) -> tuple:
    st = os.stat(caminho_arquivo)
    return (caminho_arquivo, st.st_mtime_ns, st.st_size, caminho)


def _total_em_cache(chave: tuple) -> Optional[int]:
    total = _TOTAIS.get(chave)
    if total is not None:
        _TOTAIS.move_to_end(chave)
    return total


def _guardar_total(chave: tuple, total: int) -> None:
    _TOTAIS[chave] = total
    _TOTAIS.move_to_end(chave)
    while len(_TOTAIS) > _MAX_TOTAIS:
        _TOTAIS.popitem(last=False)


def _arquivo_do_recurso(id: str, resource_id: str) -> tuple[Optional[str], Optional[Response]]:
    """Confere permissão e devolve o caminho do arquivo no disco."""
    try:
        # resource_show/package_show aplicam as regras de acesso do CKAN
        # (conjunto privado, organização, etc.) para o usuário da requisição.
        package = tk.get_action("package_show")({}, {"id": id})
        resource = tk.get_action("resource_show")({}, {"id": resource_id})
    except tk.ObjectNotFound:
        return None, _erro(tk._("Resource not found."), 404)
    except tk.NotAuthorized:
        return None, _erro(tk._("Not authorized to see this resource."), 403)

    if resource.get("package_id") != package["id"]:
        return None, _erro(tk._("Resource not found."), 404)
    if resource.get("url_type") != "upload":
        return None, _erro(
            tk._(
                "Only files uploaded to the site can be paged; "
                "this resource points to an external URL."
            ),
            400,
        )

    caminho_arquivo = uploader.get_resource_uploader(resource).get_path(resource["id"])
    if not os.path.isfile(caminho_arquivo):
        log.warning("jsonview: arquivo ausente para o recurso %s: %s",
                    resource["id"], caminho_arquivo)
        return None, _erro(tk._("The file of this resource was not found on the server."), 404)
    return caminho_arquivo, None


def pagina(id: str, resource_id: str) -> Response:
    caminho_arquivo, falha = _arquivo_do_recurso(id, resource_id)
    if falha:
        return falha
    assert caminho_arquivo is not None

    teto = tk.config.get("ckanext.jsonview.max_itens_por_pagina")
    try:
        offset = _inteiro("offset", 0, 0)
        limit = _inteiro("limit", tk.config.get("ckanext.jsonview.itens_por_pagina"), 1, teto)
    except ValueError:
        return _erro(
            tk._("offset must be >= 0 and limit must be between 1 and {max}.").format(max=teto),
            400,
        )

    caminho: Optional[str] = tk.request.args.get("caminho")
    if caminho is not None:
        caminho = caminho.strip().strip(".")
    contar = tk.request.args.get("contar") in ("1", "true")

    tamanho = os.path.getsize(caminho_arquivo)
    limite_auto = tk.config.get("ckanext.jsonview.contagem_automatica_ate")

    try:
        with open(caminho_arquivo, "rb") as arquivo:
            if contar:
                if caminho is None:
                    caminho = paginacao.detectar_caminho(arquivo)
                    if caminho is None:
                        return _erro(tk._("The file has no list to count."), 400)
                chave = _chave_total(caminho_arquivo, caminho)
                total = _total_em_cache(chave)
                if total is None:
                    total = paginacao.contar_itens(arquivo, caminho)
                    _guardar_total(chave, total)
                return _resposta({"caminho": caminho, "total": total})

            resultado = paginacao.paginar(
                arquivo,
                offset=offset,
                limit=limit,
                caminho=caminho,
                limite_trecho=tk.config.get("ckanext.jsonview.tamanho_trecho"),
            )
    except paginacao.CaminhoInvalido:
        return _erro(
            tk._('The path "{path}" does not point to a list in this file.').format(path=caminho),
            400,
        )
    except ijson.JSONError as exc:
        return _erro(tk._("Invalid JSON: {error}").format(error=paginacao._mensagem(exc)), 400)

    dados = resultado.como_dict()
    dados["tamanho_arquivo"] = tamanho
    if resultado.modo == "lista":
        assert resultado.caminho is not None
        chave = _chave_total(caminho_arquivo, resultado.caminho)
        dados["total"] = _total_em_cache(chave)
        chegou_ao_fim = (
            not resultado.tem_mais
            and not resultado.erro
            and (resultado.itens or offset == 0)  # offset além do fim não diz o total
        )
        if dados["total"] is None and chegou_ao_fim:
            # Leu até o último item: o total sai de graça.
            dados["total"] = offset + len(resultado.itens)
            _guardar_total(chave, dados["total"])
        dados["contagem_automatica"] = tamanho <= limite_auto
    return _resposta(dados)


jsonview.add_url_rule(
    "/dataset/<id>/resource/<resource_id>/json",
    view_func=pagina,
    methods=["GET"],
)
