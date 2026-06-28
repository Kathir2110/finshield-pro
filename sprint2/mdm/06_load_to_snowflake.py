"""
FinShield Pro — Snowflake Gold Layer Loader
Sprint 2 | Step 2 — Fixed version
"""

import pandas as pd
import numpy as np
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas
import os
from dotenv import load_dotenv

load_dotenv()

def get_snowflake_conn():
    return snowflake.connector.connect(
        account=os.getenv('SNOWFLAKE_ACCOUNT'),
        user=os.getenv('SNOWFLAKE_USER'),
        password=os.getenv('SNOWFLAKE_PASSWORD'),
        database=os.getenv('SNOWFLAKE_DATABASE'),
        warehouse=os.getenv('SNOWFLAKE_WAREHOUSE'),
        schema='GOLD'
    )

def load_customers():
    print("Loading customers to Snowflake Gold...")

    df     = pd.read_csv('data/processed/kyc_classified.csv')
    pep_df = pd.read_csv('data/processed/pep_screening_results.csv')
    pep_df = pep_df[['master_customer_id', 'match_score']]
    val_df = pd.read_csv('data/processed/kyc_validation_results.csv')
    val_df = val_df[['master_customer_id', 'validation_status', 'confidence_score']]
    val_df = val_df.rename(columns={'validation_status': 'kyc_validation_status'})

    merged = df.merge(pep_df,  on='master_customer_id', how='left')
    merged = merged.merge(val_df, on='master_customer_id', how='left')

    gold_customers = pd.DataFrame({
        'MASTER_CUSTOMER_ID':    merged['master_customer_id'],
        'FULL_NAME':             merged['full_name'],
        'PAN_NUMBER':            merged['pan_number'],
        'AADHAAR_LAST4':         merged['aadhaar_last4'].astype(str),
        'DATE_OF_BIRTH':         pd.to_datetime(merged['date_of_birth']).dt.date,
        'GENDER':                merged['gender'],
        'MOBILE_MASKED':         merged['mobile_masked'],
        'EMAIL':                 merged['email'],
        'CITY':                  merged['city'],
        'STATE':                 merged['state'],
        'ANNUAL_INCOME':         merged['annual_income'].astype(float),
        'EMPLOYMENT_TYPE':       merged['employment_type'],
        'IS_PEP':                merged['is_pep'].astype(bool),
        'IS_SANCTIONED':         merged['is_sanctioned'].astype(bool),
        'KYC_TIER':              merged['final_kyc_tier'],
        'RISK_GRADE':            merged['risk_grade'],
        'CREDIT_SCORE':          merged['credit_score'].astype(int),
        'PEP_STATUS':            merged['pep_status'].fillna('clean'),
        'KYC_VALIDATION_STATUS': merged['kyc_validation_status'].fillna('verified'),
        'CONFIDENCE_SCORE':      merged['confidence_score'].fillna(0.9).astype(float),
        'RISK_SCORE_100':        merged['risk_score_100'].astype(float),
        'KYC_EXPIRY_DATE':       pd.to_datetime(merged['kyc_expiry_date']).dt.date,
        'TIER_REASON':           merged['tier_reason'],
    })

    conn = get_snowflake_conn()
    success, nchunks, nrows, _ = write_pandas(
        conn, gold_customers, 'DIM_CUSTOMER',
        database='FINSHIELD', schema='GOLD'
    )
    conn.close()
    print(f"✅ {nrows:,} customers loaded to Snowflake Gold")
    return nrows

def load_transactions():
    print("\nLoading transactions to Snowflake Gold...")
    df = pd.read_csv('data/raw/transactions.csv')

    gold_txns = pd.DataFrame({
        'TRANSACTION_ID':     df['transaction_id'],
        'MASTER_CUSTOMER_ID': df['master_customer_id'],
        'TRANSACTION_DATE':   pd.to_datetime(df['transaction_date']),
        'AMOUNT':             df['amount'].astype(float),
        'TRANSACTION_TYPE':   df['transaction_type'],
        'CHANNEL':            df['channel'],
        'MERCHANT_CATEGORY':  df['merchant_category'],
        'CITY':               df['city'],
        'IS_FRAUD_FLAGGED':   df['is_fraud_flagged'].astype(bool),
        'IS_AML_FLAGGED':     df['is_aml_flagged'].astype(bool),
        'FRAUD_SCORE':        df['fraud_score'].astype(float),
        'VELOCITY_FLAG':      df['velocity_flag'].astype(bool),
    })

    conn = get_snowflake_conn()
    chunk_size   = 10000
    total_loaded = 0
    for i in range(0, len(gold_txns), chunk_size):
        chunk = gold_txns.iloc[i:i+chunk_size]
        success, nchunks, nrows, _ = write_pandas(
            conn, chunk, 'FACT_TRANSACTIONS',
            database='FINSHIELD', schema='GOLD'
        )
        total_loaded += nrows
        print(f"  {total_loaded:,} transactions loaded...")

    conn.close()
    print(f"✅ {total_loaded:,} transactions loaded to Snowflake Gold")
    return total_loaded

def verify_load():
    print("\nVerifying Snowflake Gold layer...")
    conn   = get_snowflake_conn()
    cursor = conn.cursor()
    for table in ['DIM_CUSTOMER', 'FACT_TRANSACTIONS']:
        cursor.execute(f"SELECT COUNT(*) FROM FINSHIELD.GOLD.{table}")
        count = cursor.fetchone()[0]
        print(f"  {table:<25} {count:>8,} rows")
    cursor.execute("""
        SELECT MASTER_CUSTOMER_ID, FULL_NAME, KYC_TIER,
               RISK_GRADE, PEP_STATUS, RISK_SCORE_100
        FROM FINSHIELD.GOLD.DIM_CUSTOMER LIMIT 5
    """)
    print("\nSample customers:")
    for row in cursor.fetchall():
        print(f"  {row[0]} | {row[1]:<25} | {row[2]:<10} | {row[3]} | {row[4]:<15} | {row[5]}")
    conn.close()

if __name__ == "__main__":
    print("=" * 55)
    print("FinShield Pro — Snowflake Gold Layer Loader")
    print("=" * 55)
    c = load_customers()
    t = load_transactions()
    verify_load()
    print(f"\n✅ Done! Customers: {c:,} | Transactions: {t:,}")