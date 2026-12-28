-- Consultas da 3ª etapa. Execute no DBeaver, conectado ao banco zoop_dw.

-- 1) Faturamento por categoria e mês.
SELECT t.ano,
       t.mes,
       p.categoria,
       SUM(f.valor_item) AS faturamento,
       SUM(f.quantidade) AS quantidade,
       COALESCE(SUM(f.valor_item) FILTER (WHERE f.status_derivado = 'ATRASADO'), 0) AS valor_em_atraso
FROM fato_vendas f
JOIN dim_tempo t USING (sk_tempo)
JOIN dim_produto p USING (sk_produto)
GROUP BY t.ano, t.mes, p.categoria
ORDER BY t.ano, t.mes, p.categoria;

-- 2) As duas versões de um cliente alterado.
SELECT sk_cliente, id_cliente, nome, cidade, estado, valid_from, valid_to, vigente
FROM dim_cliente
WHERE id_cliente = 1
ORDER BY valid_from;

-- 3) Cada venda aponta para a versão do cliente vigente na data do pedido.
--    Depois da atualização, 5001 fica em Niteroi/RJ e 5021 em Sao Paulo/SP.
SELECT f.id_pedido, t.data AS data_pedido, c.sk_cliente, c.nome, c.cidade, c.estado, f.valor_item
FROM fato_vendas f
JOIN dim_tempo t USING (sk_tempo)
JOIN dim_cliente c USING (sk_cliente)
WHERE c.id_cliente = 1
ORDER BY t.data, f.id_pedido, f.sk_produto;

-- 4) Contagens. Depois da atualização: 26 versões, 20 vigentes, 36 vendas, 10589.40.
SELECT (SELECT COUNT(*) FROM dim_cliente)               AS versoes_cliente,
       (SELECT COUNT(*) FROM dim_cliente WHERE vigente) AS clientes_vigentes,
       (SELECT COUNT(*) FROM dim_produto)               AS produtos,
       (SELECT COUNT(*) FROM fato_vendas)               AS vendas,
       (SELECT SUM(valor_item) FROM fato_vendas)        AS faturamento;
