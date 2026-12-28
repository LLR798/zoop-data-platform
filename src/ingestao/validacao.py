"""2ª etapa: confere se as camadas do Data Lake batem entre si e com o OLTP.

Uso, a partir da raiz do projeto:  python -m src.ingestao.validacao
Termina com erro se alguma verificação falhar.
"""

import logging

import pandas as pd

from src.config import BRONZE, engine_oltp
from src.ingestao.bronze import TABELAS, ler_tabela
from src.ingestao.ouro import ARQUIVO as ARQUIVO_OURO
from src.ingestao.prata import ARQUIVO as ARQUIVO_PRATA
from src.logs import configurar_logs, relatar
from src.qualidade import CHAVES, validar

log = logging.getLogger("ingestao.validacao")


def verificar() -> dict[str, bool]:
    resultados = {}

    with engine_oltp().connect() as conn:
        for tabela in TABELAS:
            copia = pd.read_parquet(BRONZE / f"{tabela}.parquet")
            origem = ler_tabela(conn, tabela)
            chaves = [c for c in ["id_pedido", "id_produto", "id_cliente"] if c in origem]
            resultados[f"bronze.{tabela} idêntica ao OLTP ({len(copia)} linhas)"] = (
                copia.sort_values(chaves, ignore_index=True)
                .astype(object)
                .equals(origem.sort_values(chaves, ignore_index=True).astype(object))
            )

    # Compara com os itens que passaram nas regras de qualidade, não com a bronze inteira.
    bronze = {t: pd.read_parquet(BRONZE / f"{t}.parquet") for t in CHAVES}
    item = validar(bronze, registrar=False)["pedido_item"]
    prata = pd.read_parquet(ARQUIVO_PRATA)
    ouro = pd.read_parquet(ARQUIVO_OURO)
    atrasado = prata["status_derivado"] == "ATRASADO"

    resultados[f"prata tem uma linha por item válido ({len(prata)} linhas)"] = len(prata) == len(
        item
    ) and not prata.duplicated(["id_pedido", "id_produto"]).any()
    resultados["prata não tem valores nulos"] = not prata.isna().any().any()
    resultados["dias_de_atraso > 0 somente em itens ATRASADO"] = (
        (prata["dias_de_atraso"] > 0) == atrasado
    ).all()

    # Os totais precisam sobreviver a cada camada: bronze -> prata -> ouro.
    faturamento = ouro["faturamento_total"].sum()
    em_atraso = ouro["valor_em_atraso"].sum()
    resultados[f"faturamento igual da bronze válida à ouro (R$ {faturamento})"] = (
        item["valor_item"].sum() == prata["valor_item"].sum() == faturamento
    )
    resultados[f"quantidade igual da bronze válida à ouro ({ouro['quantidade_vendida'].sum()})"] = (
        item["quantidade"].sum() == prata["quantidade"].sum() == ouro["quantidade_vendida"].sum()
    )
    resultados[f"valor em atraso igual na prata e na ouro (R$ {em_atraso})"] = (
        prata.loc[atrasado, "valor_item"].sum() == em_atraso
    )
    return resultados


def main() -> None:
    configurar_logs()
    relatar(log, verificar())


if __name__ == "__main__":
    main()
