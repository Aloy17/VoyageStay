-- VoyageStay Step 7: SQL Analysis and Query Optimization

-- @name: create_seasonal_view
-- E. SQL View: Seasonal Stay Analysis
-- Season definitions match the Pandas pipeline (based on check-in month):
--   Winter: Dec, Jan, Feb | Summer: Mar, Apr, May
--   Monsoon: Jun-Sep      | Post-monsoon: Oct, Nov
CREATE VIEW IF NOT EXISTS seasonal_stay_analysis AS
SELECT
    CASE
        WHEN CAST(strftime('%m', check_in_date) AS INTEGER) IN (12, 1, 2)
            THEN 'Winter'
        WHEN CAST(strftime('%m', check_in_date) AS INTEGER) IN (3, 4, 5)
            THEN 'Summer'
        WHEN CAST(strftime('%m', check_in_date) AS INTEGER) IN (6, 7, 8, 9)
            THEN 'Monsoon'
        ELSE 'Post-monsoon'
    END AS season,
    COUNT(*) AS reservation_count,
    ROUND(
        AVG(CAST(julianday(check_out_date) - julianday(check_in_date) AS INTEGER)),
        2
    ) AS avg_length_of_stay,
    MIN(
        CAST(julianday(check_out_date) - julianday(check_in_date) AS INTEGER)
    ) AS min_length_of_stay,
    MAX(
        CAST(julianday(check_out_date) - julianday(check_in_date) AS INTEGER)
    ) AS max_length_of_stay
FROM reservations
GROUP BY season;

-- @name: query_seasonal_view
SELECT
    season,
    reservation_count,
    avg_length_of_stay,
    min_length_of_stay,
    max_length_of_stay
FROM seasonal_stay_analysis
ORDER BY reservation_count DESC;

-- @name: join_reservations
-- A. JOINs: Reservation details across guests, rooms, and hotels
SELECT
    r.booking_ref,
    g.full_name AS guest_name,
    h.name AS hotel_name,
    rm.room_number,
    r.check_in_date,
    r.check_out_date
FROM reservations r
JOIN guests g ON r.guest_id = g.guest_id
JOIN rooms rm ON r.room_id = rm.room_id
JOIN hotels h ON rm.hotel_id = h.hotel_id
ORDER BY r.reservation_id DESC
LIMIT ?;

-- @name: reservations_per_hotel
-- B. Aggregate: Reservations per hotel
SELECT
    h.hotel_code,
    h.name AS hotel_name,
    COUNT(r.reservation_id) AS reservation_count
FROM hotels h
LEFT JOIN rooms rm ON h.hotel_id = rm.hotel_id
LEFT JOIN reservations r ON rm.room_id = r.room_id
GROUP BY h.hotel_id, h.hotel_code, h.name
ORDER BY reservation_count DESC;

-- @name: seasonal_aggregates
-- B. Aggregate: Reservation counts and average stay by season
SELECT
    season,
    reservation_count,
    avg_length_of_stay
FROM seasonal_stay_analysis
ORDER BY reservation_count DESC;

-- @name: revenue_by_currency
-- B. Aggregate: Total collected payment revenue by currency.
-- Only Completed payments count as collected revenue (Pending and Refunded
-- payments are excluded). Aggregated directly on payments to avoid
-- double-counting.
SELECT
    currency_code,
    COUNT(*) AS payment_count,
    ROUND(SUM(amount_original), 2) AS total_original_amount,
    ROUND(SUM(amount_inr), 2) AS total_inr_amount
FROM payments
WHERE payment_status = 'Completed'
GROUP BY currency_code
ORDER BY total_inr_amount DESC;

-- @name: total_inr_revenue
-- B. Aggregate: Total collected INR-equivalent payment revenue.
-- Excludes Pending and Refunded payments.
SELECT
    COUNT(*) AS payment_count,
    ROUND(SUM(amount_inr), 2) AS total_inr_revenue
FROM payments
WHERE payment_status = 'Completed';

-- @name: hotel_performance_cte_and_rank
-- C & D. CTE + Window Function: Hotel performance and revenue RANK()
-- Reservations and payments are aggregated in separate CTEs to prevent
-- multi-payment fan-out from inflating reservation counts.
-- Only Completed payments count as collected hotel revenue.
WITH hotel_reservations AS (
    SELECT
        rm.hotel_id,
        COUNT(r.reservation_id) AS total_reservations,
        SUM(CASE WHEN r.status != 'Cancelled' THEN 1 ELSE 0 END)
            AS active_reservations
    FROM rooms rm
    LEFT JOIN reservations r ON rm.room_id = r.room_id
    GROUP BY rm.hotel_id
),
hotel_revenue AS (
    SELECT
        rm.hotel_id,
        ROUND(COALESCE(SUM(p.amount_inr), 0), 2) AS total_inr_revenue
    FROM rooms rm
    LEFT JOIN reservations r ON rm.room_id = r.room_id
    LEFT JOIN payments p
        ON r.reservation_id = p.reservation_id
        AND p.payment_status = 'Completed'
    GROUP BY rm.hotel_id
)
SELECT
    RANK() OVER (ORDER BY rv.total_inr_revenue DESC) AS revenue_rank,
    h.name AS hotel_name,
    hr.total_reservations,
    hr.active_reservations,
    rv.total_inr_revenue
FROM hotels h
JOIN hotel_reservations hr ON h.hotel_id = hr.hotel_id
JOIN hotel_revenue rv ON h.hotel_id = rv.hotel_id
ORDER BY revenue_rank;

-- @name: running_total_revenue
-- D. Window Function: Daily collected payment revenue and running total.
-- Only Completed payments count as collected revenue (Pending and Refunded
-- payments are excluded).
WITH daily_revenue AS (
    SELECT
        payment_date,
        ROUND(SUM(amount_inr), 2) AS daily_inr
    FROM payments
    WHERE payment_status = 'Completed'
    GROUP BY payment_date
)
SELECT
    payment_date,
    daily_inr,
    ROUND(
        SUM(daily_inr) OVER (
            ORDER BY payment_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ),
        2
    ) AS running_total_inr
FROM daily_revenue
ORDER BY payment_date
LIMIT ?;

-- @name: optimization_target_query
-- F. Index Optimization Target Query: Monsoon-season payments ordered by date
SELECT
    payment_id,
    reservation_id,
    payment_date,
    amount_inr
FROM payments
WHERE payment_date BETWEEN ? AND ?
ORDER BY payment_date;

-- @name: create_payment_date_index
CREATE INDEX IF NOT EXISTS idx_payments_payment_date
    ON payments (payment_date);
