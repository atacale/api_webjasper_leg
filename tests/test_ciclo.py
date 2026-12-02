import json
from datetime import date

import pytest

from app.ciclo import enviar_dia, enviar_pendentes
from app.config import Config
from app.estado import Estado
from app.webjasper import ErroWebJasper, ResultadoEnvio

DIA = date(2026, 12, 1)


class ClienteDuble:
    def __init__(self):
        self.envios = []
        self.lojas = {"1": "LOJA 01", "2": "LOJA 02"}
        self.falhar_tipos = set()
        self.falha_auth = False
        self.falhar_chamadas = set()  # {(tipo, n-ésima chamada de enviar para o tipo)}
        self.chamadas = {}

    def autenticar(self):
        if self.falha_auth:
            raise ErroWebJasper("Falha na autenticação (status 401)")

    def listar_lojas(self):
        return self.lojas

    def enviar(self, tipo, itens):
        n = self.chamadas[tipo] = self.chamadas.get(tipo, 0) + 1
        if tipo in self.falhar_tipos or (tipo, n) in self.falhar_chamadas:
            raise ErroWebJasper(f"Falha ao enviar {tipo}")
        self.envios.append((tipo, itens))
        return ResultadoEnvio(len(itens), 1, len(itens), 0)


class BancoDuble:
    def __init__(self):
        self.fornecedores = [{"codfornec": 10, "fornecedor": "ACME", "cgc": "11.222.333/0001-44"}]
        self.produtos = [
            {"codprod": 1, "ean": 7891000100103, "descricao": "ARROZ"},
            {"codprod": 2, "ean": 7891000100110, "descricao": "FEIJAO"},
            {"codprod": 3, "ean": None, "descricao": "SEM EAN"},
        ]
        self.vendas = [{"codprod": 1, "qt": 2, "venda": 10.0, "custo_total": 6.0}]
        self.erro_em = set()

    def _checar(self, nome):
        if nome in self.erro_em:
            raise RuntimeError("segredo-do-banco")

    def buscar_fornecedores(self):
        self._checar("fornecedores")
        return self.fornecedores

    def buscar_produtos(self, filial, dia):
        self._checar("produtos")
        return self.produtos

    def buscar_vendas(self, filial, dia):
        self._checar("vendas")
        return self.vendas


def _config(tmp_path, simular):
    return Config(
        oracle_user="u", oracle_password="p", oracle_dsn="d", oracle_client_dir=None,
        wj_cnpj="1", wj_usuario="u", wj_senha="s", lojas=("1", "2"),
        horario=None, simular=simular,
        dir_saida=tmp_path / "saida", dir_dados=tmp_path / "dados",
    )


@pytest.fixture
def cfg(tmp_path):
    return _config(tmp_path, True)


@pytest.fixture
def cfg_real(tmp_path):
    return _config(tmp_path, False)


@pytest.fixture
def cliente():
    return ClienteDuble()


@pytest.fixture
def banco():
    return BancoDuble()


@pytest.fixture
def estado(tmp_path):
    return Estado(tmp_path / "dados" / "estado.json")


def test_envio_real_registra_estado(cfg_real, cliente, banco, estado):
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.sucesso
    assert [c[0] for c in cliente.envios] == ["fornecedores", "produtos", "produtos", "vendas", "vendas"]
    assert estado.ultimo("vendas") == DIA


def test_simulacao_grava_arquivos_e_nao_envia(cfg, cliente, banco, estado):
    r = enviar_dia(DIA, cfg, cliente, banco, estado)          # cfg.simular é True
    assert cliente.envios == [] and estado.ultimo("vendas") is None
    corpo = json.loads((cfg.dir_saida / "2026-12-01" / "vendas-1.json").read_text("utf-8"))
    assert corpo["vendas"]["itens"][0]["usuario_webjasper"] == "LOJA 01"
    assert (cfg.dir_saida / "2026-12-01" / "fornecedores.json").exists()
    assert (cfg.dir_saida / "2026-12-01" / "produtos-2.json").exists()


def test_simulacao_nao_pode_ser_desligada_pelo_argumento(cfg, cliente, banco, estado):
    enviar_dia(DIA, cfg, cliente, banco, estado, simular=False)
    assert cliente.envios == [] and estado.ultimo("vendas") is None


def test_simular_true_forca_simulacao(cfg_real, cliente, banco, estado):
    enviar_dia(DIA, cfg_real, cliente, banco, estado, simular=True)
    assert cliente.envios == [] and estado.ultimo("vendas") is None
    assert (cfg_real.dir_saida / "2026-12-01" / "vendas-1.json").exists()


def test_loja_ausente_na_webjasper_e_pulada(cfg_real, cliente, banco, estado):
    cliente.lojas = {"1": "LOJA 01"}
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.sucesso and any("2" in a for a in r.avisos)
    assert [c[0] for c in cliente.envios].count("vendas") == 1


def test_dia_sem_vendas_conta_como_enviado(cfg_real, cliente, banco, estado):
    banco.vendas = []
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado, tipos=("vendas",))
    assert r.ok == {"vendas": True} and estado.ultimo("vendas") == DIA
    assert cliente.envios == []


def test_falha_em_um_tipo_nao_impede_os_outros(cfg_real, cliente, banco, estado):
    cliente.falhar_tipos = {"produtos"}
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.ok == {"fornecedores": True, "produtos": False, "vendas": True}
    assert estado.ultimo("produtos") is None and estado.ultimo("vendas") == DIA


def test_falha_de_leitura_no_banco_marca_so_o_tipo(cfg_real, cliente, banco, estado, caplog):
    banco.erro_em = {"vendas"}
    with caplog.at_level("INFO", logger="envio"):
        r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.ok == {"fornecedores": True, "produtos": True, "vendas": False}
    assert estado.ultimo("vendas") is None and estado.ultimo("produtos") == DIA
    assert "segredo-do-banco" not in caplog.text


def test_falha_de_autenticacao_marca_todos_sem_levantar(cfg_real, cliente, banco, estado):
    cliente.falha_auth = True
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.ok == {"fornecedores": False, "produtos": False, "vendas": False}
    assert not r.sucesso and cliente.envios == []


def test_nenhuma_loja_na_webjasper_e_falha(cfg_real, cliente, banco, estado):
    cliente.lojas = {"9": "OUTRA"}
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert not any(r.ok.values()) and cliente.envios == []


def test_registros_descartados_nao_sao_enviados(cfg_real, cliente, banco, estado):
    enviar_dia(DIA, cfg_real, cliente, banco, estado, tipos=("produtos",))
    assert all(len(itens) == 2 for tipo, itens in cliente.envios)
    assert len(cliente.envios) == 2


def test_pendentes_recupera_dias(cfg_real, cliente, banco, estado):
    estado.registrar("vendas", date(2026, 11, 28))
    rs = enviar_pendentes(date(2026, 12, 2), cfg_real, cliente, banco, estado)
    assert [r.dia for r in rs if "vendas" in r.ok] == [date(2026, 11, 29), date(2026, 11, 30), date(2026, 12, 1)]
    assert [r.dia for r in rs if "fornecedores" in r.ok] == [DIA]
    assert [r.dia for r in rs if "produtos" in r.ok] == [DIA]  # retrato atual: só o último dia


def test_pendentes_nao_pula_dia_com_falha(cfg_real, cliente, banco, estado):
    estado.registrar("vendas", date(2026, 11, 28))
    banco.erro_em = {"vendas"}
    rs = enviar_pendentes(date(2026, 12, 2), cfg_real, cliente, banco, estado)
    assert estado.ultimo("vendas") == date(2026, 11, 28)
    assert [r.dia for r in rs if "vendas" in r.ok] == [date(2026, 11, 29)]


class EstadoQuebrado:
    def __init__(self, tipo_que_falha):
        self.tipo = tipo_que_falha
        self.registrados = {}

    def ultimo(self, tipo):
        return self.registrados.get(tipo)

    def registrar(self, tipo, dia):
        if tipo == self.tipo:
            raise PermissionError("sem permissão")
        self.registrados[tipo] = dia


def test_falha_ao_registrar_estado_nao_levanta_e_marca_o_tipo(cfg_real, cliente, banco, caplog):
    estado = EstadoQuebrado("produtos")
    with caplog.at_level("INFO", logger="envio"):
        r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.ok == {"fornecedores": True, "produtos": False, "vendas": True}
    assert estado.registrados == {"fornecedores": DIA, "vendas": DIA}
    assert any("produtos" in a and "registrado" in a for a in r.avisos)
    assert "sem permissão" not in caplog.text


def test_tipo_parcialmente_enviado_nao_e_registrado(cfg_real, cliente, banco, estado):
    cliente.falhar_chamadas = {("vendas", 2)}  # loja 1 envia, loja 2 falha
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.ok["vendas"] is False
    assert estado.ultimo("vendas") is None
    assert [c[1][0]["usuario_webjasper"] for c in cliente.envios if c[0] == "vendas"] == ["LOJA 01"]


def test_tipo_desconhecido_levanta_valueerror(cfg_real, cliente, banco, estado):
    with pytest.raises(ValueError):
        enviar_dia(DIA, cfg_real, cliente, banco, estado, tipos=("vendass",))
    assert cliente.envios == []


def test_simulacao_corpo_exato_sem_descartados_e_sem_escape(cfg, cliente, banco, estado):
    banco.produtos[0]["descricao"] = "AÇÚCAR"
    enviar_dia(DIA, cfg, cliente, banco, estado, tipos=("produtos",))
    texto = (cfg.dir_saida / "2026-12-01" / "produtos-1.json").read_text("utf-8")
    corpo = json.loads(texto)
    assert list(corpo) == ["produtos"] and list(corpo["produtos"]) == ["itens"]
    itens = corpo["produtos"]["itens"]
    assert [i["id_produto"] for i in itens] == [1, 2]
    assert "AÇÚCAR" in texto and "\\u00" not in texto


def test_pendentes_limite_de_sete_dias(cfg_real, cliente, banco, estado):
    estado.registrar("vendas", date(2026, 10, 1))
    rs = enviar_pendentes(date(2026, 12, 2), cfg_real, cliente, banco, estado, tipos=("vendas",))
    dias = [r.dia for r in rs]
    assert len(dias) == 7 and dias == sorted(dias)
    assert dias[0] == date(2026, 11, 25) and dias[-1] == DIA


def test_pendentes_em_simulacao_nao_altera_estado(cfg, cliente, banco, estado):
    estado.registrar("vendas", date(2026, 11, 28))
    rs = enviar_pendentes(date(2026, 12, 2), cfg, cliente, banco, estado)
    assert len(rs) == 3 and cliente.envios == []
    assert estado.ultimo("vendas") == date(2026, 11, 28)
    assert estado.ultimo("produtos") is None


def test_pendentes_loga_dias_descartados_uma_vez_por_tipo(cfg, cliente, banco, estado, caplog):
    estado.registrar("vendas", date(2026, 11, 1))  # forçado com cfg simulado: grava direto
    with caplog.at_level("INFO", logger="envio"):
        enviar_pendentes(date(2026, 12, 2), cfg, cliente, banco, estado, tipos=("vendas",))
    erros = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(erros) == 1
    msg = erros[0].getMessage()
    assert "2026-11-02" in msg and "2026-11-24" in msg and "python -m app.cli --data" in msg


def test_pendentes_sem_descartes_nao_loga_erro(cfg, cliente, banco, estado, caplog):
    estado.registrar("vendas", date(2026, 11, 28))
    with caplog.at_level("INFO", logger="envio"):
        enviar_pendentes(date(2026, 12, 2), cfg, cliente, banco, estado, tipos=("vendas",))
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_registrar_false_envia_mas_nao_registra(cfg_real, cliente, banco, estado):
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado, registrar=False)
    assert r.sucesso and len(cliente.envios) == 5
    assert estado.ultimo("vendas") is None and estado.ultimo("produtos") is None


def test_loja_com_zero_a_esquerda_na_webjasper_casa_com_config(cfg_real, cliente, banco, estado):
    cliente.lojas = {"01": "LOJA 01", "02": "LOJA 02"}
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado, tipos=("vendas",))
    assert r.sucesso and not r.avisos
    assert [c[1][0]["usuario_webjasper"] for c in cliente.envios] == ["LOJA 01", "LOJA 02"]
