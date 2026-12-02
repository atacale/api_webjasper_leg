"""Configuração de log compartilhada pelos pontos de entrada."""
import logging


def configurar_log() -> None:
    """Log INFO em português; httpx/httpcore ficam em WARNING para não
    imprimir as URLs das requisições (que contêm o CNPJ)."""
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    for nome in ("httpx", "httpcore"):
        logging.getLogger(nome).setLevel(logging.WARNING)


def criar_cliente(cfg):
    """Cliente WebJasper a partir da Config (compartilhado por cli e servico)."""
    from app.webjasper import ClienteWebJasper
    return ClienteWebJasper(cfg.wj_cnpj, cfg.wj_usuario, cfg.wj_senha)


def resumo_erro(erro: BaseException) -> str:
    """Nome do tipo do erro e, se for erro do Oracle, o código (ex.: ORA-12541).
    Nunca inclui a mensagem completa."""
    nome = type(erro).__name__
    try:
        import oracledb
        if isinstance(erro, oracledb.Error) and erro.args:
            codigo = getattr(erro.args[0], "full_code", None)
            if codigo:
                return f"{nome} {codigo}"
    except Exception:
        pass
    return nome
