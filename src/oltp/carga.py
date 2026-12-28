"""1ª etapa: trata os CSVs brutos e povoa o banco transacional (OLTP).

Uso, a partir da raiz do projeto:  python -m src.oltp.carga
"""

import logging
from decimal import Decimal

import pandas as pd
from sqlalchemy import Connection, text

from src.config import DADOS_BRUTOS, SQL, engine_oltp
from src.logs import configurar_logs

log = logging.getLogger("oltp.carga")

COLUNAS_PEDIDO = [
    "id_pedido",
    "id_cliente",
    "data_pedido",
    "status_pagamento",
    "data_vencimento",
]

COLUNAS_ITEM = ["id_pedido", "id_produto", "quantidade", "valor_item"]

# Pais antes dos filhos, para respeitar as chaves estrangeiras.
ORDEM_CARGA = ["cliente", "produto", "pedido", "pedido_item"]


def ler_csv(nome: str, datas=(), valores=()) -> pd.DataFrame:
    """Lê um CSV bruto. Valores monetários viram Decimal para não perder centavos."""
    df = pd.read_csv(
        DADOS_BRUTOS / nome,
        encoding="utf-8",
        converters={coluna: Decimal for coluna in valores},
    )
    for coluna in datas:
        df[coluna] = pd.to_datetime(df[coluna], format="%Y-%m-%d").dt.date
    return df


def deduplicar_produtos(bruto: pd.DataFrame) -> pd.DataFrame:
    """Regra de negócio: a primeira ocorrência de cada id_produto é a correta."""
    produtos = bruto.drop_duplicates(subset="id_produto", keep="first")
    log.info(
        "produtos: %d linhas lidas, %d duplicadas descartadas, %d mantidas",
        len(bruto),
        len(bruto) - len(produtos),
        len(produtos),
    )
    return produtos


def separar_pedidos(bruto: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separa a planilha (uma linha por item) em cabeçalho e itens do pedido."""
    pedido = bruto[COLUNAS_PEDIDO].drop_duplicates()

    # Se um pedido ainda se repete, suas linhas discordam sobre cliente, data ou status.
    conflitos = pedido.loc[pedido["id_pedido"].duplicated(), "id_pedido"].unique().tolist()
    if conflitos:
        raise ValueError(f"Pedidos com cabeçalho divergente entre itens: {conflitos}")

    return pedido, bruto[COLUNAS_ITEM]


def validar_valores(itens: pd.DataFrame, produtos: pd.DataFrame) -> None:
    """Confere se valor_item = quantidade x preço da versão mantida do produto."""
    df = itens.merge(produtos, on="id_produto", how="left", validate="many_to_one")

    orfaos = df.loc[df["preco_unitario"].isna(), "id_produto"].unique().tolist()
    if orfaos:
        raise ValueError(f"Itens com produto fora do catálogo: {orfaos}")

    divergentes = df[df["valor_item"] != df["quantidade"] * df["preco_unitario"]]
    if len(divergentes):
        raise ValueError(
            "valor_item diferente de quantidade x preço:\n"
            + divergentes[COLUNAS_ITEM + ["preco_unitario"]].to_string(index=False)
        )


def preparar_tabelas() -> dict[str, pd.DataFrame]:
    clientes = ler_csv("clientes.csv", datas=["data_nascimento"])
    produtos = deduplicar_produtos(ler_csv("produtos.csv", valores=["preco_unitario"]))
    pedidos, itens = separar_pedidos(
        ler_csv(
            "pedidos.csv",
            datas=["data_pedido", "data_vencimento"],
            valores=["valor_item"],
        )
    )
    validar_valores(itens, produtos)
    return {
        "cliente": clientes,
        "produto": produtos,
        "pedido": pedidos,
        "pedido_item": itens,
    }


def criar_tabelas(conn: Connection) -> None:
    conn.exec_driver_sql((SQL / "oltp" / "01_create_tables.sql").read_text("utf-8"))


def carregar(conn: Connection, tabelas: dict[str, pd.DataFrame]) -> None:
    criar_tabelas(conn)
    # Carga completa: limpa e recarrega, então reexecutar não duplica dados.
    conn.execute(text(f"TRUNCATE {', '.join(ORDEM_CARGA)}"))

    for tabela in ORDEM_CARGA:
        # "append" preserva as constraints; "replace" recriaria a tabela sem elas.
        tabelas[tabela].to_sql(tabela, conn, if_exists="append", index=False)

        linhas = conn.execute(text(f"SELECT COUNT(*) FROM {tabela}")).scalar_one()
        if linhas != len(tabelas[tabela]):
            raise RuntimeError(f"{tabela}: esperado {len(tabelas[tabela])}, gravado {linhas}")
        log.info("%-12s %3d linhas carregadas", tabela, linhas)


def povoar_se_vazio() -> None:
    """Usado pelo orquestrador: o OLTP só recebe os CSVs na primeira execução.

    Recarregar a cada vez desfaria as mudanças feitas no banco depois da primeira carga.
    """
    with engine_oltp().begin() as conn:
        criar_tabelas(conn)
        if conn.execute(text("SELECT EXISTS (SELECT 1 FROM pedido)")).scalar_one():
            log.info("OLTP já povoado, CSVs não recarregados")
            return
        carregar(conn, preparar_tabelas())


def main() -> None:
    configurar_logs()
    tabelas = preparar_tabelas()
    # Uma única transação: ou as quatro tabelas são carregadas, ou nenhuma muda.
    with engine_oltp().begin() as conn:
        carregar(conn, tabelas)
    log.info("Carga do OLTP concluída")


if __name__ == "__main__":
    main()
