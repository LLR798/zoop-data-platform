"""3ª etapa: carrega o Data Warehouse a partir da camada prata.

Uso, a partir da raiz do projeto:  python -m src.etl.carga_dw
"""

import logging
from datetime import date

import pandas as pd
from sqlalchemy import Connection, text

from src.config import SQL, engine_dw
from src.ingestao.prata import ARQUIVO as ARQUIVO_PEDIDOS
from src.ingestao.prata import ARQUIVO_CLIENTES, ARQUIVO_PRODUTOS
from src.logs import configurar_logs

log = logging.getLogger("etl.carga_dw")

# Início da primeira versão de cada cliente. A origem não informa desde quando o cadastro
# vale; com uma data bem antiga, toda venda anterior à primeira mudança encontra versão.
INICIO_HISTORICO = date(1900, 1, 1)

ATRIBUTOS_RASTREADOS = ["cidade", "estado"]
ATRIBUTOS_PRODUTO = ["nome_produto", "categoria", "preco_unitario"]

MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]  # fmt: skip
DIAS_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def chave_tempo(datas: pd.Series) -> pd.Series:
    """Converte datas para a chave AAAAMMDD."""
    return datas.dt.strftime("%Y%m%d").astype(int)


def difere(df: pd.DataFrame, colunas: list[str]) -> pd.Series:
    """Marca as linhas em que o valor recebido difere do que está no DW."""
    return pd.concat([df[c] != df[f"{c}_dw"] for c in colunas], axis=1).any(axis=1)


def carregar_dim_tempo(conn: Connection, datas_pedido: pd.Series) -> None:
    """Calendário contínuo, cobrindo os anos completos em que houve pedido."""
    dias = pd.Series(
        pd.date_range(f"{datas_pedido.min().year}-01-01", f"{datas_pedido.max().year}-12-31")
    )
    calendario = pd.DataFrame(
        {
            "sk_tempo": chave_tempo(dias),
            "data": dias.dt.date,
            "ano": dias.dt.year,
            "trimestre": dias.dt.quarter,
            "mes": dias.dt.month,
            "nome_mes": dias.dt.month.map(lambda mes: MESES[mes - 1]),
            "dia": dias.dt.day,
            "dia_semana": dias.dt.day_of_week.map(lambda dia: DIAS_SEMANA[dia]),
            "dia_util": dias.dt.day_of_week < 5,
        }
    )
    existentes = pd.read_sql("SELECT sk_tempo FROM dim_tempo", conn)["sk_tempo"]
    novos = calendario[~calendario["sk_tempo"].isin(existentes)]
    novos.to_sql("dim_tempo", conn, if_exists="append", index=False)
    log.info("dim_tempo: %d dias novos", len(novos))


def carregar_dim_produto(conn: Connection, produtos: pd.DataFrame) -> None:
    """SCD Tipo 1: produto conhecido mantém a SK e é sobrescrito; novo ganha uma SK."""
    atual = pd.read_sql("SELECT * FROM dim_produto", conn, coerce_float=False)
    df = produtos.merge(atual, on="id_produto", how="left", suffixes=("", "_dw"))
    novo = df["sk_produto"].isna()
    mudou = ~novo & difere(df, ATRIBUTOS_PRODUTO)

    colunas = ["id_produto", *ATRIBUTOS_PRODUTO]
    df.loc[novo, colunas].to_sql("dim_produto", conn, if_exists="append", index=False)
    if mudou.any():
        conn.execute(
            text("""
                UPDATE dim_produto
                   SET nome_produto = :nome_produto,
                       categoria = :categoria,
                       preco_unitario = :preco_unitario
                 WHERE id_produto = :id_produto
            """),
            df.loc[mudou, colunas].to_dict("records"),
        )
    log.info("dim_produto: %d novos, %d sobrescritos", novo.sum(), mudou.sum())


def carregar_dim_cliente(conn: Connection, clientes: pd.DataFrame) -> None:
    """SCD Tipo 2: compara cada cliente com a versão vigente e decide o que fazer.

    - desconhecido: cria a primeira versão;
    - cidade ou estado mudou: encerra a vigente e cria outra;
    - nada mudou: não faz nada.
    """
    vigentes = pd.read_sql(
        "SELECT id_cliente, nome, cidade, estado, valid_from FROM dim_cliente WHERE vigente",
        conn,
        parse_dates=["valid_from"],
    )
    df = clientes.merge(vigentes, on="id_cliente", how="left", suffixes=("", "_dw"))
    novo = df["valid_from"].isna()
    mudou = ~novo & difere(df, ATRIBUTOS_RASTREADOS)

    # Mudança sem data, ou com data que não avança, tornaria o histórico incoerente.
    # Acontece, por exemplo, se a 1ª etapa for reexecutada com o DW já versionado.
    invalida = mudou & ~(df["data_atualizacao"] > df["valid_from"])
    if invalida.any():
        raise ValueError(
            "Mudança de cidade/estado sem data_atualizacao posterior à versão vigente. "
            f"Clientes: {df.loc[invalida, 'id_cliente'].tolist()}. O OLTP voltou a um estado antigo?"
        )

    if mudou.any():
        conn.execute(
            text("""
                UPDATE dim_cliente
                   SET valid_to = :data_atualizacao, vigente = FALSE
                 WHERE id_cliente = :id_cliente AND vigente
            """),
            df.loc[mudou, ["id_cliente", "data_atualizacao"]].to_dict("records"),
        )

    versoes = df[["id_cliente", "nome", "cidade", "estado"]].assign(
        valid_from=df["data_atualizacao"].where(mudou, pd.Timestamp(INICIO_HISTORICO)).dt.date,
        vigente=True,
    )
    versoes[novo | mudou].to_sql("dim_cliente", conn, if_exists="append", index=False)

    # Nome não é rastreado: uma correção vale para todas as versões (Tipo 1).
    renomeado = ~novo & difere(df, ["nome"])
    if renomeado.any():
        conn.execute(
            text("UPDATE dim_cliente SET nome = :nome WHERE id_cliente = :id_cliente"),
            df.loc[renomeado, ["id_cliente", "nome"]].to_dict("records"),
        )
    log.info("dim_cliente: %d novos, %d versionados", novo.sum(), mudou.sum())


def montar_fato(
    pedidos: pd.DataFrame, dim_cliente: pd.DataFrame, dim_produto: pd.DataFrame
) -> pd.DataFrame:
    """Troca os códigos naturais por surrogate keys."""
    df = pedidos.merge(dim_produto, on="id_produto", validate="many_to_one")

    # Este join traz todas as versões do cliente; o filtro deixa só a da data do pedido.
    df = df.merge(dim_cliente, on="id_cliente")
    vigente_no_pedido = (df["valid_from"] <= df["data_pedido"]) & (
        df["valid_to"].isna() | (df["data_pedido"] < df["valid_to"])
    )
    df = df[vigente_no_pedido]

    if len(df) != len(pedidos) or df.duplicated(["id_pedido", "id_produto"]).any():
        raise ValueError(
            f"Cada item deve virar uma linha na fato: {len(pedidos)} itens, {len(df)} linhas"
        )

    return df.assign(sk_tempo=chave_tempo(df["data_pedido"]))[
        [
            "id_pedido",
            "sk_tempo",
            "sk_cliente",
            "sk_produto",
            "status_derivado",
            "dias_de_atraso",
            "quantidade",
            "valor_item",
        ]
    ]


def carregar_fato_vendas(conn: Connection, pedidos: pd.DataFrame) -> None:
    dim_cliente = pd.read_sql(
        "SELECT sk_cliente, id_cliente, valid_from, valid_to FROM dim_cliente",
        conn,
        parse_dates=["valid_from", "valid_to"],
    )
    dim_produto = pd.read_sql("SELECT sk_produto, id_produto FROM dim_produto", conn)
    fato = montar_fato(pedidos, dim_cliente, dim_produto)

    # Recarga completa: uma mudança cadastral retroativa altera a versão correta de vendas
    # já carregadas, então inserir apenas as novas deixaria as antigas com a SK errada.
    conn.execute(text("TRUNCATE fato_vendas"))
    fato.to_sql("fato_vendas", conn, if_exists="append", index=False)
    log.info("fato_vendas: %d linhas, faturamento %s", len(fato), fato["valor_item"].sum())


def carregar_dimensoes(conn: Connection) -> None:
    conn.exec_driver_sql((SQL / "dw" / "01_create_tables.sql").read_text("utf-8"))
    datas = pd.read_parquet(ARQUIVO_PEDIDOS, columns=["data_pedido"])["data_pedido"]
    carregar_dim_tempo(conn, datas)
    carregar_dim_produto(conn, pd.read_parquet(ARQUIVO_PRODUTOS))
    carregar_dim_cliente(conn, pd.read_parquet(ARQUIVO_CLIENTES))


def carregar_fatos(conn: Connection) -> None:
    """Depende das dimensões: é nelas que as surrogate keys nascem."""
    carregar_fato_vendas(conn, pd.read_parquet(ARQUIVO_PEDIDOS))


def main() -> None:
    configurar_logs()
    # Uma única transação: o DW nunca fica com dimensões novas e fato antiga.
    with engine_dw().begin() as conn:
        carregar_dimensoes(conn)
        carregar_fatos(conn)
    log.info("Carga do DW concluída")


if __name__ == "__main__":
    main()
