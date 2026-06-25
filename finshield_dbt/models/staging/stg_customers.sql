-- FinShield Pro — Staging: Customers
-- Cleans and standardises raw customer data from Snowflake Gold

with source as (
    select * from {{ source('gold', 'DIM_CUSTOMER') }}
),

staged as (
    select
        MASTER_CUSTOMER_ID                          as customer_id,
        upper(trim(FULL_NAME))                      as full_name,
        upper(trim(PAN_NUMBER))                     as pan_number,
        AADHAAR_LAST4                               as aadhaar_last4,
        DATE_OF_BIRTH                               as date_of_birth,
        GENDER                                      as gender,
        CITY                                        as city,
        STATE                                       as state,
        ANNUAL_INCOME                               as annual_income,
        EMPLOYMENT_TYPE                             as employment_type,
        IS_PEP                                      as is_pep,
        IS_SANCTIONED                               as is_sanctioned,
        KYC_TIER                                    as kyc_tier,
        RISK_GRADE                                  as risk_grade,
        CREDIT_SCORE                                as credit_score,
        PEP_STATUS                                  as pep_status,
        KYC_VALIDATION_STATUS                       as kyc_validation_status,
        CONFIDENCE_SCORE                            as confidence_score,
        RISK_SCORE_100                              as risk_score_100,
        KYC_EXPIRY_DATE                             as kyc_expiry_date,
        TIER_REASON                                 as tier_reason,
        CREATED_AT                                  as created_at,

        -- Derived fields
        case
            when ANNUAL_INCOME < 100000  then 'Low'
            when ANNUAL_INCOME < 500000  then 'Medium'
            when ANNUAL_INCOME < 1000000 then 'High'
            else 'Very High'
        end                                         as income_band,

        case
            when KYC_EXPIRY_DATE < current_date()  then 'Expired'
            when KYC_EXPIRY_DATE < dateadd(day, 30, current_date()) then 'Expiring Soon'
            else 'Valid'
        end                                         as kyc_expiry_status,

        datediff(year, DATE_OF_BIRTH, current_date()) as age

    from source
)

select * from staged
