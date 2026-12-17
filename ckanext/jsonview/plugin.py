# encoding: utf-8
"""Visualização "JSON paginado".

O ``text_view`` do CKAN baixa o arquivo inteiro no navegador e o colore de uma
vez, o que trava a aba para JSONs de alguns MB. Aqui o servidor lê o arquivo
aos poucos (ver ``paginacao.py``) e o navegador recebe uma página por vez, pela
rota de ``views.py``.
"""
from __future__ import annotations

from typing import Any

import ckan.plugins as p
import ckan.plugins.toolkit as tk
from ckan.common import CKANConfig
from ckan.lib.plugins import DefaultTranslation
from ckan.types import Context

from ckanext.jsonview import views

ignore_empty = tk.get_validator("ignore_empty")
unicode_safe = tk.get_validator("unicode_safe")
natural_number_validator = tk.get_validator("natural_number_validator")


def formatos() -> list[str]:
    return [f.lower() for f in tk.config.get("ckanext.jsonview.formats").split()]


@tk.blanket.config_declarations
class JsonView(p.SingletonPlugin, DefaultTranslation):
    p.implements(p.IConfigurer, inherit=True)
    p.implements(p.IResourceView, inherit=True)
    p.implements(p.IBlueprint)
    p.implements(p.ITranslation)

    # IConfigurer

    def update_config(self, config: CKANConfig):
        tk.add_template_directory(config, "templates")
        tk.add_resource("assets", "ckanext-jsonview")

    # ITranslation

    def i18n_domain(self) -> str:
        # O padrão do CKAN seria "ckanext-" + nome do plugin ("ckanext-json_view").
        return "ckanext-jsonview"

    # IBlueprint

    def get_blueprint(self):
        return views.jsonview

    # IResourceView

    def info(self) -> dict[str, Any]:
        return {
            "name": "json_view",
            "title": tk._("Paged JSON"),
            "default_title": "JSON",
            "icon": "code",
            # Página própria em iframe, como o text_view: assim os botões
            # "Tela cheia" e "Incorporar" do CKAN funcionam sem nada a mais.
            "iframed": True,
            "schema": {
                "caminho": [ignore_empty, unicode_safe],
                "itens_por_pagina": [ignore_empty, natural_number_validator],
            },
        }

    def can_view(self, data_dict: dict[str, Any]) -> bool:
        resource = data_dict["resource"]
        # Só arquivos enviados ao portal: o servidor os lê do disco. Ler URL
        # externa exigiria baixar o arquivo a cada página (e cuidar de SSRF).
        return (
            resource.get("format", "").lower() in formatos()
            and resource.get("url_type") == "upload"
        )

    def setup_template_variables(
        self, context: Context, data_dict: dict[str, Any]
    ) -> dict[str, Any]:
        resource = data_dict["resource"]
        package = data_dict["package"]
        view = data_dict.get("resource_view") or {}

        itens = view.get("itens_por_pagina") or tk.config.get(
            "ckanext.jsonview.itens_por_pagina"
        )
        teto = tk.config.get("ckanext.jsonview.max_itens_por_pagina")
        return {
            "jsonview_url": tk.h.url_for(
                "jsonview.pagina",
                id=package["name"],
                resource_id=resource["id"],
            ),
            "jsonview_caminho": view.get("caminho") or "",
            "jsonview_itens": min(int(itens), teto),
            "jsonview_teto": teto,
        }

    def view_template(self, context: Context, data_dict: dict[str, Any]) -> str:
        return "jsonview/json_view.html"

    def form_template(self, context: Context, data_dict: dict[str, Any]) -> str:
        return "jsonview/json_form.html"
