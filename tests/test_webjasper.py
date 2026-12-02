import json

import httpx
import pytest

from app.webjasper import ClienteWebJasper, ErroWebJasper, ResultadoEnvio, fatiar


def montar(resposta_dados):
    """Monta um cliente com transporte simulado.

    resposta_dados(pedido, n) devolve a resposta aos POSTs de dados
    (n = número da chamada, começando em 1).
    """
    pedidos = []
    posts = []

    def handler(pedido):
        pedidos.append(pedido)
        caminho = pedido.url.path
        if caminho.startswith("/auth/"):
            return httpx.Response(200, json={"token": "T"})
        if caminho.startswith("/lojas/"):
            return httpx.Response(
                200,
                json={"dados": [{"loja": "LOJA 01", "cod_interno": "1"},
                                {"loja": "LOJA 02", "cod_interno": "2"}]},
            )
        posts.append(pedido)
        return resposta_dados(pedido, len(posts))

    cliente = ClienteWebJasper(
        "C", "x", "y",
        transport=httpx.MockTransport(handler),
        espera=lambda s: None,
    )
    return cliente, pedidos, posts


def ok(_pedido, _n):
    return httpx.Response(201, json={"inseridas": 1, "atualizadas": 0})


def test_fatiar():
    assert [len(l) for l in fatiar(list(range(6001)))] == [3000, 3000, 1]
    assert list(fatiar([])) == []


def test_autenticar_e_listar_lojas():
    cliente, pedidos, _ = montar(ok)
    assert cliente.listar_lojas() == {"1": "LOJA 01", "2": "LOJA 02"}
    assert pedidos[1].headers["authorization"] == "Bearer T"
    assert json.loads(pedidos[0].content) == {"usuario": "x", "senha": "y"}


def test_enviar_fatiado_soma_contagens():
    def resposta(pedido, _n):
        n = len(json.loads(pedido.content)["vendas"]["itens"])
        return httpx.Response(201, json={"inseridas": n, "atualizadas": 0})

    cliente, _, posts = montar(resposta)
    itens = [{"i": i} for i in range(6001)]
    r = cliente.enviar("vendas", itens)
    assert (r.registros, r.lotes, r.inseridos, r.atualizados) == (6001, 3, 6001, 0)
    assert list(json.loads(posts[0].content)) == ["vendas"]
    assert len(json.loads(posts[0].content)["vendas"]["itens"]) == 3000


def test_enviar_lista_vazia_nao_faz_post():
    cliente, _, posts = montar(ok)
    assert cliente.enviar("vendas", []) == ResultadoEnvio(0, 0, 0, 0) and posts == []


def test_grafias_masculina_e_feminina_aceitas():
    cliente, _, _ = montar(
        lambda p, n: httpx.Response(200, json={"inseridos": 2, "atualizados": 3})
    )
    r = cliente.enviar("produtos", [{}])
    assert (r.inseridos, r.atualizados) == (2, 3)


def test_falha_passageira_e_repetida():
    def resposta(_p, n):
        if n == 1:
            return httpx.Response(500, text="erro interno")
        return httpx.Response(201, json={"inseridos": 1, "atualizados": 0})

    cliente, _, posts = montar(resposta)
    assert cliente.enviar("produtos", [{}]).lotes == 1 and len(posts) == 2


def test_esperas_entre_tentativas():
    esperas = []
    cliente, _, _ = montar(lambda p, n: httpx.Response(500, text="x"))
    cliente._espera = esperas.append
    with pytest.raises(ErroWebJasper):
        cliente.enviar("produtos", [{}])
    assert esperas == [5, 30]


def test_200_com_corpo_de_erro_e_falha():
    cliente, _, posts = montar(
        lambda p, n: httpx.Response(200, json={"retornos": {"mensagem": "erro"}})
    )
    with pytest.raises(ErroWebJasper):
        cliente.enviar("produtos", [{}])
    assert len(posts) == 3


def test_corpo_nao_json_e_falha():
    cliente, _, _ = montar(lambda p, n: httpx.Response(200, text="<html>"))
    with pytest.raises(ErroWebJasper):
        cliente.enviar("produtos", [{}])


def test_401_reautentica_uma_vez():
    def resposta(_p, n):
        if n == 1:
            return httpx.Response(401, json={"erro": "token expirado"})
        return httpx.Response(201, json={"inseridos": 1, "atualizados": 0})

    cliente, pedidos, _ = montar(resposta)
    cliente.enviar("produtos", [{}])
    caminhos = [p.url.path for p in pedidos]
    assert caminhos == ["/auth/C", "/produtos/C", "/auth/C", "/produtos/C"]


def test_erro_nao_vaza_segredo():
    cliente, _, _ = montar(lambda p, n: httpx.Response(500, text="falhou"))
    with pytest.raises(ErroWebJasper) as e:
        cliente.enviar("produtos", [{}])
    assert "y" not in str(e.value).split() and "T" not in str(e.value).split()
    assert "Bearer" not in str(e.value)
    assert "produtos" in str(e.value) and "500" in str(e.value)


def test_contagem_aceita_decimal_e_texto():
    from app.webjasper import _contagem
    assert _contagem({"inseridos": "12.0"}, ("inseridos",)) == 12
    assert _contagem({"inseridos": 12.0}, ("inseridos",)) == 12
