from datetime import date

from app.estado import Estado, dias_descartados, dias_pendentes

ONTEM = date(2026, 12, 1)

def test_sem_historico_envia_so_ontem():
    assert dias_pendentes(None, ONTEM) == [ONTEM]

def test_em_dia_nao_ha_pendencia():
    assert dias_pendentes(ONTEM, ONTEM) == []

def test_recupera_dias_perdidos_em_ordem():
    assert dias_pendentes(date(2026, 11, 28), ONTEM) == [date(2026, 11, 29), date(2026, 11, 30), ONTEM]

def test_limite_de_sete_dias():
    p = dias_pendentes(date(2026, 10, 1), ONTEM)
    assert len(p) == 7 and p[0] == date(2026, 11, 25) and p[-1] == ONTEM

def test_registrar_persiste_e_nao_retrocede(tmp_path):
    e = Estado(tmp_path / "estado.json")
    assert e.ultimo("vendas") is None
    e.registrar("vendas", ONTEM)
    e.registrar("vendas", date(2026, 11, 20))
    assert Estado(tmp_path / "estado.json").ultimo("vendas") == ONTEM

def test_arquivo_corrompido_equivale_a_vazio(tmp_path):
    (tmp_path / "estado.json").write_text("{quebrado")
    assert Estado(tmp_path / "estado.json").ultimo("vendas") is None


def test_dias_descartados_pelo_limite():
    d = dias_descartados(date(2026, 11, 20), ONTEM)
    assert d[0] == date(2026, 11, 21) and d[-1] == date(2026, 11, 24) and len(d) == 4
    assert dias_descartados(date(2026, 11, 28), ONTEM) == []
    assert dias_descartados(None, ONTEM) == []


def test_arquivo_corrompido_loga_aviso(tmp_path, caplog):
    (tmp_path / "estado.json").write_text("[1, 2]")
    with caplog.at_level("WARNING", logger="envio"):
        assert Estado(tmp_path / "estado.json").ultimo("vendas") is None
    assert any(r.levelname == "WARNING" and "ilegível" in r.getMessage() for r in caplog.records)


def test_arquivo_ausente_nao_loga_aviso(tmp_path, caplog):
    with caplog.at_level("WARNING", logger="envio"):
        Estado(tmp_path / "nao-existe.json").ultimo("vendas")
    assert not caplog.records
