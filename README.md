# ckanext-jsonview

Visualização **"JSON paginado"** para recursos JSON do CKAN 2.11.

O `text_view` do CKAN baixa o arquivo inteiro no navegador, reformata e colore
tudo de uma vez. Com JSON de poucos MB isso trava a aba. Aqui o **servidor** lê
o arquivo aos poucos (com [`ijson`](https://pypi.org/project/ijson/)) e o
navegador recebe uma página de itens por vez.

## O que a pessoa vê

- Itens da lista, 50 por página (20 a 500, à escolha), com primeira, anterior,
  próxima e última página e "ir para o item N".
- Cada item numa linha com um resumo; ao abrir, uma árvore cujos ramos só são
  montados quando expandidos.
- O total de itens, contado automaticamente em arquivos até 20 MB, ou com o
  botão "Contar itens" acima disso.
- Arquivo sem lista (um objeto só) ou inválido logo no início: o primeiro 1 MB
  como texto, com aviso. JSON quebrado no meio: os itens lidos até o erro, com aviso.

## Qual lista é paginada

Detectada sozinha, lendo só o começo do arquivo:

| Arquivo | Lista paginada |
|---|---|
| `[{...}, {...}]` | a raiz |
| `{"meta": {...}, "dados": [...]}` | a primeira chave de 1º nível cujo valor é lista (`dados`) |

Para outra lista, informe o **caminho** no formulário da visualização, com
pontos entre as chaves: `resposta.registros`.

## URL paginada (para outros sistemas)

```
GET /dataset/<dataset>/resource/<resource_id>/json?offset=0&limit=50[&caminho=dados][&contar=1]
```

```json
{"modo": "lista", "caminho": "dados", "offset": 0, "limit": 50,
 "itens": [...], "tem_mais": true, "total": 37000,
 "tamanho_arquivo": 9400360, "contagem_automatica": true}
```

- `total` é `null` até alguém contar (`contar=1`, que devolve só `{"caminho", "total"}`)
  ou até uma página chegar ao fim da lista. O valor fica em cache por worker até o
  arquivo mudar.
- Sem lista: `{"modo": "trecho", "texto": "...", "truncado": false, ...}`.
- Erros: `{"erro": "..."}` com 400 (parâmetro ou caminho inválido), 403 (sem
  permissão) ou 404.

As permissões são as do CKAN: o endpoint chama `package_show` e `resource_show`
como o usuário da requisição, então conjunto privado só responde a quem pode vê-lo.

## Limites conhecidos

- **Só arquivos enviados ao portal** (`url_type = upload`). JSON por link externo
  não ganha esta visualização: o servidor teria de baixar o arquivo a cada página
  e se proteger de SSRF.
- **Páginas distantes custam mais**: para chegar ao item N o servidor lê os N
  anteriores (e os descarta). Com o backend em C do ijson, a última página de um
  arquivo de 9 MB sai em ~0,15 s. Bem acima disso, vale guardar a posição no
  arquivo de cada página.
- O upload no CKAN é limitado a 10 MB por padrão (`ckan.max_resource_size`).

## Configuração

| Opção | Padrão | |
|---|---|---|
| `ckanext.jsonview.formats` | `json` | formatos atendidos, separados por espaço |
| `ckanext.jsonview.itens_por_pagina` | `50` | padrão, quando a visualização não define |
| `ckanext.jsonview.max_itens_por_pagina` | `500` | teto do `limit` |
| `ckanext.jsonview.tamanho_trecho` | `1048576` | bytes mostrados quando não há lista |
| `ckanext.jsonview.contagem_automatica_ate` | `20971520` | contar o total sozinho até este tamanho |

No `ckan.ini` deste repositório, `ckan.preview.json_formats=` (vazio) tira o JSON
do `text_view`, para que ele não volte a ser criado em recursos novos.

## Testes

O núcleo (`paginacao.py`) não depende do CKAN:

```bash
docker run --rm --entrypoint sh -e PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  -v "$PWD/ckanext-jsonview":/src:ro ckan-local:2.11.5 -c \
  'cp -r /src /tmp/ext && cd /tmp/ext && pip install -q --user -e . pytest && \
   python3 -m pytest -q -p no:cacheprovider ckanext/jsonview/tests'
```
