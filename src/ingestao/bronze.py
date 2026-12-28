"""2ª etapa, camada bronze: copia as tabelas do OLTP para Parquet, sem transformar.

Uso, a partir da raiz do projeto:  python -m src.ingestao.bronze
"""

import logging

import pandas as pd
from sqlalchemy import Connection

from src.config import BRONZE, engine_oltp
from src.logs import configurar_logs

log = logging.getLogger("ingestao.bronze")

TABELAS = ["cliente", "produto", "pedido", "pedido_item"]


def ler_tabela(conn: Connection, tabela: str) -> pd.DataFrame:
    # coerce_float=False mantém NUMERIC como decimal. O padrão do Pandas converteria
    # para float, o que já seria uma transformação do dado bruto.
    return pd.read_sql(f"SELECT * FROM {tabela}", conn, coerce_float=False)


def main() -> None:
    configurar_logs()
    BRONZE.mkdir(parents=True, exist_ok=True)

    # REPEATABLE READ: as quatro leituras enxergam o banco no mesmo instante. Sem isso,
    # um pedido criado no meio da extração poderia ter itens sem cabeçalho no lake.
    engine = engine_oltp().execution_options(isolation_level="REPEATABLE READ")
    with engine.connect() as conn:
        for tabela in TABELAS:
            df = ler_tabela(conn, tabela)
            df.to_parquet(BRONZE / f"{tabela}.parquet", engine="pyarrow", index=False)
            log.info("%-12s %3d linhas gravadas", tabela, len(df))


if __name__ == "__main__":
    main()
