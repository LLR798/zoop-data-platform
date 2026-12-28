"""Prova que as regras de qualidade rejeitam dados ruins.

As constraints do OLTP barram esses casos na origem, então os dados do projeto nunca
acionam as rejeições. Aqui elas são exercitadas com linhas inválidas em memória.

Uso, a partir da raiz do projeto:  python -m unittest -v
"""

import unittest

import pandas as pd

from src.ingestao.prata import derivar_status
from src.qualidade import registrar_divergencias, validar


def tabelas_validas() -> dict[str, pd.DataFrame]:
    return {
        "cliente": pd.DataFrame({"id_cliente": [1, 2]}),
        "produto": pd.DataFrame({"id_produto": [101, 102], "preco_unitario": [10.0, 20.0]}),
        "pedido": pd.DataFrame({"id_pedido": [1, 2], "id_cliente": [1, 2]}),
        "pedido_item": pd.DataFrame(
            {
                "id_pedido": [1, 1, 2],
                "id_produto": [101, 102, 101],
                "quantidade": [1, 1, 2],
                "valor_item": [10.0, 20.0, 20.0],
            }
        ),
    }


class TestValidar(unittest.TestCase):
    def setUp(self):
        self.tabelas = tabelas_validas()

    def assert_rejeita(self, *trechos: str) -> dict[str, pd.DataFrame]:
        with self.assertLogs("qualidade", "ERROR") as logs:
            validas = validar(self.tabelas)
        self.assertEqual(len(logs.output), len(trechos), logs.output)
        for linha, trecho in zip(logs.output, trechos):
            self.assertIn(trecho, linha)
        return validas

    def test_dados_validos_passam_inteiros(self):
        with self.assertNoLogs("qualidade", "WARNING"):
            validas = validar(self.tabelas)
        for nome, df in self.tabelas.items():
            self.assertEqual(len(validas[nome]), len(df))

    def test_valor_negativo(self):
        self.tabelas["pedido_item"].loc[0, "valor_item"] = -10.0
        self.assertEqual(len(self.assert_rejeita("regra=valor_negativo")["pedido_item"]), 2)

    def test_valor_nulo(self):
        self.tabelas["pedido_item"].loc[0, "valor_item"] = None
        self.assert_rejeita("regra=valor_negativo")

    def test_quantidade_zero(self):
        self.tabelas["pedido_item"].loc[0, "quantidade"] = 0
        self.assert_rejeita("regra=quantidade_nao_positiva")

    def test_pedido_sem_cliente_valido_leva_os_itens_junto(self):
        self.tabelas["pedido"].loc[1, "id_cliente"] = 999
        validas = self.assert_rejeita("regra=cliente_invalido", "regra=pedido_invalido")
        self.assertEqual(validas["pedido"]["id_pedido"].tolist(), [1])
        self.assertEqual(len(validas["pedido_item"]), 2)

    def test_produto_com_preco_invalido_leva_os_itens_junto(self):
        self.tabelas["produto"].loc[1, "preco_unitario"] = -1.0
        self.assert_rejeita("regra=preco_nao_positivo", "regra=produto_invalido")

    def test_item_duplicado_mantem_a_primeira_ocorrencia(self):
        item = self.tabelas["pedido_item"]
        self.tabelas["pedido_item"] = pd.concat(
            [item, item.head(1).assign(valor_item=99.0)], ignore_index=True
        )
        validas = self.assert_rejeita("regra=duplicado")
        self.assertEqual(validas["pedido_item"]["valor_item"].tolist(), [10.0, 20.0, 20.0])


class TestStatusDerivado(unittest.TestCase):
    """Data de referência: 2024-06-15."""

    def setUp(self):
        self.df = derivar_status(
            pd.DataFrame(
                {
                    "id_pedido": [1, 2, 3, 4],
                    "data_pedido": ["2024-05-01"] * 4,
                    "data_vencimento": ["2024-06-14", "2024-06-15", "2024-06-20", "2024-05-10"],
                    "status_pagamento": ["ABERTO", "ABERTO", "ATRASADO", "PAGO"],
                }
            )
        )

    def test_regra_e_limite_do_vencimento(self):
        self.assertEqual(
            self.df["status_derivado"].tolist(), ["ATRASADO", "EM_DIA", "EM_DIA", "PAGO"]
        )
        self.assertEqual(self.df["dias_de_atraso"].tolist(), [1, 0, 0, 0])

    def test_divergencias_sao_registradas(self):
        with self.assertLogs("qualidade", "WARNING"):
            divergentes = registrar_divergencias(self.df)
        self.assertEqual(divergentes["id_pedido"].tolist(), [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
