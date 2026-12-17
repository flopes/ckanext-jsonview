# encoding: utf-8
from setuptools import setup

setup(
    name="ckanext-jsonview",
    version="0.2.0",
    description="Paged view of large JSON resources for CKAN",
    long_description=open("README.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    author="Fernando Lopes",
    url="https://github.com/flopes/ckanext-jsonview",
    keywords="CKAN JSON view pagination",
    classifiers=[
        "Framework :: CKAN",
        "Programming Language :: Python :: 3",
    ],
    license="AGPL-3.0-or-later",
    packages=["ckanext", "ckanext.jsonview"],
    namespace_packages=["ckanext"],
    include_package_data=True,
    package_data={
        "ckanext.jsonview": [
            "config_declaration.yaml",
            "templates/jsonview/*.html",
            "assets/*",
            "i18n/*.pot",
            "i18n/*/LC_MESSAGES/*.po",
            "i18n/*/LC_MESSAGES/*.mo",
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
