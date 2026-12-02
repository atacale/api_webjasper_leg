WITH emb AS (
  SELECT e.codprod, e.codauxiliar, e.pvenda, e.pvendaatac, e.dtinativo,
         ROW_NUMBER() OVER (
           PARTITION BY e.codprod
           ORDER BY CASE WHEN e.dtinativo IS NULL OR e.dtinativo > :dia THEN 0 ELSE 1 END,
                    CASE WHEN e.codauxiliar = p.codauxiliar THEN 0 ELSE 1 END,
                    e.codauxiliar) rn
    FROM pcembalagem e
    JOIN pcprodut p ON p.codprod = e.codprod
   WHERE e.codfilial = :filial
     AND NVL(e.qtunit, 1) = 1
     AND NVL(e.codauxiliar, 0) > 0
)
SELECT p.codprod, emb.codauxiliar AS ean, p.descricao,
       p.alturam3, p.larguram3, p.comprimentom3, p.pesoliq,
       d.descricao AS secao, c.descricao AS subsecao,
       g.categoria, sg.subcategoria,
       s.custofin, emb.pvenda, emb.pvendaatac, s.qtestger,
       p.dtcadastro, f.cgc, p.dtexclusao, emb.dtinativo, p.prazoval
  FROM pcprodut p
  JOIN pcest s ON s.codprod = p.codprod AND s.codfilial = :filial
  LEFT JOIN emb ON emb.codprod = p.codprod AND emb.rn = 1
  LEFT JOIN pcdepto d ON d.codepto = p.codepto
  LEFT JOIN pcsecao c ON c.codsec = p.codsec
  LEFT JOIN pccategoria g ON g.codsec = p.codsec AND g.codcategoria = p.codcategoria
  LEFT JOIN pcsubcategoria sg ON sg.codsec = p.codsec
       AND sg.codcategoria = p.codcategoria AND sg.codsubcategoria = p.codsubcategoria
  LEFT JOIN pcfornec f ON f.codfornec = p.codfornec
 WHERE ((p.dtexclusao IS NULL OR p.dtexclusao > :dia) AND (s.qtestger > 0 OR s.dtultsaida >= :dia - 90))
    OR (p.dtexclusao BETWEEN :dia - 90 AND :dia)
    OR (emb.dtinativo BETWEEN :dia - 90 AND :dia)
