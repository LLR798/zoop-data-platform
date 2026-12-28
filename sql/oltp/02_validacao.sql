-- Validações da 1ª etapa. Execute no DBeaver depois da carga.

-- 1) Contagem por tabela. Esperado: cliente 20, produto 10, pedido 35, pedido_item 36.
SELECT 'cliente' AS tabela, COUNT(*) AS linhas FROM cliente
UNION ALL
SELECT 'produto', COUNT(*) FROM produto
UNION ALL
SELECT 'pedido', COUNT(*) FROM pedido
UNION ALL
SELECT 'pedido_item', COUNT(*) FROM pedido_item
ORDER BY tabela;

-- 2) Itens cujo valor não bate com quantidade x preço. Esperado: 0 linhas.
--    Se a deduplicação tivesse mantido a versão errada de um produto, apareceria aqui.
SELECT i.id_pedido, i.id_produto, i.quantidade, p.preco_unitario, i.valor_item
FROM pedido_item i
JOIN produto p USING (id_produto)
WHERE i.valor_item <> i.quantidade * p.preco_unitario;

-- 3) Pedidos sem nenhum item (uma FK não impede esse caso). Esperado: 0 linhas.
SELECT pe.id_pedido
FROM pedido pe
LEFT JOIN pedido_item i USING (id_pedido)
WHERE i.id_pedido IS NULL;

-- 4) Pedidos e valor por status. Esperado: ABERTO 6 / 1507.50, ATRASADO 6 / 1655.40, PAGO 23 / 7426.50.
SELECT pe.status_pagamento,
       COUNT(DISTINCT pe.id_pedido) AS pedidos,
       SUM(i.valor_item)            AS valor_total
FROM pedido pe
JOIN pedido_item i USING (id_pedido)
GROUP BY pe.status_pagamento
ORDER BY pe.status_pagamento;
