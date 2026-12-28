"""2ª etapa, camada ouro: indicadores por mês do pedido e categoria.

Uso, a partir da raiz do projeto:  python -m src.ingestao.ouro
"""

import logging
from decimal import Decimal

import pandas as pd

from src.config import OURO
from src.ingestao.prata import ARQUIVO as ARQUIVO_PRATA
from src.logs import configurar_logs

log = logging.getLogger("ingestao.ouro")

ARQUIVO = OURO / "indicadores_mes_categoria.parquet"


def agregar(prata: pd.DataFrame) -> pd.DataFrame:
    atrasado = prata["status_derivado"] == "ATRASADO"
    return (
        prata.assign(
            ano_mes=prata["data_pedido"].dt.strftime("%Y-%m"),
            valor_em_atraso=prata["valor_item"].where(atrasado, Decimal("0.00")),
        )
        .groupby(["ano_mes", "categoria"], as_index=False)
        .agg(
            faturamento_total=("valor_item", "sum"),
            quantidade_vendida=("quantidade", "sum"),
            valor_em_atraso=("valor_em_atraso", "sum"),
        )
    )


def main() -> None:
    configurar_logs()
    OURO.mkdir(parents=True, exist_ok=True)

    df = agregar(pd.read_parquet(ARQUIVO_PRATA))
    df.to_parquet(ARQUIVO, engine="pyarrow", index=False)
    log.info("%s: %d linhas gravadas\n%s", ARQUIVO.name, len(df), df.to_string(index=False))


if __name__ == "__main__":
    main()
