-- FinShield Pro — Staging: Transactions
-- Cleans and standardises raw transaction data

with source as (
    select * from {{ source('gold', 'FACT_TRANSACTIONS') }}
),

staged as (
    select
        TRANSACTION_ID                              as transaction_id,
        MASTER_CUSTOMER_ID                          as customer_id,
        TRANSACTION_DATE                            as transaction_date,
        date(TRANSACTION_DATE)                      as transaction_date_day,
        AMOUNT                                      as amount,
        TRANSACTION_TYPE                            as transaction_type,
        CHANNEL                                     as channel,
        MERCHANT_CATEGORY                           as merchant_category,
        CITY                                        as city,
        IS_FRAUD_FLAGGED                            as is_fraud_flagged,
        IS_AML_FLAGGED                              as is_aml_flagged,
        FRAUD_SCORE                                 as fraud_score,
        VELOCITY_FLAG                               as velocity_flag,

        -- Derived fields
        case
            when AMOUNT < 1000    then 'Micro'
            when AMOUNT < 10000   then 'Small'
            when AMOUNT < 100000  then 'Medium'
            when AMOUNT < 500000  then 'Large'
            else 'Very Large'
        end                                         as amount_band,

        case
            when FRAUD_SCORE >= 0.7 then 'High'
            when FRAUD_SCORE >= 0.4 then 'Medium'
            else 'Low'
        end                                         as fraud_risk_band,

        hour(TRANSACTION_DATE)                      as transaction_hour,
        dayofweek(TRANSACTION_DATE)                 as day_of_week

    from source
)

select * from staged
