"""3ª etapa: aplica no OLTP as mudanças cadastrais de clientes_atualizacao.csv.

O OLTP guarda só a situação atual, então a linha do cliente é sobrescrita. O histórico
nasce no Data Warehouse, quando o ETL compara o que chegou com a versão vigente.

Uso, a partir da raiz do projeto:  python -m src.oltp.atualizacao_clientes
"""

import logging

from sqlalchemy import text

from src.config import engine_oltp
from src.logs import configurar_logs
from src.oltp.carga import ler_csv

log = logging.getLogger("oltp.atualizacao_clientes")

ATUALIZAR = text("""
    UPDATE cliente
       SET nome = :nome,
           email = :email,
           cidade = :cidade,
           estado = :estado,
           data_nascimento = :data_nascimento,
           data_atualizacao = :data_atualizacao
     WHERE id_cliente = :id_cliente
""")


def main() -> None:
    configurar_logs()
    mudancas = ler_csv("clientes_atualizacao.csv", datas=["data_nascimento", "data_atualizacao"])

    with engine_oltp().begin() as conn:
        for cliente in mudancas.to_dict("records"):
            if conn.execute(ATUALIZAR, cliente).rowcount != 1:
                raise ValueError(f"Cliente {cliente['id_cliente']} não existe no OLTP")
    log.info("%d clientes atualizados no OLTP", len(mudancas))


if __name__ == "__main__":
    main()
