INSERT INTO market_prices (security_id, price_date, close_price, source)
SELECT s.security_id, p.price_date, p.close_price, p.source
FROM prices_staging p
JOIN security_master s ON s.ticker = p.ticker
WHERE p.price_date <= '2026-12-04'
  AND p.close_price IS NOT NULL
ON CONFLICT (security_id, price_date) DO NOTHING;