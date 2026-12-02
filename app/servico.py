"""Serviço agendado: python -m app.servico (laço diário + /health na porta 8080)."""
import json
import logging
import signal
import sys
import threading
from datetime import date, datetime, time, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

from app import ciclo, config, winthor
from app.cli import Banco
from app.estado import Estado
from app.registro_log import configurar_log, criar_cliente, resumo_erro

log = logging.getLogger("envio")
FUSO = ZoneInfo("America/Rio_Branco")
PORTA_HEALTH = 8080
_FATIA_SEGUNDOS = 60


def proxima_execucao(agora: datetime, horario: time) -> datetime:
    """Próximo instante (estritamente depois de `agora`) em que cai `horario`."""
    alvo = datetime.combine(agora.date(), horario, tzinfo=agora.tzinfo)
    if agora < alvo:
        return alvo
    return datetime.combine(agora.date() + timedelta(days=1), horario, tzinfo=agora.tzinfo)


def data_referencia(agora: datetime, horario: time) -> date:
    """Data de referência do ciclo: antes de `horario` o dia mais novo a enviar
    é D-2 (referência = ontem); a partir dele, D-1 (referência = hoje)."""
    if agora.time() >= horario:
        return agora.date()
    return agora.date() - timedelta(days=1)


def proxima_tentativa(agora: datetime, horario: time, ok: bool) -> datetime:
    """Instante do próximo ciclo: no horário diário após sucesso; 1 hora
    depois de uma falha."""
    if ok:
        return proxima_execucao(agora, horario)
    return agora + timedelta(hours=1)


class SituacaoSaude:
    """Resultado do último ciclo, compartilhado entre o laço e o /health."""

    def __init__(self, simulando: bool):
        self._simulando = simulando
        self._ok = True
        self._ultimo: datetime | None = None
        self._trava = threading.Lock()

    def registrar(self, ok: bool, quando: datetime) -> None:
        with self._trava:
            self._ok = ok
            self._ultimo = quando

    def responder(self) -> tuple[int, dict]:
        with self._trava:
            corpo = {"ok": self._ok,
                     "ultimo_ciclo": self._ultimo.isoformat() if self._ultimo else None,
                     "simulando": self._simulando}
            return (200 if self._ok else 503), corpo


def iniciar_health(situacao: SituacaoSaude, porta: int = PORTA_HEALTH) -> ThreadingHTTPServer:
    """Sobe o /health numa thread daemon e devolve o servidor."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.split("?")[0] != "/health":
                self.send_error(404)
                return
            status, corpo = situacao.responder()
            dados = json.dumps(corpo).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def log_message(self, *args):  # sem ruído de acesso no log
            pass

    servidor = ThreadingHTTPServer(("0.0.0.0", porta), Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


def _rodar_ciclo(cfg: config.Config, situacao: SituacaoSaude) -> bool:
    """Um ciclo com conexão própria; nunca propaga exceção. True se deu certo."""
    agora = datetime.now(FUSO)
    log.info("Iniciando ciclo de envio.")
    try:
        cliente = criar_cliente(cfg)
        estado = Estado(cfg.dir_dados / "estado.json")
        with winthor.conectar(cfg) as conn:
            resultados = ciclo.enviar_pendentes(data_referencia(agora, cfg.horario), cfg, cliente,
                                                Banco(conn), estado)
        ok = all(r.sucesso for r in resultados)
        for r in resultados:
            log.info("Dia %s: %s", r.dia, "ok" if r.sucesso else "com falhas")
        if not ok:
            log.error("Ciclo terminou com falhas; veja as mensagens acima.")
    except Exception as erro:
        ok = False
        log.error("Ciclo falhou: %s", resumo_erro(erro))
    situacao.registrar(ok, datetime.now(FUSO))
    return ok


def main() -> None:
    configurar_log()
    try:
        cfg = config.carregar()
    except ValueError as erro:
        print(erro, file=sys.stderr)
        sys.exit(2)
    situacao = SituacaoSaude(cfg.simular)
    parar = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: parar.set())
    servidor = iniciar_health(situacao)
    log.info("Serviço iniciado. Envio diário às %s (Rio Branco). Simulação: %s.",
             cfg.horario.strftime("%H:%M"), "sim" if cfg.simular else "não")
    try:
        ok = _rodar_ciclo(cfg, situacao)
        alvo = proxima_tentativa(datetime.now(FUSO), cfg.horario, ok)
        log.info("Próxima execução: %s", alvo.isoformat())
        while not parar.is_set():
            falta = (alvo - datetime.now(FUSO)).total_seconds()
            if falta > 0:
                parar.wait(min(_FATIA_SEGUNDOS, falta))
                continue
            ok = _rodar_ciclo(cfg, situacao)
            # Sucesso: próximo horário diário. Falha: nova tentativa em 1 hora.
            alvo = proxima_tentativa(datetime.now(FUSO), cfg.horario, ok)
            log.info("Próxima execução: %s", alvo.isoformat())
    except KeyboardInterrupt:
        pass
    finally:
        servidor.shutdown()
        log.info("Serviço encerrado.")


if __name__ == "__main__":
    main()
