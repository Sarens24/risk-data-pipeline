-- Scenario helper: make one ticker's staged price for the date identical to
-- its most recent clean close, so it looks like the feed stopped updating.
UPDATE prices_staging ps
SET close_price = (
    SELECT mp.close_price
    FROM market_prices mp
    JOIN security_master s ON s.security_id = mp.security_id
    WHERE s.ticker = ps.ticker
      AND mp.price_date < ps.price_date
    ORDER BY mp.price_date DESC
    LIMIT 1)
WHERE ps.ticker = :ticker
  AND ps.price_date = :as_of_date;