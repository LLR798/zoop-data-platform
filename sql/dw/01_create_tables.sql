-- Data Warehouse da Zoop: modelo estrela.
-- Idempotente: pode ser executado mais de uma vez.

-- Chave no formato AAAAMMDD.
CREATE TABLE IF NOT EXISTS dim_tempo (
    sk_tempo   INTEGER     PRIMARY KEY,
    data       DATE        NOT NULL UNIQUE,
    ano        SMALLINT    NOT NULL,
    trimestre  SMALLINT    NOT NULL,
    mes        SMALLINT    NOT NULL,
    nome_mes   VARCHAR(10) NOT NULL,
    dia        SMALLINT    NOT NULL,
    dia_semana VARCHAR(10) NOT NULL,
    dia_util   BOOLEAN     NOT NULL  -- segunda a sexta, sem considerar feriados
);

-- SCD Tipo 1: mudanças sobrescrevem o valor anterior.
CREATE TABLE IF NOT EXISTS dim_produto (
    sk_produto     INTEGER       GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_produto     INTEGER       NOT NULL UNIQUE,  -- código natural
    nome_produto   VARCHAR(120)  NOT NULL,
    categoria      VARCHAR(60)   NOT NULL,
    preco_unitario NUMERIC(10,2) NOT NULL
);

-- SCD Tipo 2: cada mudança de cidade ou estado cria uma nova versão.
-- A versão vale de valid_from (inclusive) até valid_to (exclusive).
CREATE TABLE IF NOT EXISTS dim_cliente (
    sk_cliente INTEGER      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_cliente INTEGER      NOT NULL,  -- código natural, repete-se entre versões
    nome       VARCHAR(120) NOT NULL,
    cidade     VARCHAR(80)  NOT NULL,
    estado     CHAR(2)      NOT NULL,
    valid_from DATE         NOT NULL,
    valid_to   DATE,
    vigente    BOOLEAN      NOT NULL,
    UNIQUE (id_cliente, valid_from),
    CHECK (valid_to > valid_from),
    CHECK (vigente = (valid_to IS NULL))
);

-- O banco garante no máximo uma versão vigente por cliente.
CREATE UNIQUE INDEX IF NOT EXISTS uq_dim_cliente_vigente
    ON dim_cliente (id_cliente) WHERE vigente;

-- Grão: uma linha por item de pedido.
CREATE TABLE IF NOT EXISTS fato_vendas (
    id_pedido       INTEGER       NOT NULL,  -- código natural do pedido
    sk_tempo        INTEGER       NOT NULL REFERENCES dim_tempo (sk_tempo),  -- data do pedido
    sk_cliente      INTEGER       NOT NULL REFERENCES dim_cliente (sk_cliente),
    sk_produto      INTEGER       NOT NULL REFERENCES dim_produto (sk_produto),
    status_derivado VARCHAR(10)   NOT NULL,
    dias_de_atraso  INTEGER       NOT NULL,
    quantidade      INTEGER       NOT NULL,
    valor_item      NUMERIC(12,2) NOT NULL,
    PRIMARY KEY (id_pedido, sk_produto)
);

CREATE INDEX IF NOT EXISTS idx_fato_vendas_tempo ON fato_vendas (sk_tempo);
CREATE INDEX IF NOT EXISTS idx_fato_vendas_cliente ON fato_vendas (sk_cliente);
CREATE INDEX IF NOT EXISTS idx_fato_vendas_produto ON fato_vendas (sk_produto);
