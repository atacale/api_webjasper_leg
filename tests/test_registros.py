from datetime import date, datetime

import pytest

from app.registros import id_venda, montar_fornecedor, montar_produto, montar_venda

DIA = date(2026, 12, 1)


def test_id_venda():
    assert id_venda(DIA, "1", 117622) == 261201010117622
    assert id_venda(DIA, "10", 3) == 261201100000003


def test_id_venda_fora_da_faixa():
    with pytest.raises(ValueError):
        id_venda(DIA, "1", 10_000_000)
    with pytest.raises(ValueError):
        id_venda(DIA, "100", 1)


LINHA_PROD = dict(codprod=3, ean=7896089011982, descricao="CAFE PILAO 250G TRAD",
    alturam3=12.0, larguram3=14.0, comprimentom3=20.5, pesoliq=0.255,
    secao="MERCEARIA", subsecao="SECA", categoria="COMMODITIES", subcategoria="CAFE ALMOFADA",
    custofin=15.493, pvenda=18.89, pvendaatac=None, qtestger=23.0,
    dtcadastro=datetime(2011, 8, 23), cgc="12.345.678/0001-45",
    dtexclusao=None, dtinativo=None, prazoval=365)


def test_produto_completo():
    assert montar_produto(LINHA_PROD, "LOJA 01", DIA) == {
        "id_produto": 3, "ean": "7896089011982", "descricao": "CAFE PILAO 250G TRAD",
        "altura": 12.0, "largura": 14.0, "comprimento": 20.5, "peso": 0.255,
        "categoria": "COMMODITIES", "secao": "MERCEARIA", "subsecao": "SECA",
        "grupo": "COMMODITIES", "subgrupo": "CAFE ALMOFADA",
        "custo": 15.493, "preco_venda": 18.89, "preco_venda_atacado": 0,
        "margem": 17.98, "estoque": 23.0, "data_registro_produto": "2011-08-23",
        "cnpj_cpf_fornecedores": "12345678000145", "usuario_webjasper": "LOJA 01",
        "ativo": 1, "controla_validade": 1}


@pytest.mark.parametrize("ean", [None, 0])
def test_produto_sem_ean_e_descartado(ean):
    assert montar_produto({**LINHA_PROD, "ean": ean}, "LOJA 01", DIA) is None


def test_produto_ean_curto_vira_texto():
    assert montar_produto({**LINHA_PROD, "ean": 78930193.0}, "L", DIA)["ean"] == "78930193"


def test_produto_inativo_e_campos_vazios():
    r = montar_produto({**LINHA_PROD, "dtexclusao": datetime(2026, 11, 1), "alturam3": None,
                        "pvenda": 0, "prazoval": None, "cgc": None, "dtcadastro": None}, "L", DIA)
    assert (r["ativo"], r["altura"], r["margem"], r["controla_validade"]) == (0, 0, 0, 0)
    assert (r["cnpj_cpf_fornecedores"], r["data_registro_produto"]) == ("", "")


def test_produto_embalagem_inativa():
    assert montar_produto({**LINHA_PROD, "dtinativo": datetime(2026, 11, 1)}, "L", DIA)["ativo"] == 0


def test_venda():
    linha = dict(codprod=117622, qt=3.0, venda=10.17, custo_total=7.27, pvendaatac=None)
    assert montar_venda(linha, "LOJA 01", "1", DIA) == {
        "id": 261201010117622, "id_produto": 117622, "qtd_vendida": 3.0, "venda_rs": 10.17,
        "margem": 28.52, "custo": 2.4233, "preco_venda": 3.39, "preco_venda_atacado": 0,
        "usuario_webjasper": "LOJA 01", "data_registro_venda": "2026-12-01"}


def test_venda_zerada_nao_divide_por_zero():
    r = montar_venda(dict(codprod=1, qt=0, venda=0, custo_total=0, pvendaatac=None), "L", "1", DIA)
    assert (r["margem"], r["custo"], r["preco_venda"]) == (0, 0, 0)


def test_fornecedor():
    assert montar_fornecedor(dict(codfornec=4760, fornecedor=" ACME LTDA ", cgc="12.345.678/0001-45")) == {
        "id": "4760", "fornecedor": "ACME LTDA", "cnpj_cpf_fornecedor": "12345678000145"}


def test_fornecedor_sem_documento_e_descartado():
    assert montar_fornecedor(dict(codfornec=1, fornecedor="X", cgc=None)) is None


def test_ids_float_viram_int():
    assert montar_produto({**LINHA_PROD, "codprod": 3.0}, "L", DIA)["id_produto"] == 3
    linha = dict(codprod=3.0, qt=1.0, venda=2.0, custo_total=1.0, pvendaatac=None)
    r = montar_venda(linha, "L", "1", DIA)
    assert r["id_produto"] == 3 and r["id"] == 261201010000003


def test_fornecedor_id_float():
    r = montar_fornecedor(dict(codfornec=4760.0, fornecedor="X", cgc="1"))
    assert r["id"] == "4760"


def test_produto_exclusao_futura_continua_ativo():
    r = montar_produto({**LINHA_PROD, "dtexclusao": datetime(2026, 12, 2)}, "L", DIA)
    assert r["ativo"] == 1
    r = montar_produto({**LINHA_PROD, "dtinativo": datetime(2027, 1, 1)}, "L", DIA)
    assert r["ativo"] == 1


def test_produto_exclusao_no_proprio_dia_e_inativo():
    assert montar_produto({**LINHA_PROD, "dtexclusao": datetime(2026, 12, 1)}, "L", DIA)["ativo"] == 0
    assert montar_produto({**LINHA_PROD, "dtinativo": datetime(2026, 12, 1)}, "L", DIA)["ativo"] == 0
