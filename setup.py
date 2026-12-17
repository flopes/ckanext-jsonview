# encoding: utf-8
from setuptools import setup

setup(
    name="ckanext-jsonview",
    version="0.1.0",
    description="Visualização paginada de recursos JSON grandes para o CKAN",
    license="AGPL-3.0-or-later",
    packages=["ckanext", "ckanext.jsonview"],
    namespace_packages=["ckanext"],
    include_package_data=True,
    package_data={
        "ckanext.jsonview": [
            "config_declaration.yaml",
            "templates/jsonview/*.html",
            "assets/*",
        ],
    },
    python_requires=">=3.9",
    install_requires=["ijson>=3.2"],
    entry_points={
        "ckan.plugins": [
            "json_view = ckanext.jsonview.plugin:JsonView",
        ],
    },
    zip_safe=False,
)
