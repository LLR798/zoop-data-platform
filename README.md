# Zoop Data Platform

Plataforma analítica local para a Zoop, e-commerce fictício. O projeto tira os relatórios de cima do banco de produção: os dados saem do banco transacional (OLTP), passam por um Data Lake em camadas e chegam a um Data Warehouse dimensional, com números confiáveis de faturamento e inadimplência.

Checkpoint de nível 1 da carreira de Engenharia de Dados da Alura. Tudo roda localmente com Docker, sem serviços pagos, e os dados são fictícios.

```mermaid
flowchart LR
    csv[CSVs brutos] --> oltp[(OLTP<br/>PostgreSQL)]
    oltp --> lake[Data Lake<br/>bronze / prata / ouro]
    lake --> dw[(Data Warehouse<br/>dimensional)]
```

| Etapa | Entrega | Situação |
|---|---|---|
| 1 | Banco transacional modelado e povoado | Concluída |
| 2 | Data Lake em camadas com Parquet | Concluída |
| 3 | ETL para o Data Warehouse, com SCD Tipo 2 em cliente | Concluída |
| 4 | Orquestração, versionamento e governança | Concluída |

Catálogo, linhagem e regras de qualidade estão em [docs/governanca.md](docs/governanca.md).

**Data de referência:** todo cálculo que depende de "hoje" usa `2024-06-15`, nunca a data da máquina.

## Estrutura

```text
.
├── main.py                    # orquestrador do pipeline
├── data/raw/                  # CSVs de origem, mantidos como chegaram
├── datalake/                  # gerado pela 2ª etapa
│   ├── bronze/                # cópia fiel das tabelas do OLTP
│   ├── prata/                 # itens de pedido enriquecidos
│   └── ouro/                  # indicadores por mês e categoria
├── sql/
│   ├── oltp/                  # tabelas do banco transacional e conferência
│   └── dw/                    # tabelas do Data Warehouse e consultas
├── src/
│   ├── config.py              # caminhos, conexões e data de referência
│   ├── oltp/                  # 1ª etapa: carga.py (e atualizacao_clientes.py, da 3ª)
│   ├── ingestao/              # 2ª etapa: bronze.py, prata.py, ouro.py e validacao.py
│   ├── etl/                   # 3ª etapa: carga_dw.py e validacao.py
│   ├── qualidade.py           # regras de qualidade, entre a bronze e a prata
│   └── logs.py                # configuração de log
├── tests/                     # testes das regras de qualidade e do status
├── docs/governanca.md         # catálogo, linhagem e regras de qualidade
├── logs/                      # gerado a cada execução, fora do Git
├── docker-compose.yml
├── requirements.txt
└── .env.example
```

## Como executar

Pré-requisitos: Docker com Docker Compose e Python 3.12 ou superior.

```bash
# 1. Configuração local
cp .env.example .env

# 2. Ambiente Python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Bancos OLTP e DW (--wait aguarda os dois aceitarem conexões)
docker compose up -d --wait

# 4. Pipeline completo
python main.py
```

O pipeline termina com `Pipeline concluído com sucesso`. Pode ser reexecutado à vontade, sem duplicar dados. Os logs ficam em `logs/pipeline.log` e `logs/qualidade.log`.

Para aplicar as mudanças cadastrais e ver o histórico de clientes nascer no DW, rode depois da primeira execução:

```bash
python main.py --atualizar-clientes
```

Para conectar pelo DBeaver, use host `localhost`, usuário `zoop` e senha `zoop123`:

| Banco | Nome | Porta padrão |
|---|---|---|
| OLTP | `zoop_oltp` | 5432 |
| Data Warehouse | `zoop_dw` | 5433 |

Para parar: `docker compose down`. Para também apagar os dados dos dois bancos e recomeçar do zero: `docker compose down -v`.

**Porta ocupada?** Mude `OLTP_PORT` ou `DW_PORT` no `.env` (por exemplo, `5442`), rode `docker compose up -d --wait` de novo e use a nova porta no DBeaver.

## 1ª etapa: banco transacional

```mermaid
erDiagram
    cliente ||--o{ pedido : faz
    pedido ||--|{ pedido_item : contem
    produto ||--o{ pedido_item : aparece_em

    cliente {
        int id_cliente PK
        varchar nome
        varchar email UK
        varchar cidade
        char estado
        date data_nascimento
        date data_atualizacao
    }
    produto {
        int id_produto PK
        varchar nome_produto
        varchar categoria
        numeric preco_unitario
    }
    pedido {
        int id_pedido PK
        int id_cliente FK
        date data_pedido
        varchar status_pagamento
        date data_vencimento
    }
    pedido_item {
        int id_pedido PK, FK
        int id_produto PK, FK
        int quantidade
        numeric valor_item
    }
```

### Como estruturar as tabelas para que cada entidade tenha responsabilidade única e integridade garantida?

Cada tabela descreve uma única coisa. `pedidos.csv` misturava duas: os dados do pedido, repetidos a cada item, e os itens em si. Separando `pedido` de `pedido_item`, cliente, data, status e vencimento ficam gravados uma vez só, e mudar o status de um pedido altera uma linha.

A integridade fica a cargo do banco, não do script. Chaves primárias impedem duplicatas, chaves estrangeiras impedem pedidos de clientes ou produtos inexistentes, e regras `CHECK` barram status desconhecido, quantidade zero e vencimento anterior ao pedido.

### Tratamento dos dados

- **Produtos duplicados:** das 30 linhas de `produtos.csv`, 20 repetem um `id_produto` com nome, categoria ou preço conflitante. Fica a primeira ocorrência, conforme a regra de negócio.
- **Prova da regra:** antes de gravar, a carga confere que todo `valor_item` é igual a `quantidade × preço` da versão mantida. Se não for, nada é gravado.
- **Pedidos divergentes:** se duas linhas do mesmo pedido discordarem sobre cliente, data, status ou vencimento, a carga para com erro.
- **Atualizações de clientes:** `clientes_atualizacao.csv` está em `data/raw/`, mas só será usado na 3ª etapa.

### Decisões

- **`valor_item` é gravado, mesmo sendo calculável.** Ele registra o valor cobrado na venda; se o preço do catálogo mudar, o histórico não muda junto.
- **`NUMERIC` para dinheiro.** Tipos de ponto flutuante acumulam erro de centavos.
- **A carga pode ser reexecutada.** Ela limpa e recarrega as quatro tabelas numa única transação: não duplica dados e, se falhar no meio, o banco volta ao estado anterior.
- **Deduplicação em Pandas, sem tabela de staging.** O volume é pequeno e os dados chegam ao banco já tratados.

### Como validar

Execute `sql/oltp/02_validacao.sql` no DBeaver ou pelo terminal:

```bash
docker compose exec -T postgres_oltp psql -U zoop -d zoop_oltp < sql/oltp/02_validacao.sql
```

| Verificação | Esperado |
|---|---|
| Linhas em `cliente`, `produto`, `pedido` e `pedido_item` | 20, 10, 35 e 36 |
| Itens com valor diferente de quantidade × preço | 0 |
| Pedidos sem item | 0 |
| Pedidos e valor por status | ABERTO 6 / 1507.50, ATRASADO 6 / 1655.40, PAGO 23 / 7426.50 |

Rodar `python -m src.oltp.carga` uma segunda vez deve manter as mesmas contagens.

## 2ª etapa: Data Lake

### Como organizar as camadas para preservar o dado bruto e entregar dados progressivamente enriquecidos?

Cada camada só lê a anterior e tem um papel próprio. Apenas a bronze acessa o banco; se uma regra da prata ou da ouro mudar, basta reprocessar a partir dela, sem voltar à produção.

| Camada | Arquivos | Uma linha por | O que acontece |
|---|---|---|---|
| Bronze | `cliente`, `produto`, `pedido`, `pedido_item` | Linha da tabela de origem | Cópia fiel, sem transformação |
| Prata | `pedidos_enriquecidos` | Item de pedido | Junção das quatro tabelas, datas padronizadas, atraso e status derivados |
| Prata | `clientes`, `produtos` | Cliente, produto | Cadastros limpos, que alimentam as dimensões do DW |
| Ouro | `indicadores_mes_categoria` | Mês do pedido e categoria | Faturamento, quantidade vendida e valor em atraso |

### Colunas derivadas na prata

| Coluna | Regra |
|---|---|
| `status_derivado` | `PAGO` se o status de origem é `PAGO`; `ATRASADO` se não pago e vencido antes de 2024-06-15; `EM_DIA` nos demais casos |
| `dias_de_atraso` | Dias entre o vencimento e 2024-06-15 para pedidos não pagos; `0` para pagos ou ainda não vencidos |

### Divergências de status

Seis dos 35 pedidos (5002, 5007, 5011, 5017, 5023 e 5029) estão como `ABERTO` na origem, mas já venceram. Na prata eles são `ATRASADO`. O efeito é grande: a inadimplência é de R$ 3.162,90, contra R$ 1.655,40 se fosse usado o status de origem.

As duas colunas ficam na prata, para a divergência continuar visível. Nenhum pedido está `EM_DIA`, porque o último vencimento da base é 2024-06-02.

### Decisões

- **Bronze com os tipos originais.** Os valores continuam decimais; o padrão do Pandas converteria para ponto flutuante já na leitura.
- **Extração em um único instante.** As quatro tabelas são lidas na mesma transação, para a bronze não juntar versões diferentes do banco.
- **E-mail e data de nascimento ficam só na bronze.** A análise não precisa deles, então o dado pessoal não é replicado.
- **Faturamento total inclui todos os pedidos,** pagos ou não, no mês da data do pedido.
- **`valor_em_atraso` também segue o mês do pedido,** não o do vencimento. Ele usa o `status_derivado`.
- **Sem linha para combinação sem venda.** Um mês em que a categoria não vendeu não aparece na ouro.

### Como validar

```bash
python -m src.ingestao.validacao
```

O script compara a bronze com o OLTP e confere se os totais se mantêm da bronze à ouro. As dez verificações devem mostrar `[OK]`.

| Verificação | Esperado |
|---|---|
| Linhas em `pedidos_enriquecidos` e na ouro | 36 e 23 |
| Pedidos com status divergente | 6 |
| Faturamento total | 10589.40 |
| Quantidade vendida | 62 |
| Valor em atraso | 3162.90 |

Parquet é binário e não abre em editor de texto. Para ver o conteúdo:

```bash
python -c "import pandas as pd; print(pd.read_parquet('datalake/ouro/indicadores_mes_categoria.parquet').to_string())"
```

## 3ª etapa: Data Warehouse

```mermaid
erDiagram
    dim_tempo ||--o{ fato_vendas : quando
    dim_cliente ||--o{ fato_vendas : quem
    dim_produto ||--o{ fato_vendas : o_que

    fato_vendas {
        int id_pedido PK
        int sk_produto PK, FK
        int sk_tempo FK
        int sk_cliente FK
        varchar status_derivado
        int dias_de_atraso
        int quantidade
        numeric valor_item
    }
    dim_tempo {
        int sk_tempo PK "AAAAMMDD"
        date data
        int ano
        int trimestre
        int mes
        varchar nome_mes
        int dia
        varchar dia_semana
        bool dia_util
    }
    dim_cliente {
        int sk_cliente PK
        int id_cliente "código natural"
        varchar nome
        varchar cidade
        char estado
        date valid_from
        date valid_to
        bool vigente
    }
    dim_produto {
        int sk_produto PK
        int id_produto UK "código natural"
        varchar nome_produto
        varchar categoria
        numeric preco_unitario
    }
```

O grão da `fato_vendas` é uma linha por item de pedido.

### Como carregar dimensões e fatos com surrogate keys, preservando o histórico do cliente?

As dimensões são carregadas antes da fato, porque é nelas que as surrogate keys nascem. Para cada cliente que chega da prata, o ETL busca a versão vigente pelo código natural e decide:

| Situação | Ação |
|---|---|
| Cliente desconhecido | Cria a primeira versão |
| Cidade ou estado mudou | Encerra a vigente (`valid_to` = `data_atualizacao`, `vigente` = falso) e cria outra a partir dessa data |
| Nada mudou | Não faz nada |

Depois, cada item de pedido troca os códigos naturais por surrogate keys. No cliente, vale a versão em que `valid_from <= data_pedido < valid_to`, então uma venda antiga continua na cidade em que o cliente morava.

### Decisões

- **`data_atualizacao` entrou na tabela `cliente` do OLTP.** Sem ela, a data da mudança se perderia antes de chegar ao DW, e `valid_to` não teria de onde vir.
- **A primeira versão começa em 1900-01-01.** A origem não informa desde quando o cadastro vale; com uma data antiga, toda venda encontra uma versão.
- **`valid_to` é exclusivo.** Um pedido feito no próprio dia da mudança usa a versão nova, e nenhuma data pertence a duas versões.
- **A fato é recarregada por completo.** As mudanças chegam com data retroativa, então vendas já carregadas podem passar a apontar para outra versão. Aqui, isso acontece com cinco pedidos.
- **Nome é Tipo 1.** Só cidade e estado são rastreados; uma correção de nome vale para todas as versões.
- **Tudo em uma transação.** Se algo falhar, o DW volta ao estado anterior.

### Exercitando o SCD Tipo 2

Primeiro é preciso ter rodado `python main.py` com o cadastro original, para o DW conhecer a versão antiga. Depois:

```bash
python main.py --atualizar-clientes
```

O log deve mostrar `dim_cliente: 0 novos, 6 versionados`. Uma nova execução deve mostrar `0 versionados`.

Depois desse ponto, rodar `python -m src.oltp.carga` diretamente devolve o OLTP ao cadastro original, e o ETL recusa a carga para não corromper o histórico. Para repetir o exercício, recomece com `docker compose down -v`.

### Como validar

```bash
python -m src.etl.validacao
docker compose exec -T postgres_dw psql -U zoop -d zoop_dw < sql/dw/02_consultas.sql
```

As seis verificações do primeiro comando devem mostrar `[OK]`. O segundo mostra o faturamento por categoria e mês e as versões do cliente 1.

| Verificação | Primeira carga | Após a atualização |
|---|---|---|
| Versões em `dim_cliente` | 20 | 26 |
| Versões encerradas | 0 | 6 |
| Produtos e dias em `dim_tempo` | 10 e 366 | 10 e 366 |
| Linhas em `fato_vendas` | 36 | 36 |
| Faturamento total | 10589.40 | 10589.40 |
| Cidade do cliente 1 nos pedidos 5001 e 5021 | Niteroi e Niteroi | Niteroi e Sao Paulo |

## 4ª etapa: orquestração e governança

### Como garantir a ordem das dependências, o versionamento colaborativo e a rastreabilidade?

**Ordem:** o `main.py` executa as etapas em sequência, e uma falha impede as seguintes.

```mermaid
flowchart LR
    a[OLTP] --> b[Bronze] --> c[Qualidade<br/>e prata] --> d[Ouro] --> e[Conferência<br/>do lake] --> f[Dimensões] --> g[Fatos] --> h[Conferência<br/>do DW]
```

**Versionamento:** o desenvolvimento acontece na branch `develop` e chega à `main` por Pull Request. Credenciais, ambiente virtual e logs ficam fora do repositório.

**Rastreabilidade:** o [documento de governança](docs/governanca.md) descreve cada campo do DW e o caminho do faturamento desde a origem, e os logs registram o que cada execução fez.

### Decisões

- **O OLTP só recebe os CSVs na primeira execução.** Recarregar a cada vez desfaria as mudanças cadastrais feitas depois.
- **Linha inválida é rejeitada; o restante segue.** A bronze mantém o original e o log diz qual regra falhou. Já uma divergência entre camadas interrompe o pipeline.
- **Dimensões e fatos na mesma transação.** Se a fato falhar, as dimensões também são desfeitas.
- **Divergência de status não rejeita o pedido.** A venda é real; só o status da origem está desatualizado.

### Como validar

```bash
python -m unittest -v    # 9 testes, não precisa dos bancos
python main.py           # 16 verificações [OK] ao longo da execução
cat logs/qualidade.log   # 0 rejeitadas e 6 divergências por execução
```

### Executando uma etapa por vez

Útil para estudar ou depurar:

```bash
python -m src.ingestao.bronze
python -m src.ingestao.prata
python -m src.ingestao.ouro
python -m src.ingestao.validacao
python -m src.etl.carga_dw
python -m src.etl.validacao
```
