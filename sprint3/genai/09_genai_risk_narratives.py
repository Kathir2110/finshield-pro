"""
FinShield Pro — GenAI Risk Narrative Generator
Sprint 3 | Step 3
Uses Ollama Llama 3.1 to generate plain-English risk summaries
per customer — stored in Snowflake FACT_RISK_SCORES
"""

import pandas as pd
import numpy as np
import requests
import json
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas
import os
import time
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL   = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.1"

# ============================================
# OLLAMA NARRATIVE GENERATOR
# ============================================

def generate_narrative(customer_data):
    """
    Generate plain-English risk narrative for one customer
    using Ollama Llama 3.1 locally
    """
    prompt = f"""You are a senior risk analyst at an Indian fintech company.
Write a 2-sentence risk assessment for this customer for a compliance officer.
Be concise and professional. Mention the key risk factors.

Customer Profile:
- Name: {customer_data.get('FULL_NAME', 'Unknown')}
- KYC Tier: {customer_data.get('KYC_TIER', 'Unknown')}
- Risk Grade: {customer_data.get('RISK_GRADE', 'Unknown')}
- Risk Score: {customer_data.get('RISK_SCORE_100', 0)}/100
- Credit Score: {customer_data.get('CREDIT_SCORE', 0)}
- Annual Income: ₹{int(customer_data.get('ANNUAL_INCOME', 0)):,}
- PEP Status: {customer_data.get('PEP_STATUS', 'clean')}
- KYC Validation: {customer_data.get('KYC_VALIDATION_STATUS', 'verified')}
- Fraud Flags: {int(customer_data.get('FRAUD_FLAG_COUNT', 0))}
- AML Flags: {int(customer_data.get('AML_FLAG_COUNT', 0))}
- Total Transactions: {int(customer_data.get('TXN_COUNT', 0))}
- Total Amount: ₹{int(customer_data.get('TOTAL_AMOUNT', 0)):,}
- Credit Decision: {customer_data.get('CREDIT_DECISION', 'Review')}

Write exactly 2 sentences. Start with the risk level assessment, then explain the key factors."""

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model":  OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "num_predict": 150
                }
            },
            timeout=30
        )
        if response.status_code == 200:
            return response.json().get('response', '').strip()
        else:
            return f"Risk assessment unavailable. Score: {customer_data.get('RISK_SCORE_100', 0)}/100"
    except Exception as e:
        return f"Risk assessment: Score {customer_data.get('RISK_SCORE_100', 0)}/100, Grade {customer_data.get('RISK_GRADE', 'N/A')}"

# ============================================
# LOAD HIGH RISK CUSTOMERS
# ============================================

def load_high_risk_customers():
    """Load top 50 high-risk customers for narrative generation"""
    print("Loading high-risk customers from Snowflake...")
    conn = snowflake.connector.connect(
        account=os.getenv('SNOWFLAKE_ACCOUNT'),
        user=os.getenv('SNOWFLAKE_USER'),
        password=os.getenv('SNOWFLAKE_PASSWORD'),
        database=os.getenv('SNOWFLAKE_DATABASE'),
        warehouse=os.getenv('SNOWFLAKE_WAREHOUSE'),
        schema='GOLD'
    )
    cursor = conn.cursor()
    cursor.execute("""
        SELECT
            c.MASTER_CUSTOMER_ID,
            c.FULL_NAME,
            c.KYC_TIER,
            c.RISK_GRADE,
            c.RISK_SCORE_100,
            c.CREDIT_SCORE,
            c.ANNUAL_INCOME,
            c.PEP_STATUS,
            c.KYC_VALIDATION_STATUS,
            c.IS_PEP,
            r.CREDIT_DECISION,
            COUNT(t.TRANSACTION_ID)                                          as TXN_COUNT,
            COALESCE(SUM(t.AMOUNT), 0)                                       as TOTAL_AMOUNT,
            COALESCE(SUM(CASE WHEN t.IS_FRAUD_FLAGGED THEN 1 ELSE 0 END), 0) as FRAUD_FLAG_COUNT,
            COALESCE(SUM(CASE WHEN t.IS_AML_FLAGGED   THEN 1 ELSE 0 END), 0) as AML_FLAG_COUNT
        FROM FINSHIELD.GOLD.DIM_CUSTOMER c
        LEFT JOIN FINSHIELD.GOLD.FACT_TRANSACTIONS t
            ON c.MASTER_CUSTOMER_ID = t.MASTER_CUSTOMER_ID
        LEFT JOIN FINSHIELD.GOLD.FACT_RISK_SCORES r
            ON c.MASTER_CUSTOMER_ID = r.MASTER_CUSTOMER_ID
        WHERE c.RISK_SCORE_100 >= 60
           OR c.IS_PEP = TRUE
           OR c.KYC_TIER = 'EDD'
        GROUP BY
            c.MASTER_CUSTOMER_ID, c.FULL_NAME, c.KYC_TIER, c.RISK_GRADE,
            c.RISK_SCORE_100, c.CREDIT_SCORE, c.ANNUAL_INCOME, c.PEP_STATUS,
            c.KYC_VALIDATION_STATUS, c.IS_PEP, r.CREDIT_DECISION
        ORDER BY c.RISK_SCORE_100 DESC
        LIMIT 50
    """)
    df = pd.DataFrame(cursor.fetchall(), columns=[desc[0] for desc in cursor.description])
    conn.close()

    # Fix numeric types
    for col in ['RISK_SCORE_100','CREDIT_SCORE','ANNUAL_INCOME','TXN_COUNT',
                'TOTAL_AMOUNT','FRAUD_FLAG_COUNT','AML_FLAG_COUNT']:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

    print(f"✅ Loaded {len(df):,} high-risk customers")
    return df

# ============================================
# GENERATE NARRATIVES IN BATCH
# ============================================

def generate_batch_narratives(customers_df):
    """Generate narratives for all customers"""
    print(f"\nGenerating narratives for {len(customers_df)} customers...")
    print("This takes ~30 seconds per customer. Please wait...\n")

    narratives = []
    for i, (_, customer) in enumerate(customers_df.iterrows()):
        narrative = generate_narrative(customer.to_dict())
        narratives.append({
            'MASTER_CUSTOMER_ID': customer['MASTER_CUSTOMER_ID'],
            'FULL_NAME':          customer['FULL_NAME'],
            'RISK_SCORE_100':     customer['RISK_SCORE_100'],
            'RISK_GRADE':         customer['RISK_GRADE'],
            'KYC_TIER':           customer['KYC_TIER'],
            'AI_NARRATIVE':       narrative
        })

        print(f"  [{i+1}/{len(customers_df)}] {customer['FULL_NAME'][:30]:<30} "
              f"Score:{int(customer['RISK_SCORE_100']):<5} "
              f"Grade:{customer['RISK_GRADE']}")
        print(f"  → {narrative[:120]}...")
        print()

        # Small delay to avoid overwhelming Ollama
        time.sleep(0.5)

    return pd.DataFrame(narratives)

# ============================================
# SAVE NARRATIVES TO SNOWFLAKE
# ============================================

def save_narratives_to_snowflake(narratives_df):
    """Update FACT_RISK_SCORES with AI narratives"""
    print("\nSaving narratives to Snowflake...")
    conn = snowflake.connector.connect(
        account=os.getenv('SNOWFLAKE_ACCOUNT'),
        user=os.getenv('SNOWFLAKE_USER'),
        password=os.getenv('SNOWFLAKE_PASSWORD'),
        database=os.getenv('SNOWFLAKE_DATABASE'),
        warehouse=os.getenv('SNOWFLAKE_WAREHOUSE'),
        schema='GOLD'
    )
    cursor = conn.cursor()

    updated = 0
    for _, row in narratives_df.iterrows():
        try:
            cursor.execute("""
                UPDATE FINSHIELD.GOLD.FACT_RISK_SCORES
                SET AI_NARRATIVE = %s
                WHERE MASTER_CUSTOMER_ID = %s
            """, (row['AI_NARRATIVE'], row['MASTER_CUSTOMER_ID']))
            updated += 1
        except Exception as e:
            pass

    conn.commit()
    conn.close()
    print(f"✅ {updated} narratives saved to Snowflake")

# ============================================
# SAVE TO CSV
# ============================================

def save_to_csv(narratives_df):
    os.makedirs('data/outputs', exist_ok=True)
    narratives_df.to_csv('data/outputs/ai_risk_narratives.csv', index=False)
    print("✅ Narratives saved to data/outputs/ai_risk_narratives.csv")

# ============================================
# PRINT SAMPLE NARRATIVES
# ============================================

def print_sample_narratives(narratives_df):
    print("\n" + "=" * 60)
    print("SAMPLE AI-GENERATED RISK NARRATIVES")
    print("=" * 60)

    # Show top 3 highest risk
    top3 = narratives_df.nlargest(3, 'RISK_SCORE_100')
    for _, row in top3.iterrows():
        print(f"\n👤 {row['FULL_NAME']}")
        print(f"   Score: {int(row['RISK_SCORE_100'])}/100 | "
              f"Grade: {row['RISK_GRADE']} | "
              f"Tier: {row['KYC_TIER']}")
        print(f"   📝 {row['AI_NARRATIVE']}")
        print("-" * 60)

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 60)
    print("FinShield Pro — GenAI Risk Narrative Generator")
    print("Powered by Ollama Llama 3.1 (local, free)")
    print("=" * 60)

    # Test Ollama connection first
    print("\nTesting Ollama connection...")
    try:
        test = requests.get("http://localhost:11434/api/tags", timeout=5)
        if test.status_code == 200:
            print("✅ Ollama is running")
        else:
            print("❌ Ollama not responding — run: ollama serve")
            exit(1)
    except:
        print("❌ Ollama not running — start with: ollama serve")
        print("   Then run this script again")
        exit(1)

    # Load high-risk customers
    customers_df = load_high_risk_customers()

    # Generate narratives
    narratives_df = generate_batch_narratives(customers_df)

    # Save results
    save_to_csv(narratives_df)
    save_narratives_to_snowflake(narratives_df)

    # Print samples
    print_sample_narratives(narratives_df)

    print("\n" + "=" * 60)
    print("✅ GenAI Narrative Generation Complete!")
    print("=" * 60)
    print(f"  Narratives generated: {len(narratives_df)}")
    print(f"  Model used:           Ollama Llama 3.1 (local)")
    print(f"  Output:               data/outputs/ai_risk_narratives.csv")
    print(f"  Snowflake:            FACT_RISK_SCORES.AI_NARRATIVE updated")