import pytest

from app import winthor


class CursorDuble:
    description = [("A",)]
    arraysize = 0

    def __init__(self):
        self.executados = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, binds):
        self.executados.append(sql)

    def __iter__(self):
        return iter([(1,)])


class ConexaoDuble:
    def __init__(self):
        self.cur = CursorDuble()

    def cursor(self):
        return self.cur


def test_executar_aceita_select_e_with():
    conn = ConexaoDuble()
    assert winthor.buscar_fornecedores(conn) == [{"a": 1}]
    winthor.buscar_produtos(conn, "1", __import__("datetime").date(2026, 12, 1))  # começa com WITH
    assert len(conn.cur.executados) == 2


def test_executar_recusa_comando_que_nao_e_select(tmp_path, monkeypatch):
    (tmp_path / "ruim.sql").write_text("  delete from pcprodut", encoding="utf-8")
    monkeypatch.setattr(winthor, "_DIR_SQL", tmp_path)
    conn = ConexaoDuble()
    with pytest.raises(ValueError):
        winthor._executar(conn, "ruim.sql", {})
    assert conn.cur.executados == []
