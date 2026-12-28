-- Modelo transacional (OLTP) da Zoop, normalizado em 3FN.
-- Idempotente: pode ser executado mais de uma vez.

CREATE TABLE IF NOT EXISTS cliente (
    id_cliente      INTEGER      PRIMARY KEY,
    nome            VARCHAR(120) NOT NULL,
    email           VARCHAR(160) NOT NULL UNIQUE,
    cidade          VARCHAR(80)  NOT NULL,
    estado          CHAR(2)      NOT NULL CHECK (estado ~ '^[A-Z]{2}$'),
    data_nascimento DATE         NOT NULL,
    -- Quando a última mudança cadastral entrou em vigor. Nulo: nunca mudou.
    data_atualizacao DATE
);

-- Para bancos criados antes de a coluna existir.
ALTER TABLE cliente ADD COLUMN IF NOT EXISTS data_atualizacao DATE;

CREATE TABLE IF NOT EXISTS produto (
    id_produto     INTEGER       PRIMARY KEY,
    nome_produto   VARCHAR(120)  NOT NULL,
    categoria      VARCHAR(60)   NOT NULL,
    preco_unitario NUMERIC(10,2) NOT NULL CHECK (preco_unitario > 0)
);

-- Cabeçalho do pedido: um registro por pedido.
CREATE TABLE IF NOT EXISTS pedido (
    id_pedido        INTEGER     PRIMARY KEY,
    id_cliente       INTEGER     NOT NULL REFERENCES cliente (id_cliente),
    data_pedido      DATE        NOT NULL,
    status_pagamento VARCHAR(10) NOT NULL
        CHECK (status_pagamento IN ('PAGO', 'ABERTO', 'ATRASADO')),
    data_vencimento  DATE        NOT NULL,
    CHECK (data_vencimento >= data_pedido)
);

-- Itens: um registro por produto dentro do pedido.
CREATE TABLE IF NOT EXISTS pedido_item (
    id_pedido  INTEGER       NOT NULL REFERENCES pedido (id_pedido),
    id_produto INTEGER       NOT NULL REFERENCES produto (id_produto),
    quantidade INTEGER       NOT NULL CHECK (quantidade > 0),
    -- Valor cobrado no momento da venda: não muda se o preço do catálogo mudar.
    valor_item NUMERIC(12,2) NOT NULL CHECK (valor_item >= 0),
    PRIMARY KEY (id_pedido, id_produto)
);

-- O PostgreSQL não indexa chaves estrangeiras automaticamente.
-- (pedido_item.id_pedido já é coberto pela chave primária composta.)
CREATE INDEX IF NOT EXISTS idx_pedido_cliente ON pedido (id_cliente);
CREATE INDEX IF NOT EXISTS idx_pedido_item_produto ON pedido_item (id_produto);
