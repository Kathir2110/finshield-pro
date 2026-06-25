-- FinShield Pro — Intermediate: KYC Summary
-- Aggregates KYC and transaction data per customer

with customers as (
    select * from {{ ref('stg_customers') }}
),

transactions as (
    select * from {{ ref('stg_transactions') }}
),

txn_summary as (
    select
        customer_id,
        count(*)                                    as total_transactions,
        sum(amount)                                 as total_amount,
        avg(amount)                                 as avg_transaction_amount,
        max(amount)                                 as max_transaction_amount,
        sum(case when is_fraud_flagged then 1 else 0 end) as fraud_flag_count,
        sum(case when is_aml_flagged   then 1 else 0 end) as aml_flag_count,
        sum(case when velocity_flag    then 1 else 0 end) as velocity_flag_count,
        avg(fraud_score)                            as avg_fraud_score,
        max(fraud_score)                            as max_fraud_score,
        count(distinct transaction_type)            as unique_txn_types,
        count(distinct merchant_category)           as unique_merchants,
        min(transaction_date)                       as first_transaction_date,
        max(transaction_date)                       as last_transaction_date
    from transactions
    group by customer_id
),

-- Advanced SQL: Window functions for risk ranking
ranked as (
    select
        c.customer_id,
        c.full_name,
        c.kyc_tier,
        c.risk_grade,
        c.risk_score_100,
        c.pep_status,
        c.kyc_validation_status,
        c.kyc_expiry_status,
        c.income_band,
        c.annual_income,
        c.city,
        c.state,
        c.is_pep,
        c.is_sanctioned,
        c.credit_score,
        c.age,
        t.total_transactions,
        t.total_amount,
        t.avg_transaction_amount,
        t.max_transaction_amount,
        t.fraud_flag_count,
        t.aml_flag_count,
        t.velocity_flag_count,
        t.avg_fraud_score,
        t.max_fraud_score,
        t.unique_txn_types,
        t.unique_merchants,
        t.first_transaction_date,
        t.last_transaction_date,

        -- Window functions (Advanced SQL)
        row_number() over (
            partition by c.kyc_tier
            order by c.risk_score_100 desc
        )                                           as risk_rank_in_tier,

        rank() over (
            order by c.risk_score_100 desc
        )                                           as overall_risk_rank,

        ntile(4) over (
            order by c.risk_score_100
        )                                           as risk_quartile,

        round(
            100.0 * c.annual_income /
            sum(c.annual_income) over ()
        , 4)                                        as income_pct_of_total,

        avg(c.risk_score_100) over (
            partition by c.kyc_tier
        )                                           as avg_risk_score_in_tier,

        avg(c.risk_score_100) over (
            partition by c.city
        )                                           as avg_risk_score_in_city

    from customers c
    left join txn_summary t
        on c.customer_id = t.customer_id
)

select * from ranked
