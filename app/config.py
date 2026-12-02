"""Leitura da configuração a partir do ambiente."""
import os
from dataclasses import dataclass, field
from datetime import time
from pathlib import Path
from typing import Mapping

_FALSOS = {"false", "0", "nao", "não", "no"}


@dataclass(frozen=True)
class Config:
    oracle_user: str
    oracle_password: str = field(repr=False)
    oracle_dsn: str
    oracle_client_dir: str | None
    wj_cnpj: str
    wj_usuario: str
    wj_senha: str = field(repr=False)
    lojas: tuple[str, ...]
    horario: time
    simular: bool
    dir_saida: Path
    dir_dados: Path


def _obrigatoria(env: Mapping[str, str], nome: str) -> str:
    valor = (env.get(nome) or "").strip()
    if not valor:
        raise ValueError(f"Variável de ambiente obrigatória ausente: {nome}")
    return valor


def _horario(texto: str) -> time:
    try:
        hora, minuto = texto.strip().split(":")
        return time(int(hora), int(minuto))
    except ValueError as erro:
        raise ValueError(f"HORARIO_ENVIO inválido (use HH:MM): {texto!r}") from erro


def carregar(env: Mapping[str, str] = os.environ) -> Config:
    """Monta a Config; levanta ValueError se faltar variável obrigatória."""
    lojas = tuple(p.strip() for p in (env.get("LOJAS") or "1,2,5,6,8").split(",") if p.strip())
    if not lojas:
        raise ValueError("LOJAS não pode ser vazia")
    simular = (env.get("SIMULAR") or "true").strip().lower() not in _FALSOS
    return Config(
        oracle_user=_obrigatoria(env, "ORACLE_USER"),
        oracle_password=_obrigatoria(env, "ORACLE_PASSWORD"),
        oracle_dsn=_obrigatoria(env, "ORACLE_DSN"),
        oracle_client_dir=(env.get("ORACLE_CLIENT_DIR") or "").strip() or None,
        wj_cnpj=_obrigatoria(env, "WEBJASPER_CNPJ"),
        wj_usuario=_obrigatoria(env, "WEBJASPER_USUARIO"),
        wj_senha=_obrigatoria(env, "WEBJASPER_SENHA"),
        lojas=lojas,
        horario=_horario(env.get("HORARIO_ENVIO") or "05:00"),
        simular=simular,
        dir_saida=Path((env.get("DIR_SAIDA") or "saida").strip()),
        dir_dados=Path((env.get("DIR_DADOS") or "dados").strip()),
    )
