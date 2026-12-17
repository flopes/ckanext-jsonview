"""Testes do núcleo de paginação. Não precisam do CKAN, só do ijson."""
from __future__ import annotations

import io
import json

import pytest

from ckanext.jsonview import paginacao


def arquivo(dados) -> io.BytesIO:
    if isinstance(dados, (bytes, bytearray)):
        return io.BytesIO(dados)
    return io.BytesIO(json.dumps(dados).encode("utf-8"))


LISTA = [{"id": i, "nome": f"item {i}"} for i in range(10)]


class TestDetectarCaminho:
    def test_lista_na_raiz(self):
        assert paginacao.detectar_caminho(arquivo(LISTA)) == ""

    def test_primeira_lista_de_primeiro_nivel(self):
        dados = {"meta": {"tags": [1, 2]}, "total": 10, "dados": LISTA}
        # "meta.tags" é lista, mas de segundo nível: deve ser ignorada.
        assert paginacao.detectar_caminho(arquivo(dados)) == "dados"

    def test_objeto_sem_lista(self):
        assert paginacao.detectar_caminho(arquivo({"a": 1, "b": {"c": 2}})) is None

    def test_escalar_na_raiz(self):
        assert paginacao.detectar_caminho(arquivo(42)) is None

    def test_json_invalido_no_inicio(self):
        assert paginacao.detectar_caminho(arquivo(b"{oops")) is None

    def test_arquivo_cortado_no_fim_ainda_tem_caminho(self):
        # A detecção só lê o começo: o erro aparece depois, na paginação.
        assert paginacao.detectar_caminho(arquivo(b'{"a": [1, 2')) == "a"

    def test_json_lines_nao_e_lista(self):
        assert paginacao.detectar_caminho(arquivo(b'{"a":1}\n{"a":2}\n')) is None

    def test_volta_o_arquivo_para_o_inicio(self):
        f = arquivo(LISTA)
        paginacao.detectar_caminho(f)
        assert f.tell() == 0


class TestPaginar:
    def test_primeira_pagina(self):
        p = paginacao.paginar(arquivo(LISTA), offset=0, limit=3)
        assert p.modo == "lista"
        assert p.caminho == ""
        assert [i["id"] for i in p.itens] == [0, 1, 2]
        assert p.tem_mais is True

    def test_pagina_do_meio(self):
        p = paginacao.paginar(arquivo(LISTA), offset=3, limit=3)
        assert [i["id"] for i in p.itens] == [3, 4, 5]
        assert p.tem_mais is True

    def test_ultima_pagina_exata(self):
        p = paginacao.paginar(arquivo(LISTA), offset=7, limit=3)
        assert [i["id"] for i in p.itens] == [7, 8, 9]
        assert p.tem_mais is False

    def test_alem_do_fim(self):
        p = paginacao.paginar(arquivo(LISTA), offset=50, limit=3)
        assert p.itens == []
        assert p.tem_mais is False

    def test_caminho_informado(self):
        dados = {"resposta": {"registros": LISTA}}
        p = paginacao.paginar(
            arquivo(dados), offset=0, limit=2, caminho="resposta.registros"
        )
        assert [i["id"] for i in p.itens] == [0, 1]

    def test_caminho_inexistente(self):
        with pytest.raises(paginacao.CaminhoInvalido):
            paginacao.paginar(arquivo({"a": []}), offset=0, limit=2, caminho="b")

    def test_lista_vazia_nao_e_erro(self):
        p = paginacao.paginar(arquivo({"a": []}), offset=0, limit=2, caminho="a")
        assert p.itens == [] and p.erro is None

    def test_numeros_viram_float_e_nao_decimal(self):
        p = paginacao.paginar(arquivo([{"v": 1.5}]), offset=0, limit=1)
        assert type(p.itens[0]["v"]) is float
        json.dumps(p.como_dict())  # serializável

    def test_itens_escalares(self):
        p = paginacao.paginar(arquivo([1, "a", None, True]), offset=1, limit=2)
        assert p.itens == ["a", None]

    def test_sem_lista_cai_para_trecho(self):
        p = paginacao.paginar(arquivo({"a": 1}), offset=0, limit=10)
        assert p.modo == "trecho"
        assert p.texto == '{"a": 1}'
        assert p.truncado is False

    def test_trecho_truncado(self):
        bruto = b'{"a": "' + b"x" * 100 + b'"}'
        p = paginacao.paginar(arquivo(bruto), offset=0, limit=10, limite_trecho=20)
        assert p.modo == "trecho"
        assert len(p.texto) == 20
        assert p.truncado is True

    def test_json_quebrado_no_meio_devolve_o_que_leu(self):
        bruto = b'[{"id": 0}, {"id": 1}, {"id": 2'
        p = paginacao.paginar(arquivo(bruto), offset=0, limit=10, caminho="")
        assert [i["id"] for i in p.itens] == [0, 1]
        assert p.erro

    def test_json_quebrado_no_inicio_mostra_trecho_com_erro(self):
        p = paginacao.paginar(arquivo(b"[{oops"), offset=0, limit=10, caminho="")
        assert p.modo == "trecho"
        assert p.erro
        assert p.texto == "[{oops"

    def test_utf8(self):
        p = paginacao.paginar(arquivo([{"nome": "São Gonçalo"}]), offset=0, limit=1)
        assert p.itens[0]["nome"] == "São Gonçalo"


class TestContar:
    def test_lista_de_objetos(self):
        assert paginacao.contar_itens(arquivo(LISTA), "") == 10

    def test_nao_conta_listas_aninhadas(self):
        dados = {"dados": [{"filhos": [1, 2, 3]}, [4, 5], 6]}
        assert paginacao.contar_itens(arquivo(dados), "dados") == 3

    def test_caminho_inexistente(self):
        with pytest.raises(paginacao.CaminhoInvalido):
            paginacao.contar_itens(arquivo({"a": 1}), "b")


def test_memoria_nao_cresce_com_o_arquivo():
    """Uma página do fim de uma lista grande, lida de um gerador de bytes."""

    class Fluxo(io.RawIOBase):
        """Arquivo de ~30 MB gerado sob demanda, nunca inteiro na memória."""

        def __init__(self, n):
            self._partes = self._gerar(n)
            self._buffer = b""

        @staticmethod
        def _gerar(n):
            yield b"["
            for i in range(n):
                sep = b"," if i else b""
                yield sep + json.dumps({"id": i, "texto": "x" * 200}).encode()
            yield b"]"

        def readable(self):
            return True

        def readinto(self, b):
            while len(self._buffer) < len(b):
                try:
                    self._buffer += next(self._partes)
                except StopIteration:
                    break
            n = min(len(b), len(self._buffer))
            b[:n] = self._buffer[:n]
            self._buffer = self._buffer[n:]
            return n

    n = 150_000
    p = paginacao.ler_pagina(io.BufferedReader(Fluxo(n)), "", n - 5, 10)
    assert [i["id"] for i in p.itens] == list(range(n - 5, n))
    assert p.tem_mais is False
