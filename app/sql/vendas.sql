SELECT m.codprod,
       SUM(m.qt) AS qt,
       SUM(m.qt * m.punit) AS venda,
       SUM(m.qt * NVL(m.custofin, 0)) AS custo_total,
       MAX((SELECT MAX(e.pvendaatac) FROM pcembalagem e
             WHERE e.codprod = m.codprod AND e.codfilial = m.codfilial
               AND NVL(e.qtunit, 1) = 1)) AS pvendaatac
  FROM pcmov m
 WHERE m.codfilial = :filial
   AND m.dtmov >= :dia
   AND m.dtmov <  :dia + 1
   AND m.codoper = 'S'
   AND m.dtcancel IS NULL
 GROUP BY m.codprod
