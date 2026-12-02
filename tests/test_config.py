from datetime import time

import pytest

from app.config import carregar

BASE = {"ORACLE_USER": "u", "ORACLE_PASSWORD": "p", "ORACLE_DSN": "h:1521/WINT",
        "WEBJASPER_CNPJ": "26554435000171", "WEBJASPER_USUARIO": "x", "WEBJASPER_SENHA": "y"}


def test_padroes():
    c = carregar(BASE)
    assert c.lojas == ("1", "2", "5", "6", "8")
    assert c.horario == time(5, 0)
    assert c.simular is True


def test_simular_false_e_lojas():
    c = carregar({**BASE, "SIMULAR": "false", "LOJAS": " 1, 10 ", "HORARIO_ENVIO": "04:30"})
    assert (c.simular, c.lojas, c.horario) == (False, ("1", "10"), time(4, 30))


def test_obrigatoria_ausente():
    with pytest.raises(ValueError, match="WEBJASPER_SENHA"):
        carregar({k: v for k, v in BASE.items() if k != "WEBJASPER_SENHA"})


def test_repr_nao_expoe_segredos():
    texto = repr(carregar({**BASE, "ORACLE_PASSWORD": "segredo-ora", "WEBJASPER_SENHA": "segredo-wj"}))
    assert "segredo-ora" not in texto and "segredo-wj" not in texto


@pytest.mark.parametrize("lojas", [",", "  "])
def test_lojas_vazia(lojas):
    with pytest.raises(ValueError, match="LOJAS"):
        carregar({**BASE, "LOJAS": lojas})
