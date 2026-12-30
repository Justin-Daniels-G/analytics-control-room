-- Aggregate BOTH sources to a common monthly grain before joining.
WITH charges AS (
    SELECT month, account, SUM(cents) AS billed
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
