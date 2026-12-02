"""Linhas do banco -> registros da API WebJasper (funções puras)."""
import re
from datetime import date

TIPOS = ("fornecedores", "produtos", "vendas")


def _num(valor) -> float:
    """Número ou 0 quando nulo."""
    return float(valor) if valor is not None else 0.0


def _digitos(valor) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _ean(valor) -> str | None:
    """EAN como texto de dígitos (sem notação científica); nulo ou 0 vira None."""
    if valor is None:
        return None
    try:
        inteiro = int(valor)
    except (TypeError, ValueError):
        return None
    return str(inteiro) if inteiro > 0 else None


def _margem(preco: float, custo: float) -> float:
    """(preço - custo) / preço * 100; 0 quando o preço é 0."""
    if not preco:
        return 0
    return round((preco - custo) / preco * 100, 2)


def _ate(valor, dia: date) -> bool:
    """True se a data existe e é igual ou anterior a `dia`."""
    if valor is None:
        return False
    return (valor.date() if hasattr(valor, "date") else valor) <= dia


def _data(valor) -> str:
    return valor.strftime("%Y-%m-%d") if valor else ""


def id_venda(dia: date, filial: str, codprod: int) -> int:
    """ID numérico da venda: AAMMDD + filial (2 dígitos) + produto (7 dígitos)."""
    filial_n, codprod_n = int(filial), int(codprod)
    if not 0 <= filial_n <= 99:
        raise ValueError(f"Filial fora da faixa (0-99): {filial}")
    if not 0 <= codprod_n <= 9_999_999:
        raise ValueError(f"Código de produto fora da faixa (0-9999999): {codprod}")
    return int(f"{dia:%y%m%d}{filial_n:02d}{codprod_n:07d}")


def montar_fornecedor(linha: dict) -> dict | None:
    """Fornecedor sem documento é descartado (None)."""
    documento = _digitos(linha.get("cgc"))
    if not documento:
        return None
    return {"id": str(int(linha["codfornec"])),
            "fornecedor": (linha.get("fornecedor") or "").strip(),
            "cnpj_cpf_fornecedor": documento}


def montar_produto(linha: dict, nome_loja: str, dia: date) -> dict | None:
    """Produto sem EAN é descartado (None)."""
    ean = _ean(linha.get("ean"))
    if ean is None:
        return None
    custo = _num(linha.get("custofin"))
    preco = _num(linha.get("pvenda"))
    # Data futura de exclusão/inativação significa "ainda não excluído".
    ativo = not any(_ate(linha.get(c), dia) for c in ("dtexclusao", "dtinativo"))
    return {
        "id_produto": int(linha["codprod"]),
        "ean": ean,
        "descricao": (linha.get("descricao") or "").strip(),
        "altura": _num(linha.get("alturam3")),
        "largura": _num(linha.get("larguram3")),
        "comprimento": _num(linha.get("comprimentom3")),
        "peso": _num(linha.get("pesoliq")),
        "categoria": linha.get("categoria") or "",
        "secao": linha.get("secao") or "",
        "subsecao": linha.get("subsecao") or "",
        "grupo": linha.get("categoria") or "",
        "subgrupo": linha.get("subcategoria") or "",
        "custo": round(custo, 4),
        "preco_venda": round(preco, 2),
        "preco_venda_atacado": round(_num(linha.get("pvendaatac")), 2),
        "margem": _margem(preco, custo),
        "estoque": _num(linha.get("qtestger")),
        "data_registro_produto": _data(linha.get("dtcadastro")),
        "cnpj_cpf_fornecedores": _digitos(linha.get("cgc")),
        "usuario_webjasper": nome_loja,
        "ativo": 1 if ativo else 0,
        "controla_validade": 1 if _num(linha.get("prazoval")) > 0 else 0,
    }


def montar_venda(linha: dict, nome_loja: str, filial: str, dia: date) -> dict:
    """Venda do dia por produto; quantidade ou valor zero não dividem por zero."""
    qtd = _num(linha.get("qt"))
    venda = _num(linha.get("venda"))
    custo_total = _num(linha.get("custo_total"))
    preco_unit = venda / qtd if qtd else 0
    custo_unit = custo_total / qtd if qtd else 0
    return {
        "id": id_venda(dia, filial, int(linha["codprod"])),
        "id_produto": int(linha["codprod"]),
        "qtd_vendida": qtd,
        "venda_rs": round(venda, 2),
        "margem": _margem(venda, custo_total) if qtd else 0,
        "custo": round(custo_unit, 4),
        "preco_venda": round(preco_unit, 2),
        "preco_venda_atacado": round(_num(linha.get("pvendaatac")), 2),
        "usuario_webjasper": nome_loja,
        "data_registro_venda": dia.isoformat(),
    }
