# Governança de dados da Zoop

Catálogo do Data Warehouse, linhagem do faturamento e regras de qualidade do pipeline.

- **Data de referência:** 2024-06-15 em todos os cálculos que dependem de "hoje".
- **Atualização:** a cada execução de `python main.py`.
- **Definições oficiais das tabelas:** `sql/oltp/01_create_tables.sql` e `sql/dw/01_create_tables.sql`.

## 1. Catálogo de dados

Banco `zoop_dw`, modelo estrela. SK é a surrogate key: um inteiro gerado no DW, sem significado de negócio.

### fato_vendas

Uma linha por item de pedido. Recarregada por completo a cada execução.

| Campo | Tipo | Descrição |
|---|---|---|
| `id_pedido` | INTEGER, PK | Código natural do pedido no OLTP |
| `sk_produto` | INTEGER, PK, FK | Produto vendido |
| `sk_tempo` | INTEGER, FK | Data do pedido |
| `sk_cliente` | INTEGER, FK | Versão do cliente vigente na data do pedido |
| `status_derivado` | VARCHAR(10) | `PAGO`, `ATRASADO` ou `EM_DIA`, calculado a partir das datas |
| `dias_de_atraso` | INTEGER | Dias entre o vencimento e a data de referência; 0 se pago ou não vencido |
| `quantidade` | INTEGER | Unidades vendidas |
| `valor_item` | NUMERIC(12,2) | Valor cobrado pelo item, em reais |

### dim_cliente

Uma linha por versão do cliente (SCD Tipo 2). Mudança de cidade ou estado cria uma versão.

| Campo | Tipo | Descrição |
|---|---|---|
| `sk_cliente` | INTEGER, PK | Identifica a versão |
| `id_cliente` | INTEGER | Código natural; repete-se entre as versões |
| `nome` | VARCHAR(120) | Nome do cliente (dado pessoal) |
| `cidade` | VARCHAR(80) | Cidade nesta versão |
| `estado` | CHAR(2) | UF nesta versão |
| `valid_from` | DATE | Início da vigência, inclusive; 1900-01-01 na primeira versão |
| `valid_to` | DATE | Fim da vigência, exclusive; nulo na versão vigente |
| `vigente` | BOOLEAN | Verdadeiro só na versão atual |

### dim_produto

Uma linha por produto (SCD Tipo 1: mudanças sobrescrevem).

| Campo | Tipo | Descrição |
|---|---|---|
| `sk_produto` | INTEGER, PK | Identifica o produto no DW |
| `id_produto` | INTEGER, único | Código natural |
| `nome_produto` | VARCHAR(120) | Nome no catálogo |
| `categoria` | VARCHAR(60) | Categoria do produto |
| `preco_unitario` | NUMERIC(10,2) | Preço atual de catálogo; para faturamento, use `fato_vendas.valor_item` |

### dim_tempo

Uma linha por dia, cobrindo os anos em que houve pedido.

| Campo | Tipo | Descrição |
|---|---|---|
| `sk_tempo` | INTEGER, PK | Data no formato AAAAMMDD |
| `data` | DATE, único | Data |
| `ano`, `trimestre`, `mes`, `dia` | SMALLINT | Partes da data |
| `nome_mes` | VARCHAR(10) | Nome do mês |
| `dia_semana` | VARCHAR(10) | Nome do dia da semana |
| `dia_util` | BOOLEAN | Segunda a sexta; não considera feriados |

### Dados pessoais

| Dado | Onde existe |
|---|---|
| Nome | OLTP, bronze, prata e DW |
| E-mail e data de nascimento | OLTP e bronze; não seguem adiante porque a análise não precisa deles |

O log de qualidade registra apenas códigos, nunca nomes ou e-mails. Os dados deste projeto são fictícios; com dados reais, a pasta `datalake/` não deveria ir para o GitHub.

## 2. Linhagem do faturamento

```mermaid
flowchart TD
    csv["pedidos.csv<br/>valor_item"] -->|src/oltp/carga.py| oltp["OLTP<br/>pedido_item.valor_item"]
    oltp -->|src/ingestao/bronze.py| bronze["Bronze<br/>pedido_item.parquet"]
    bronze -->|src/qualidade.py| valida{"Linha válida?"}
    valida -->|não| log["logs/qualidade.log"]
    valida -->|sim| prata["Prata<br/>pedidos_enriquecidos.parquet"]
    prata -->|src/ingestao/ouro.py| ouro["Ouro<br/>faturamento_total"]
    prata -->|src/etl/carga_dw.py| fato["DW<br/>fato_vendas.valor_item"]
    fato --> indicador["Faturamento<br/>SUM(valor_item)"]
```

| Passo | O que acontece com o valor |
|---|---|
| CSV → OLTP | Conferido contra quantidade × preço da primeira ocorrência do produto; gravado como NUMERIC |
| OLTP → bronze | Copiado sem alteração, em decimal |
| Bronze → prata | Itens inválidos são rejeitados; os demais recebem cliente, produto e status derivado, sem mudar o valor |
| Prata → ouro | Somado por mês do pedido e categoria |
| Prata → fato | Copiado; os códigos naturais viram surrogate keys |

**Definição do indicador:** soma de `valor_item` de todos os pedidos, pagos ou não, no mês da data do pedido. A cada execução, o pipeline confere que o total é o mesmo na prata, na ouro e na fato: R$ 10.589,40.

O **valor em atraso** segue o mesmo caminho, somando apenas itens com `status_derivado = 'ATRASADO'`: R$ 3.162,90.

## 3. Regras de qualidade

### Aplicadas entre a bronze e a prata

Implementadas em `src/qualidade.py`. A bronze mantém o dado original, e as linhas rejeitadas ficam registradas em `logs/qualidade.log`.

| Regra no log | O que verifica | Ação |
|---|---|---|
| `duplicado` | Chave repetida em cliente, produto, pedido ou item | Mantém a primeira ocorrência e rejeita as demais |
| `valor_negativo` | `valor_item` negativo ou nulo | Rejeita o item |
| `quantidade_nao_positiva` | `quantidade` zero, negativa ou nula | Rejeita o item |
| `preco_nao_positivo` | `preco_unitario` zero, negativo ou nulo | Rejeita o produto e seus itens |
| `cliente_invalido` | Pedido sem cliente ou com cliente inexistente | Rejeita o pedido e seus itens |
| `pedido_invalido` | Item de pedido inexistente ou rejeitado | Rejeita o item |
| `produto_invalido` | Item de produto inexistente ou rejeitado | Rejeita o item |
| `DIVERGENCIA` | `status_pagamento` diferente de `status_derivado` | Apenas registra; a análise usa o status derivado |

Com os dados do projeto, nenhuma linha é rejeitada, porque as constraints do OLTP já barram esses casos. As rejeições são exercitadas em `tests/test_qualidade.py`.

São esperadas **6 divergências**: pedidos 5002, 5007, 5011, 5017, 5023 e 5029, todos `ABERTO` na origem e já vencidos.

### Aplicadas em outros pontos

| Onde | O que garante | Se falhar |
|---|---|---|
| Carga do OLTP | Produtos deduplicados, cabeçalho do pedido coerente, valor igual a quantidade × preço | Nada é gravado |
| Constraints do OLTP e do DW | Chaves, referências, status válidos, uma única versão vigente por cliente | O banco recusa a gravação |
| Conferência do Data Lake | Bronze igual ao OLTP e totais iguais entre as camadas | O DW não é carregado |
| Carga do DW | Cada item vira exatamente uma linha na fato | Dimensões e fato são desfeitas |
| Conferência do DW | Fato igual à prata, indicadores iguais à ouro, histórico de clientes sem buracos | O pipeline termina com erro |
