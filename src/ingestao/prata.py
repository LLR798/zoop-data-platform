"""2ª etapa, camada prata: valida e une as tabelas da bronze, deriva atraso e status.

Uso, a partir da raiz do projeto:  python -m src.ingestao.prata
"""

import logging

import numpy as np
import pandas as pd

from src.config import BRONZE, DATA_REFERENCIA, PRATA
from src.logs import configurar_logs
from src.qualidade import CHAVES, registrar_divergencias, validar

log = logging.getLogger("ingestao.prata")

ARQUIVO = PRATA / "pedidos_enriquecidos.parquet"
ARQUIVO_CLIENTES = PRATA / "clientes.parquet"
ARQUIVO_PRODUTOS = PRATA / "produtos.parquet"

# E-mail e data de nascimento não seguem adiante: a análise não precisa deles.
COLUNAS_CLIENTE = ["id_cliente", "nome", "cidade", "estado", "data_atualizacao"]

COLUNAS = [
    "id_pedido",
    "id_produto",
    "id_cliente",
    "nome_cliente",
    "cidade",
    "estado",
    "nome_produto",
    "categoria",
    "preco_unitario",
    "quantidade",
    "valor_item",
    "data_pedido",
    "data_vencimento",
    "status_pagamento",
    "status_derivado",
    "dias_de_atraso",
]


def juntar(
    cliente: pd.DataFrame, produto: pd.DataFrame, pedido: pd.DataFrame, item: pd.DataFrame
) -> pd.DataFrame:
    """Uma linha por item de pedido, com os dados do pedido, do cliente e do produto."""
    # validate falha se uma chave repetida no lado "um" fosse multiplicar linhas.
    df = (
        item.merge(pedido, on="id_pedido", validate="many_to_one")
        .merge(cliente.rename(columns={"nome": "nome_cliente"}), on="id_cliente", validate="many_to_one")
        .merge(produto, on="id_produto", validate="many_to_one")
    )
    if len(df) != len(item):
        raise ValueError(f"A junção perdeu itens: {len(item)} válidos, {len(df)} após juntar")
    return df


def derivar_status(df: pd.DataFrame) -> pd.DataFrame:
    """Recalcula a situação do pagamento a partir das datas, não do status de origem."""
    df = df.copy()
    for coluna in ["data_pedido", "data_vencimento"]:
        df[coluna] = pd.to_datetime(df[coluna])

    dias_vencidos = (pd.Timestamp(DATA_REFERENCIA) - df["data_vencimento"]).dt.days
    pago = df["status_pagamento"] == "PAGO"

    # Pagos e ainda não vencidos têm 0 dias de atraso, nunca nulo ou negativo.
    df["dias_de_atraso"] = dias_vencidos.clip(lower=0).mask(pago, 0)
    df["status_derivado"] = np.select(
        [pago, dias_vencidos > 0], ["PAGO", "ATRASADO"], default="EM_DIA"
    )
    return df


def limpar_clientes(cliente: pd.DataFrame) -> pd.DataFrame:
    df = cliente[COLUNAS_CLIENTE].sort_values("id_cliente")
    return df.assign(data_atualizacao=pd.to_datetime(df["data_atualizacao"]))


def main() -> None:
    configurar_logs()
    PRATA.mkdir(parents=True, exist_ok=True)

    tabelas = validar({t: pd.read_parquet(BRONZE / f"{t}.parquet") for t in CHAVES})
    cliente, produto, pedido, item = (tabelas[t] for t in CHAVES)

    df = derivar_status(juntar(cliente, produto, pedido, item))
    df = df[COLUNAS].sort_values(["id_pedido", "id_produto"])

    df.to_parquet(ARQUIVO, engine="pyarrow", index=False)
    log.info("%s: %d linhas gravadas", ARQUIVO.name, len(df))

    # Cadastros à parte: as dimensões do DW não podem depender de já ter havido venda.
    clientes = limpar_clientes(cliente)
    clientes.to_parquet(ARQUIVO_CLIENTES, engine="pyarrow", index=False)
    log.info("%s: %d linhas gravadas", ARQUIVO_CLIENTES.name, len(clientes))

    produtos = produto.sort_values("id_produto")
    produtos.to_parquet(ARQUIVO_PRODUTOS, engine="pyarrow", index=False)
    log.info("%s: %d linhas gravadas", ARQUIVO_PRODUTOS.name, len(produtos))

    registrar_divergencias(df)


if __name__ == "__main__":
    main()
