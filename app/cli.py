"""Envio manual: python -m app.cli [--data AAAA-MM-DD] [--so TIPO] [--simular]."""
import argparse
import logging
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app import ciclo, config, winthor
from app.estado import Estado
from app.registros import TIPOS
from app.registro_log import configurar_log, criar_cliente, resumo_erro

log = logging.getLogger("envio")
FUSO = ZoneInfo("America/Rio_Branco")


class Banco:
    """Adaptador: as consultas do Winthor com a conexão já aberta."""

    def __init__(self, conn):
        self._conn = conn

    def buscar_fornecedores(self):
        return winthor.buscar_fornecedores(self._conn)

    def buscar_produtos(self, filial, dia):
        return winthor.buscar_produtos(self._conn, filial, dia)

    def buscar_vendas(self, filial, dia):
        return winthor.buscar_vendas(self._conn, filial, dia)


def _data(texto: str) -> date:
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"data inválida (use AAAA-MM-DD): {texto!r}")


def _argumentos(argv):
    p = argparse.ArgumentParser(prog="python -m app.cli",
                                description="Envia dados do Winthor para a WebJasper.")
    p.add_argument("--data", type=_data,
                   help="dia a enviar (AAAA-MM-DD); sem ele, envia os pendentes")
    p.add_argument("--so", choices=TIPOS, help="envia apenas este tipo")
    p.add_argument("--simular", action="store_true",
                   help="grava os arquivos em vez de enviar (força simulação)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = _argumentos(argv)
    configurar_log()
    try:
        cfg = config.carregar()
    except ValueError as erro:
        print(erro, file=sys.stderr)
        return 2
    cliente = criar_cliente(cfg)
    estado = Estado(cfg.dir_dados / "estado.json")
    hoje = datetime.now(FUSO).date()
    if args.data and args.data >= hoje:
        print(f"O dia {args.data} ainda não terminou em Rio Branco (hoje é {hoje}); "
              "informe um dia anterior.", file=sys.stderr)
        return 2
    tipos = (args.so,) if args.so else TIPOS
    simular = True if args.simular else None
    try:
        with winthor.conectar(cfg) as conn:
            banco = Banco(conn)
            if args.data:
                resultados = [ciclo.enviar_dia(args.data, cfg, cliente, banco,
                                               estado, tipos, simular,
                                               registrar=False)]
            else:
                resultados = ciclo.enviar_pendentes(hoje, cfg, cliente, banco,
                                                    estado, tipos, simular)
    except Exception as erro:
        log.error("Falha ao conectar ou executar o envio: %s", resumo_erro(erro))
        return 1
    for r in resultados:
        log.info("Dia %s: %s", r.dia, "ok" if r.sucesso else "com falhas")
    return 0 if all(r.sucesso for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
