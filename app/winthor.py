"""Leitura do Winthor (Oracle, somente SELECT)."""
from contextlib import contextmanager
from datetime import date, datetime, time
from pathlib import Path
from typing import Iterator

import oracledb

from app.config import Config

_DIR_SQL = Path(__file__).parent / "sql"
_TIMEOUT_MS = 300_000
_cliente_iniciado = False


def _iniciar_cliente(cfg: Config) -> None:
    """Ativa o modo thick (exigido pelo Oracle 11g), uma única vez por processo."""
    global _cliente_iniciado
    if _cliente_iniciado or not cfg.oracle_client_dir:
        return
    oracledb.init_oracle_client(lib_dir=cfg.oracle_client_dir)
    _cliente_iniciado = True


@contextmanager
def conectar(cfg: Config) -> Iterator[oracledb.Connection]:
    """Abre a conexão com o Winthor e a fecha ao sair do bloco."""
    _iniciar_cliente(cfg)
    conn = oracledb.connect(
        user=cfg.oracle_user, password=cfg.oracle_password, dsn=cfg.oracle_dsn
    )
    try:
        conn.call_timeout = _TIMEOUT_MS
        yield conn
    finally:
        conn.close()


def _executar(conn, arquivo: str, binds: dict) -> list[dict]:
    """Executa um .sql de app/sql com binds e devolve dicts com colunas em minúsculas."""
    sql = (_DIR_SQL / arquivo).read_text(encoding="utf-8").strip().rstrip(";")
    palavras = sql.split(None, 1)
    if not palavras or palavras[0].upper() not in ("SELECT", "WITH"):
        raise ValueError(f"Somente consultas SELECT/WITH são permitidas ({arquivo}).")
    with conn.cursor() as cur:
        cur.arraysize = 5000
        cur.execute(sql, binds)
        colunas = [c[0].lower() for c in cur.description]
        return [dict(zip(colunas, linha)) for linha in cur]


def _meia_noite(dia: date) -> datetime:
    """Bind de data como datetime à meia-noite, para a aritmética de datas do Oracle."""
    return datetime.combine(dia, time.min)


def buscar_fornecedores(conn) -> list[dict]:
    return _executar(conn, "fornecedores.sql", {})


def buscar_produtos(conn, filial: str, dia: date) -> list[dict]:
    return _executar(conn, "produtos.sql", {"filial": filial, "dia": _meia_noite(dia)})


def buscar_vendas(conn, filial: str, dia: date) -> list[dict]:
    return _executar(conn, "vendas.sql", {"filial": filial, "dia": _meia_noite(dia)})
