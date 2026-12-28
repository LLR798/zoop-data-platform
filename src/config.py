"""Caminhos e conexões compartilhados por todas as etapas."""

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, Engine, create_engine

RAIZ = Path(__file__).resolve().parents[1]
DADOS_BRUTOS = RAIZ / "data" / "raw"
SQL = RAIZ / "sql"
BRONZE = RAIZ / "datalake" / "bronze"
PRATA = RAIZ / "datalake" / "prata"
OURO = RAIZ / "datalake" / "ouro"
LOGS = RAIZ / "logs"

# "Hoje" para todos os cálculos. Fixa, para os indicadores serem reproduzíveis.
DATA_REFERENCIA = date(2024, 6, 15)

load_dotenv(RAIZ / ".env")


def _variavel(nome: str) -> str:
    valor = os.getenv(nome)
    if not valor:
        raise RuntimeError(f"Variável {nome} não definida. Confira o .env com base no .env.example")
    return valor


def _engine(prefixo: str) -> Engine:
    return create_engine(
        URL.create(
            "postgresql+psycopg2",
            username=_variavel(f"{prefixo}_USER"),
            password=_variavel(f"{prefixo}_PASSWORD"),
            host=_variavel(f"{prefixo}_HOST"),
            port=int(_variavel(f"{prefixo}_PORT")),
            database=_variavel(f"{prefixo}_DB"),
        )
    )


def engine_oltp() -> Engine:
    return _engine("OLTP")


def engine_dw() -> Engine:
    return _engine("DW")
