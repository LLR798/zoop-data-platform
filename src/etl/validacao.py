"""3ª etapa: confere o Data Warehouse contra as camadas prata e ouro.

Uso, a partir da raiz do projeto:  python -m src.etl.validacao
Termina com erro se alguma verificação falhar.
"""

import logging

import pandas as pd
from sqlalchemy import Connection, text

from src.config import engine_dw
from src.ingestao.ouro import ARQUIVO as ARQUIVO_OURO
from src.ingestao.prata import ARQUIVO as ARQUIVO_PEDIDOS
from src.ingestao.prata import ARQUIVO_CLIENTES
from src.logs import configurar_logs, relatar

log = logging.getLogger("etl.validacao")

# Cada consulta conta violações: o esperado é sempre zero.
VIOLACOES = {
    "todo cliente tem exatamente uma versão vigente": """
        SELECT COUNT(*) FROM (
            SELECT 1 FROM dim_cliente
            GROUP BY id_cliente
            HAVING COUNT(*) FILTER (WHERE vigente) <> 1
        ) v
    """,
    "versões do cliente sem buracos nem sobreposição": """
        SELECT COUNT(*) FROM (
            SELECT valid_to,
                   LEAD(valid_from) OVER (PARTITION BY id_cliente ORDER BY valid_from) AS proxima
            FROM dim_cliente
        ) v
        WHERE valid_to IS DISTINCT FROM proxima
    """,
    "toda venda usa a versão do cliente vigente na data do pedido": """
        SELECT COUNT(*)
        FROM fato_vendas f
        JOIN dim_tempo t USING (sk_tempo)
        JOIN dim_cliente c USING (sk_cliente)
        WHERE t.data < c.valid_from OR t.data >= c.valid_to
    """,
}

INDICADORES = """
    SELECT TO_CHAR(t.data, 'YYYY-MM') AS ano_mes,
           p.categoria,
           SUM(f.valor_item) AS faturamento_total,
           SUM(f.quantidade)::BIGINT AS quantidade_vendida,
           COALESCE(SUM(f.valor_item) FILTER (WHERE f.status_derivado = 'ATRASADO'), 0)
               AS valor_em_atraso
    FROM fato_vendas f
    JOIN dim_tempo t USING (sk_tempo)
    JOIN dim_produto p USING (sk_produto)
    GROUP BY 1, 2
"""


def iguais(a: pd.DataFrame, b: pd.DataFrame, chaves: list[str]) -> bool:
    def normalizar(df):
        return df.sort_values(chaves, ignore_index=True).astype(object)

    return normalizar(a).equals(normalizar(b[a.columns]))


def verificar(conn: Connection) -> dict[str, bool]:
    pedidos = pd.read_parquet(ARQUIVO_PEDIDOS)
    clientes = pd.read_parquet(ARQUIVO_CLIENTES)
    ouro = pd.read_parquet(ARQUIVO_OURO)

    # Reconstrói os códigos naturais a partir das SKs, para provar que o lookup está certo.
    fato = pd.read_sql(
        """
        SELECT f.id_pedido, p.id_produto, c.id_cliente, f.quantidade, f.valor_item
        FROM fato_vendas f
        JOIN dim_cliente c USING (sk_cliente)
        JOIN dim_produto p USING (sk_produto)
        """,
        conn,
        coerce_float=False,
    )
    vigentes = pd.read_sql(
        "SELECT id_cliente, nome, cidade, estado FROM dim_cliente WHERE vigente", conn
    )
    indicadores = pd.read_sql(INDICADORES, conn, coerce_float=False)

    resultados = {
        f"fato idêntica aos itens da prata ({len(fato)} linhas, R$ {fato['valor_item'].sum()})": iguais(
            fato, pedidos, ["id_pedido", "id_produto"]
        ),
        "indicadores por mês e categoria iguais à camada ouro": iguais(
            indicadores, ouro, ["ano_mes", "categoria"]
        ),
        f"versões vigentes iguais ao cadastro da prata ({len(vigentes)} clientes)": iguais(
            vigentes, clientes, ["id_cliente"]
        ),
    }
    for descricao, consulta in VIOLACOES.items():
        resultados[descricao] = conn.execute(text(consulta)).scalar_one() == 0
    return resultados


def main() -> None:
    configurar_logs()
    with engine_dw().connect() as conn:
        resultados = verificar(conn)
        total, encerradas = conn.execute(
            text("SELECT COUNT(*), COUNT(*) FILTER (WHERE NOT vigente) FROM dim_cliente")
        ).one()
    log.info("dim_cliente: %d versões, %d encerradas", total, encerradas)
    relatar(log, resultados)


if __name__ == "__main__":
    main()
