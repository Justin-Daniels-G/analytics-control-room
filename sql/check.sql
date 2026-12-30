-- Independent monthly controls. The join under review never appears here.
SELECT month, COUNT(DISTINCT account) AS members, SUM(cents) AS billed,
       (SELECT COUNT(*) FROM tickets t WHERE t.month = l.month) AS tickets
FROM lines l WHERE month IN (:prior, :current)
GROUP BY month ORDER BY month
