-- Compare both directions so a missing bill or an extra account cannot disappear.
WITH months(month) AS (VALUES (:prior), (:current)),
expected AS (
  SELECT m.month, e.account, e.cents
  FROM months m JOIN enrollments e
    ON m.month >= e.starts AND m.month < e.ends
),
charged AS (
  SELECT month, account, cents FROM lines
  WHERE month IN (:prior, :current) AND kind = 'plan'
),
members AS (
  SELECT month, account FROM expected
  UNION
  SELECT month, account FROM charged
)
SELECT m.month, m.account, e.cents AS expected, c.cents AS charged
FROM members m
LEFT JOIN expected e USING (month, account)
LEFT JOIN charged c USING (month, account)
WHERE e.cents IS NOT c.cents
ORDER BY m.month, m.account
