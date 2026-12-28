"""Orquestrador do pipeline da Zoop.

Uso:
    python main.py                        # pipeline completo
    python main.py --atualizar-clientes   # idem, aplicando antes as mudanças cadastrais

A ordem abaixo é a das dependências. Se uma etapa falha, as seguintes não rodam e o
processo termina com código 1.
"""

import argparse
import logging
import sys
import time
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from src.config import engine_dw, engine_oltp
from src.etl import carga_dw
from src.etl import validacao as validacao_dw
from src.ingestao import bronze, ouro, prata
from src.ingestao import validacao as validacao_lake
from src.logs import configurar_logs
from src.oltp import atualizacao_clientes, carga

log = logging.getLogger("pipeline")


def executar(nome: str, funcao: Callable, *args) -> None:
    log.info(">>> %s", nome)
    inicio = time.perf_counter()
    try:
        funcao(*args)
    except Exception:
        log.error("FALHA na etapa: %s", nome)
        raise
    log.info("<<< %s concluída em %.2fs", nome, time.perf_counter() - inicio)


def verificar_bancos() -> None:
    """Falha logo no início se algum banco estiver fora do ar."""
    for engine in (engine_oltp(), engine_dw()):
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))


def exigir_dw_carregado() -> None:
    """O histórico só nasce se o DW já conhecer a versão anterior de cada cliente."""
    with engine_dw().connect() as conn:
        if conn.execute(text("SELECT to_regclass('dim_cliente')")).scalar_one() is None:
            raise RuntimeError(
                "O DW ainda está vazio. Rode primeiro: python main.py (sem --atualizar-clientes)"
            )


def pipeline(atualizar_clientes: bool) -> None:
    executar("Verificação dos bancos", verificar_bancos)

    if atualizar_clientes:
        executar("Verificação da primeira carga do DW", exigir_dw_carregado)

    executar("OLTP", carga.povoar_se_vazio)
    if atualizar_clientes:
        executar("OLTP: mudanças cadastrais", atualizacao_clientes.main)

    executar("Data Lake: bronze", bronze.main)
    executar("Data Lake: qualidade e prata", prata.main)
    executar("Data Lake: ouro", ouro.main)
    executar("Conferência do Data Lake", validacao_lake.main)

    # Uma única transação: se a fato falhar, as dimensões também são desfeitas.
    with engine_dw().begin() as conn:
        executar("DW: dimensões", carga_dw.carregar_dimensoes, conn)
        executar("DW: fatos", carga_dw.carregar_fatos, conn)
    executar("Conferência do DW", validacao_dw.main)


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline de dados da Zoop")
    parser.add_argument(
        "--atualizar-clientes",
        action="store_true",
        help="aplica clientes_atualizacao.csv no OLTP antes de processar (SCD Tipo 2)",
    )
    args = parser.parse_args()

    configurar_logs()
    try:
        pipeline(args.atualizar_clientes)
    except OperationalError as erro:
        log.error("Banco inacessível. Rode: docker compose up -d --wait\n%s", erro.orig)
        sys.exit(1)
    except Exception:
        log.exception("Pipeline interrompido")
        sys.exit(1)
    log.info("Pipeline concluído com sucesso")


if __name__ == "__main__":
    main()
