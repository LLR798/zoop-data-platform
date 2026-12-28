"""4ª etapa: regras de qualidade aplicadas entre a bronze e a prata.

A bronze guarda tudo como veio. Aqui as linhas inválidas são separadas e registradas em
logs/qualidade.log, e só as válidas seguem para a prata, a ouro e o Data Warehouse.
"""

import logging

import pandas as pd

log = logging.getLogger("qualidade")

CHAVES = {
    "cliente": ["id_cliente"],
    "produto": ["id_produto"],
    "pedido": ["id_pedido"],
    "pedido_item": ["id_pedido", "id_produto"],
}


def rejeitar(df: pd.DataFrame, tabela: str, regra: str, invalidas: pd.Series) -> pd.DataFrame:
    """Registra cada linha inválida e devolve as demais."""
    for chave in df.loc[invalidas, CHAVES[tabela]].to_dict("records"):
        # Só as chaves vão para o log, nunca dados pessoais.
        identificacao = ", ".join(f"{coluna}={valor}" for coluna, valor in chave.items())
        log.error("REJEITADO tabela=%s regra=%s %s", tabela, regra, identificacao)
    return df[~invalidas]


def numero(coluna: pd.Series) -> pd.Series:
    return pd.to_numeric(coluna, errors="coerce")


def validar(tabelas: dict[str, pd.DataFrame], registrar: bool = True) -> dict[str, pd.DataFrame]:
    """Aplica as regras e devolve só as linhas válidas de cada tabela.

    registrar=False serve para conferências, que não devem repetir as rejeições no log.
    """
    log.disabled = not registrar
    try:
        return _aplicar_regras(tabelas)
    finally:
        log.disabled = False


def _aplicar_regras(tabelas: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    # Duplicados: vale a primeira ocorrência, a mesma regra usada no catálogo de produtos.
    validas = {
        tabela: rejeitar(tabelas[tabela], tabela, "duplicado", tabelas[tabela].duplicated(chaves))
        for tabela, chaves in CHAVES.items()
    }
    cliente, produto, pedido, item = (validas[tabela] for tabela in CHAVES)

    # Negar a condição válida, em vez de testar a inválida, também rejeita nulos.
    produto = rejeitar(
        produto, "produto", "preco_nao_positivo", ~(numero(produto["preco_unitario"]) > 0)
    )
    item = rejeitar(
        item, "pedido_item", "quantidade_nao_positiva", ~(numero(item["quantidade"]) > 0)
    )
    item = rejeitar(item, "pedido_item", "valor_negativo", ~(numero(item["valor_item"]) >= 0))

    # Referências por último: rejeitar um pedido ou produto também rejeita seus itens.
    pedido = rejeitar(
        pedido, "pedido", "cliente_invalido", ~pedido["id_cliente"].isin(cliente["id_cliente"])
    )
    item = rejeitar(
        item, "pedido_item", "pedido_invalido", ~item["id_pedido"].isin(pedido["id_pedido"])
    )
    item = rejeitar(
        item, "pedido_item", "produto_invalido", ~item["id_produto"].isin(produto["id_produto"])
    )

    validas = {"cliente": cliente, "produto": produto, "pedido": pedido, "pedido_item": item}
    rejeitadas = sum(len(tabelas[t]) - len(validas[t]) for t in CHAVES)
    log.log(
        logging.WARNING if rejeitadas else logging.INFO,
        "%d linhas avaliadas, %d rejeitadas",
        sum(len(tabelas[t]) for t in CHAVES),
        rejeitadas,
    )
    return validas


def registrar_divergencias(prata: pd.DataFrame) -> pd.DataFrame:
    """Registra pedidos cujo status de origem não condiz com as datas. Não rejeita nada."""
    pedidos = prata.drop_duplicates("id_pedido")
    divergentes = pedidos[pedidos["status_pagamento"] != pedidos["status_derivado"]]
    for pedido in divergentes.itertuples():
        log.warning(
            "DIVERGENCIA id_pedido=%s status_pagamento=%s status_derivado=%s dias_de_atraso=%s",
            pedido.id_pedido,
            pedido.status_pagamento,
            pedido.status_derivado,
            pedido.dias_de_atraso,
        )
    log.info("%d de %d pedidos com status divergente", len(divergentes), len(pedidos))
    return divergentes
