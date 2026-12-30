-- Intentionally faulty change. A credit is incorrectly added to the invoice.
WITH charges AS (
    SELECT month, account, SUM(ABS(cents)) AS billed
    FROM lines WHERE month IN (:prior, :current)
    GROUP BY month, account
), support AS (
    SELECT month, account, COUNT(*) AS tickets
    FROM tickets WHERE month IN (:prior, :current)
    GROUP BY month, account
)
SELECT month, account, billed, COALESCE(tickets, 0) AS tickets
FROM charges LEFT JOIN support USING (month, account)
ORDER BY month, account
