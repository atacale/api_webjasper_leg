"""Cliente HTTP da API da WebJasper: autenticação, lojas e envio em lotes."""
import logging
import time
from dataclasses import dataclass
from typing import Callable, Iterator

import httpx

log = logging.getLogger(__name__)

URL_BASE = "https://api.webjasper.com.br"
TAMANHO_LOTE = 3000
TIMEOUT = 120
TENTATIVAS = 3
ESPERAS = (5, 30)  # segundos, antes da 2ª e da 3ª tentativa


class ErroWebJasper(Exception):
    """Falha na comunicação com a WebJasper (a mensagem nunca traz segredos)."""


@dataclass
class ResultadoEnvio:
    registros: int
    lotes: int
    inseridos: int
    atualizados: int


def fatiar(itens: list, tamanho: int = TAMANHO_LOTE) -> Iterator[list]:
    """Divide a lista em pedaços de até `tamanho` itens."""
    for i in range(0, len(itens), tamanho):
        yield itens[i:i + tamanho]


def _contagem(corpo, chaves: tuple[str, ...]):
    for chave in chaves:
        if chave in corpo:
            return int(float(corpo[chave]))
    return None


class ClienteWebJasper:
    def __init__(
        self,
        cnpj: str,
        usuario: str,
        senha: str,
        transport: httpx.BaseTransport | None = None,
        espera: Callable[[float], None] = time.sleep,
    ):
        self._cnpj = cnpj
        self._usuario = usuario
        self._senha = senha
        self._espera = espera
        self._token: str | None = None
        self._http = httpx.Client(
            base_url=URL_BASE, transport=transport, timeout=TIMEOUT
        )

    def autenticar(self) -> None:
        try:
            resp = self._http.post(
                f"/auth/{self._cnpj}",
                json={"usuario": self._usuario, "senha": self._senha},
            )
        except httpx.HTTPError as exc:
            raise ErroWebJasper(
                f"Falha de rede na autenticação: {type(exc).__name__}"
            ) from None
        token = None
        if resp.status_code in (200, 201):
            try:
                corpo = resp.json()
                token = corpo.get("token") if isinstance(corpo, dict) else None
            except ValueError:
                token = None
        if not token:
            raise ErroWebJasper(
                f"Falha na autenticação (status {resp.status_code})"
            )
        self._token = token

    def _cabecalho(self) -> dict[str, str]:
        if self._token is None:
            self.autenticar()
        return {"Authorization": f"Bearer {self._token}"}

    def listar_lojas(self) -> dict[str, str]:
        """Devolve cod_interno -> nome da loja."""
        resp = None
        for _ in range(2):  # a 2ª passada só ocorre após um 401
            try:
                resp = self._http.get(
                    f"/lojas/{self._cnpj}", headers=self._cabecalho()
                )
            except httpx.HTTPError as exc:
                raise ErroWebJasper(
                    f"Falha de rede ao listar lojas: {type(exc).__name__}"
                ) from None
            if resp.status_code != 401:
                break
            self.autenticar()
        try:
            dados = resp.json()["dados"]
            if resp.status_code != 200:
                raise ValueError
            return {str(l["cod_interno"]): l["loja"] for l in dados}
        except (ValueError, KeyError, TypeError):
            raise ErroWebJasper(
                f"Resposta inválida ao listar lojas (status {resp.status_code}): "
                f"{resp.text[:300]}"
            ) from None

    def _postar_lote(self, tipo: str, lote: list[dict]):
        """Um POST. Devolve (status, texto, inseridos, atualizados); contagens
        None indicam falha."""
        try:
            resp = self._http.post(
                f"/{tipo}/{self._cnpj}",
                json={tipo: {"itens": lote}},
                headers=self._cabecalho(),
            )
        except httpx.HTTPError as exc:
            return None, f"falha de rede: {type(exc).__name__}", None, None
        if resp.status_code not in (200, 201):
            return resp.status_code, resp.text, None, None
        try:
            corpo = resp.json()
            if not isinstance(corpo, dict):
                raise ValueError
            ins = _contagem(corpo, ("inseridos", "inseridas"))
            atu = _contagem(corpo, ("atualizados", "atualizadas"))
        except (ValueError, TypeError):
            return resp.status_code, resp.text, None, None
        if ins is None and atu is None:
            return resp.status_code, resp.text, None, None
        return resp.status_code, resp.text, ins or 0, atu or 0

    def _enviar_lote(self, tipo: str, numero: int, lote: list[dict]):
        reautenticou = False
        tentativa = 1
        while True:
            status, texto, ins, atu = self._postar_lote(tipo, lote)
            if status == 401 and not reautenticou:
                reautenticou = True  # não gasta tentativa
                log.warning("Token recusado; autenticando novamente.")
                self.autenticar()
                continue
            if ins is not None:
                return ins, atu
            if tentativa >= TENTATIVAS:
                raise ErroWebJasper(
                    f"Falha ao enviar {tipo}, lote {numero}: status {status}, "
                    f"resposta: {texto[:300]}"
                )
            log.warning(
                "Falha no lote %d de %s (status %s); nova tentativa.",
                numero, tipo, status,
            )
            self._espera(ESPERAS[tentativa - 1])
            tentativa += 1

    def enviar(self, tipo: str, itens: list[dict]) -> ResultadoEnvio:
        inseridos = atualizados = lotes = 0
        for numero, lote in enumerate(fatiar(itens), start=1):
            ins, atu = self._enviar_lote(tipo, numero, lote)
            inseridos += ins
            atualizados += atu
            lotes += 1
        return ResultadoEnvio(len(itens), lotes, inseridos, atualizados)
