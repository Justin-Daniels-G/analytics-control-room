-- Intentionally faulty candidate for the incident exercise.
SELECT month, account, SUM(cents) AS billed, COUNT(ticket_id) AS tickets
FROM lines LEFT JOIN tickets USING (month, account)
WHERE month IN (:prior, :current)
GROUP BY month, account
ORDER BY month, account
