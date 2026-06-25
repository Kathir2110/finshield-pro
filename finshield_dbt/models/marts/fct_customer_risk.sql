-- FinShield Pro — Mart: Customer Risk
-- Final business-ready table for Power BI, Tableau, Looker

with kyc_summary as (
    select * from {{ ref('int_kyc_summary') }}
),

final as (
    select
        -- Identity
        customer_id,
        full_name,
        city,
        state,
        age,
        income_band,
        annual_income,

        -- KYC status
        kyc_tier,
        kyc_validation_status,
        kyc_expiry_status,
        pep_status,
        is_pep,
        is_sanctioned,

        -- Risk metrics
        risk_grade,
        risk_score_100,
        credit_score,
        avg_fraud_score,
        max_fraud_score,

        -- Transaction behaviour
        total_transactions,
        total_amount,
        avg_transaction_amount,
        max_transaction_amount,
        fraud_flag_count,
        aml_flag_count,
        velocity_flag_count,
        unique_txn_types,
        unique_merchants,
        first_transaction_date,
        last_transaction_date,

        -- Rankings (Advanced SQL window functions)
        risk_rank_in_tier,
        overall_risk_rank,
        risk_quartile,
        avg_risk_score_in_tier,
        avg_risk_score_in_city,

        -- Derived business flags
        case
            when is_pep or is_sanctioned        then 'Critical'
            when risk_score_100 >= 70           then 'High'
            when risk_score_100 >= 40           then 'Medium'
            else                                     'Low'
        end                                     as alert_level,

        case
            when fraud_flag_count > 0
              or aml_flag_count   > 0           then true
            else                                     false
        end                                     as has_active_flags,

        case
            when kyc_expiry_status = 'Expired'  then true
            else                                     false
        end                                     as kyc_expired,

        -- Customer 360 composite risk score
        round(
            (risk_score_100 * 0.4) +
            (coalesce(avg_fraud_score, 0) * 100 * 0.3) +
            (case when is_pep          then 20 else 0 end) +
            (case when aml_flag_count > 0 then 10 else 0 end)
        , 2)                                    as customer_360_risk_score,

        current_timestamp()                     as model_run_at

    from kyc_summary
)

select * from final
