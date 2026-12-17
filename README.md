# ckanext-jsonview

**English** · [Português](README.pt-BR.md)

A **"Paged JSON"** view for JSON resources in CKAN 2.11.

CKAN's `text_view` downloads the whole file in the browser, then reformats and
highlights it all at once. With a JSON file of a few MB that freezes the tab.
Here the **server** reads the file incrementally (with
[`ijson`](https://pypi.org/project/ijson/)) and the browser receives one page of
items at a time.

## What users see

- The items of the list, 50 per page (20 to 500, user's choice), with first,
  previous, next and last page, and "go to item N".
- One line per item with a summary; once opened, a tree whose branches are only
  built when expanded.
- The total number of items, counted automatically for files up to 20 MB, or
  with the "Count items" button above that.
- A file without a list (a single object), or invalid right at the start: the
  first 1 MB as text, with a notice. JSON broken halfway: the items read up to
  the error, with a notice.

## Which list is paged

Detected automatically, reading only the beginning of the file:

| File | Paged list |
|---|---|
| `[{...}, {...}]` | the root |
| `{"meta": {...}, "data": [...]}` | the first top-level key whose value is a list (`data`) |

For another list, fill in the **path** in the view form, with dots between the
keys: `response.records`.

## Paged URL (for other systems)

```
GET /dataset/<dataset>/resource/<resource_id>/json?offset=0&limit=50[&caminho=data][&contar=1]
```

```json
{"modo": "lista", "caminho": "data", "offset": 0, "limit": 50,
 "itens": [...], "tem_mais": true, "total": 37000,
 "tamanho_arquivo": 9400360, "contagem_automatica": true}
```

- `caminho` is the path of the list; `contar=1` asks for the item count.
- `total` is `null` until someone counts (`contar=1`, which returns only
  `{"caminho", "total"}`) or until a page reaches the end of the list. The value
  is cached per worker until the file changes.
- No list: `{"modo": "trecho", "texto": "...", "truncado": false, ...}`.
- Errors: `{"erro": "..."}` with 400 (invalid parameter or path), 403 (not
  authorized) or 404. The message follows the site language.

Permissions are CKAN's own: the endpoint calls `package_show` and
`resource_show` as the requesting user, so a private dataset only answers to
those who can see it.

## Known limits

- **Uploaded files only** (`url_type = upload`). JSON linked from an external
  URL does not get this view: the server would have to download the file for
  every page and guard against SSRF.
- **Far pages cost more**: to reach item N the server reads (and discards) the N
  items before it. With ijson's C backend, the last page of a 9 MB file takes
  ~0.15 s. Well beyond that, it would pay off to store the file offset of each
  page.
- CKAN limits uploads to 10 MB by default (`ckan.max_resource_size`).

## Installation

```bash
pip install -e /path/to/ckanext-jsonview
```

In `ckan.ini`, add `json_view` to `ckan.plugins` and, so that new resources get
the view, to `ckan.views.default_views`. Existing resources get the view with:

```bash
ckan -c /etc/ckan/ckan.ini views create json_view
```

To keep JSON from also getting the `text_view` on new resources, set
`ckan.preview.json_formats=` (empty) in `ckan.ini`.

## Configuration

| Option | Default | |
|---|---|---|
| `ckanext.jsonview.formats` | `json` | handled formats, separated by spaces |
| `ckanext.jsonview.itens_por_pagina` | `50` | default, when the view does not set one |
| `ckanext.jsonview.max_itens_por_pagina` | `500` | upper bound of `limit` |
| `ckanext.jsonview.tamanho_trecho` | `1048576` | bytes shown when there is no list |
| `ckanext.jsonview.contagem_automatica_ate` | `20971520` | count the total automatically up to this size |

Colors come from the CSS variables `--jsonview-cor` and `--jsonview-cor-escura`,
which the site theme can redefine.

## Translations

The extension's texts are in English and are translated by CKAN's i18n. A
Brazilian Portuguese translation ships with the package
(`ckanext/jsonview/i18n`).

The JavaScript texts are served by CKAN from files it generates under
`ckan.storage_path`. `ckan run` generates them on start; under uWSGI or gunicorn
(the official Docker images, for instance) run, after installing or updating
the extension:

```bash
ckan -c /etc/ckan/ckan.ini translation js
```

To add a language (`es` in the example) or update the catalogs after changing
texts, with CKAN installed (the `ckan` extractor reads the Jinja templates):

```bash
pybabel extract -F babel.cfg -o ckanext/jsonview/i18n/ckanext-jsonview.pot .
pybabel init   -D ckanext-jsonview -i ckanext/jsonview/i18n/ckanext-jsonview.pot \
               -d ckanext/jsonview/i18n -l es      # new language
pybabel update -D ckanext-jsonview -i ckanext/jsonview/i18n/ckanext-jsonview.pot \
               -d ckanext/jsonview/i18n            # existing languages
pybabel compile -D ckanext-jsonview -d ckanext/jsonview/i18n
```

## Tests

The core (`paginacao.py`) does not depend on CKAN:

```bash
docker run --rm --entrypoint sh -e HOME=/tmp -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  -v "$PWD":/src:ro ckan/ckan-base:2.11.5 -c \
  'cp -r /src /tmp/ext && cd /tmp/ext && pip install -q --user -e . pytest && \
   python3 -m pytest -q -p no:cacheprovider ckanext/jsonview/tests'
```

## License

[AGPL-3.0-or-later](LICENSE), the same as CKAN.
