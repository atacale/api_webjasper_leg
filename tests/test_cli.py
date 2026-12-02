from contextlib import contextmanager
from datetime import date, datetime, timedelta

from app import cli
from app.ciclo import ResultadoDia


def _preparar(monkeypatch, chamadas):
    monkeypatch.setattr(cli, "configurar_log", lambda: None)
    monkeypatch.setattr(cli.config, "carregar", lambda: type("C", (), {"dir_dados": __import__("pathlib").Path("x")})())
    monkeypatch.setattr(cli, "criar_cliente", lambda cfg: object())

    @contextmanager
    def conectar(cfg):
        yield object()

    monkeypatch.setattr(cli.winthor, "conectar", conectar)

    def enviar_dia(dia, cfg, cliente, banco, estado, tipos, simular, **kw):
        chamadas.append((dia, kw))
        return ResultadoDia(dia, {"vendas": True})

    monkeypatch.setattr(cli.ciclo, "enviar_dia", enviar_dia)


def test_data_passada_envia_sem_registrar(monkeypatch):
    chamadas = []
    _preparar(monkeypatch, chamadas)
    ontem = datetime.now(cli.FUSO).date() - timedelta(days=1)
    assert cli.main(["--data", ontem.isoformat()]) == 0
    assert chamadas == [(ontem, {"registrar": False})]


def test_data_de_hoje_ou_futura_e_recusada_com_codigo_2(monkeypatch, capsys):
    chamadas = []
    _preparar(monkeypatch, chamadas)
    hoje = datetime.now(cli.FUSO).date()
    for dia in (hoje, hoje + timedelta(days=1)):
        assert cli.main(["--data", dia.isoformat()]) == 2
    assert chamadas == []
    assert "ainda não terminou" in capsys.readouterr().err
