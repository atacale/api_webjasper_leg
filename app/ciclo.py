"""Ciclo de envio: orquestra a leitura do Winthor e o envio à WebJasper."""
import json
import logging
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Sequence

from app.config import Config
from app.estado import Estado, dias_descartados, dias_pendentes
from app.registro_log import resumo_erro
from app.registros import TIPOS, montar_fornecedor, montar_produto, montar_venda
from app.webjasper import TAMANHO_LOTE, ErroWebJasper

log = logging.getLogger("envio")


@dataclass
class ResultadoDia:
    dia: date
    ok: dict[str, bool]
    avisos: list[str] = field(default_factory=list)

    @property
    def sucesso(self) -> bool:
        return all(self.ok.values())


def _norm_loja(codigo) -> str:
    """Código de loja comparável: "01" e "1" são a mesma loja."""
    texto = str(codigo).strip()
    return str(int(texto)) if texto.isdigit() else texto


def _coletar(tipo, filial, nome_loja, dia, banco):
    """Lê do banco e monta os registros. Devolve (itens, lidos, descartados)."""
    if tipo == "fornecedores":
        linhas = banco.buscar_fornecedores()
        itens = [montar_fornecedor(l) for l in linhas]
    elif tipo == "produtos":
        linhas = banco.buscar_produtos(filial, dia)
        itens = [montar_produto(l, nome_loja, dia) for l in linhas]
    elif tipo == "vendas":
        linhas = banco.buscar_vendas(filial, dia)
        itens = [montar_venda(l, nome_loja, filial, dia) for l in linhas]
    else:
        raise ValueError(f"Tipo desconhecido: {tipo}")
    validos = [i for i in itens if i is not None]
    return validos, len(linhas), len(itens) - len(validos)


def _gravar_simulacao(cfg: Config, dia: date, tipo: str, filial, itens: list) -> None:
    pasta = cfg.dir_saida / dia.isoformat()
    pasta.mkdir(parents=True, exist_ok=True)
    nome = f"{tipo}.json" if filial is None else f"{tipo}-{filial}.json"
    corpo = json.dumps({tipo: {"itens": itens}}, ensure_ascii=False)
    (pasta / nome).write_text(corpo, encoding="utf-8")


def _processar(tipo, filial, nome_loja, dia, cfg, cliente, banco, simulando) -> bool:
    """Lê, monta e envia (ou grava) um tipo para uma loja. True se deu certo."""
    rotulo = tipo if filial is None else f"{tipo} da loja {filial}"
    try:
        itens, lidos, descartados = _coletar(tipo, filial, nome_loja, dia, banco)
        if simulando:
            _gravar_simulacao(cfg, dia, tipo, filial, itens)
            lotes = math.ceil(len(itens) / TAMANHO_LOTE)
            log.info("%s (simulação): lidos %d, descartados %d, lotes %d, arquivo gravado",
                     rotulo, lidos, descartados, lotes)
            return True
        if itens:
            r = cliente.enviar(tipo, itens)
            lotes, ins, atu = r.lotes, r.inseridos, r.atualizados
        else:
            lotes = ins = atu = 0  # dia sem movimento: nenhum POST
        log.info("%s: lidos %d, descartados %d, lotes %d, inseridos %d, atualizados %d",
                 rotulo, lidos, descartados, lotes, ins, atu)
        return True
    except ErroWebJasper as erro:
        log.error("Falha ao enviar %s: %s", rotulo, erro)
    except Exception as erro:  # leitura do banco, montagem ou gravação
        log.error("Falha ao processar %s: %s", rotulo, resumo_erro(erro))
    return False


def enviar_dia(dia: date, cfg: Config, cliente, banco, estado: Estado,
               tipos: Sequence[str] = TIPOS, simular: bool | None = None,
               *, registrar: bool = True) -> ResultadoDia:
    """Envia (ou simula) os tipos pedidos para um dia.

    `simular=None` usa `cfg.simular`; não há como forçar envio real com
    `cfg.simular` ligado. Com `registrar=False` o estado nunca é alterado
    (envio manual de um dia avulso).
    """
    desconhecidos = [t for t in tipos if t not in TIPOS]
    if desconhecidos:
        raise ValueError(f"Tipo desconhecido: {', '.join(map(str, desconhecidos))}")
    simulando = cfg.simular or simular is True
    resultado = ResultadoDia(dia, {t: False for t in tipos})
    try:
        cliente.autenticar()
        lojas_wj = cliente.listar_lojas()
    except Exception as erro:
        detalhe = erro if isinstance(erro, ErroWebJasper) else resumo_erro(erro)
        log.error("Falha ao autenticar ou listar lojas: %s", detalhe)
        resultado.avisos.append("Não foi possível autenticar ou listar as lojas.")
        return resultado

    lojas = []
    wj_norm = {_norm_loja(c): (c, n) for c, n in lojas_wj.items()}
    cfg_norm = {_norm_loja(c) for c in cfg.lojas}
    for cod in cfg.lojas:
        achada = wj_norm.get(_norm_loja(cod))
        if achada:
            lojas.append((cod, achada[1]))
        else:
            aviso = f"Loja {cod} não existe na WebJasper; pulada."
            log.warning(aviso)
            resultado.avisos.append(aviso)
    for chave, (cod, _) in sorted(wj_norm.items()):
        if chave not in cfg_norm:
            log.warning("Loja %s existe na WebJasper mas não está em LOJAS.", cod)
    if not lojas:
        resultado.avisos.append("Nenhuma loja configurada existe na WebJasper.")
        log.error("Nenhuma loja configurada existe na WebJasper.")
        return resultado

    for tipo in tipos:
        if tipo == "fornecedores":
            ok = _processar(tipo, None, None, dia, cfg, cliente, banco, simulando)
        else:
            ok = True
            for cod, nome in lojas:
                if not _processar(tipo, cod, nome, dia, cfg, cliente, banco, simulando):
                    ok = False
        resultado.ok[tipo] = ok
        if ok and not simulando and registrar:
            try:
                estado.registrar(tipo, dia)
            except Exception as erro:
                log.error("Falha ao registrar %s do dia %s no estado: %s",
                          tipo, dia, type(erro).__name__)
                resultado.ok[tipo] = False
                resultado.avisos.append(
                    f"{tipo}: dados enviados, mas o dia {dia} não pôde ser registrado.")
    return resultado


def enviar_pendentes(hoje: date, cfg: Config, cliente, banco, estado: Estado,
                     tipos: Sequence[str] = TIPOS,
                     simular: bool | None = None) -> list[ResultadoDia]:
    """Envia os dias pendentes de cada tipo, do mais antigo ao mais novo.

    `hoje` é a data de referência: o dia mais novo considerado é `hoje - 1`.
    """
    ontem = hoje - timedelta(days=1)
    por_dia: dict[date, list[str]] = {}
    for tipo in tipos:
        ultimo = estado.ultimo(tipo)
        dias = dias_pendentes(ultimo, ontem)
        perdidos = dias_descartados(ultimo, ontem)
        if perdidos:
            log.error("Dias de %s NÃO enviados automaticamente (acima de 7 dias): "
                      "%s a %s. Para recuperar, rode para cada dia: "
                      "python -m app.cli --data AAAA-MM-DD",
                      tipo, perdidos[0], perdidos[-1])
        if tipo in ("fornecedores", "produtos"):
            dias = dias[-1:]  # retrato atual, sem data própria: basta o último dia
        for d in dias:
            por_dia.setdefault(d, []).append(tipo)

    resultados = []
    falhos: set[str] = set()
    for d in sorted(por_dia):
        # Depois de uma falha, os dias seguintes do tipo esperam a próxima
        # execução: registrar um dia posterior esconderia o dia perdido.
        pedidos = [t for t in por_dia[d] if t not in falhos]
        if not pedidos:
            continue
        r = enviar_dia(d, cfg, cliente, banco, estado, pedidos, simular)
        falhos.update(t for t, ok in r.ok.items() if not ok)
        resultados.append(r)
    return resultados
