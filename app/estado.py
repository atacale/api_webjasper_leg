"""Estado dos dias enviados: último dia enviado por tipo, gravado em arquivo JSON."""

import json
import logging
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

log = logging.getLogger("envio")


class Estado:
    """Guarda, por tipo, a data do último dia enviado com sucesso.

    O arquivo tem o formato {"tipo": "AAAA-MM-DD"}, em UTF-8.
    Arquivo ausente ou corrompido equivale a estado vazio.
    """

    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)

    def _carregar(self) -> dict:
        try:
            texto = self.caminho.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError:
            texto = None
        try:
            if texto is None:
                raise ValueError
            dados = json.loads(texto)
            if not isinstance(dados, dict):
                raise ValueError
        except ValueError:
            log.warning("Arquivo de controle %s ilegível; será tratado como vazio.",
                        self.caminho.name)
            return {}
        return dados

    def ultimo(self, tipo: str) -> date | None:
        valor = self._carregar().get(tipo)
        if not isinstance(valor, str):
            return None
        try:
            return date.fromisoformat(valor)
        except ValueError:
            return None

    def registrar(self, tipo: str, dia: date) -> None:
        """Registra o dia enviado. Só avança: nunca retrocede a data já gravada."""
        atual = self.ultimo(tipo)
        if atual is not None and dia <= atual:
            return
        dados = self._carregar()
        dados[tipo] = dia.isoformat()
        self._gravar(dados)

    def _gravar(self, dados: dict) -> None:
        # Grava em arquivo temporário na mesma pasta e troca de forma atômica.
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        descritor, temporario = tempfile.mkstemp(
            dir=self.caminho.parent, prefix=self.caminho.name, suffix=".tmp"
        )
        try:
            with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
                json.dump(dados, arquivo, ensure_ascii=False, indent=2)
            os.replace(temporario, self.caminho)
        except BaseException:
            try:
                os.remove(temporario)
            except OSError:
                pass
            raise


def dias_pendentes(ultimo: date | None, ontem: date, limite: int = 7) -> list[date]:
    """Dias a enviar, do mais antigo ao mais novo, até `ontem`.

    Sem histórico envia só `ontem`. Com histórico, recupera os dias perdidos
    a partir do dia seguinte ao último enviado, limitado a `limite` dias.
    """
    if ultimo is None:
        return [ontem]
    inicio = max(ultimo + timedelta(days=1), ontem - timedelta(days=limite - 1))
    dias = []
    dia = inicio
    while dia <= ontem:
        dias.append(dia)
        dia += timedelta(days=1)
    return dias


def dias_descartados(ultimo: date | None, ontem: date, limite: int = 7) -> list[date]:
    """Dias pendentes que o limite corta (não serão enviados automaticamente)."""
    if ultimo is None:
        return []
    inicio_enviado = ontem - timedelta(days=limite - 1)
    dias = []
    dia = ultimo + timedelta(days=1)
    while dia < inicio_enviado:
        dias.append(dia)
        dia += timedelta(days=1)
    return dias
