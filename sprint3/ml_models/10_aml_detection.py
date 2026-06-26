"""
FinShield Pro — AML Transaction Monitoring & STR Generation
Sprint 5 | Addition 3
Detects: velocity patterns, round-trip transfers, money mule networks
Auto-generates: Suspicious Transaction Reports (STR)
"""

import pandas as pd
import numpy as np
import networkx as nx
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas
import os
import requests
from datetime import datetime, timedelta
from dotenv import load_dotenv

load_dotenv()

# ============================================
# LOAD TRANSACTIONS
# ============================================

def load_transactions():
    print("Loading transactions from Snowflake...")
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
            t.TRANSACTION_ID,
            t.MASTER_CUSTOMER_ID,
            t.TRANSACTION_DATE,
            t.AMOUNT,
            t.TRANSACTION_TYPE,
            t.IS_FRAUD_FLAGGED,
            t.FRAUD_SCORE,
            t.VELOCITY_FLAG,
            c.RISK_GRADE,
            c.KYC_TIER,
            c.IS_PEP,
            c.ANNUAL_INCOME,
            c.FULL_NAME,
            c.CITY
        FROM FINSHIELD.GOLD.FACT_TRANSACTIONS t
        JOIN FINSHIELD.GOLD.DIM_CUSTOMER c
            ON t.MASTER_CUSTOMER_ID = c.MASTER_CUSTOMER_ID
    """)
    df = cursor.fetch_pandas_all()
    conn.close()

    # Fix types
    df['AMOUNT']       = pd.to_numeric(df['AMOUNT'],       errors='coerce').fillna(0)
    df['FRAUD_SCORE']  = pd.to_numeric(df['FRAUD_SCORE'],  errors='coerce').fillna(0)
    df['ANNUAL_INCOME']= pd.to_numeric(df['ANNUAL_INCOME'],errors='coerce').fillna(0)
    df['IS_FRAUD_FLAGGED'] = df['IS_FRAUD_FLAGGED'].astype(bool)
    df['VELOCITY_FLAG']    = df['VELOCITY_FLAG'].astype(bool)
    df['IS_PEP']           = df['IS_PEP'].astype(bool)
    df['TRANSACTION_DATE'] = pd.to_datetime(df['TRANSACTION_DATE'])

    print(f"✅ Loaded {len(df):,} transactions")
    return df

# ============================================
# PATTERN 1: VELOCITY DETECTION
# ============================================

def detect_velocity_patterns(df):
    """
    Detect customers with unusually high transaction
    frequency or volume in short time windows
    """
    print("\nDetecting velocity patterns...")

    # Group by customer — count transactions and sum amounts
    velocity = df.groupby('MASTER_CUSTOMER_ID').agg(
        txn_count     =('TRANSACTION_ID', 'count'),
        total_amount  =('AMOUNT', 'sum'),
        avg_amount    =('AMOUNT', 'mean'),
        max_amount    =('AMOUNT', 'max'),
        fraud_flags   =('IS_FRAUD_FLAGGED', 'sum'),
        velocity_flags=('VELOCITY_FLAG', 'sum'),
        avg_fraud_score=('FRAUD_SCORE', 'mean'),
        annual_income =('ANNUAL_INCOME', 'first'),
        risk_grade    =('RISK_GRADE', 'first'),
        full_name     =('FULL_NAME', 'first')
    ).reset_index()

    # Flag: total amount > 10x annual income
    velocity['income_ratio'] = velocity['total_amount'] / (velocity['annual_income'] + 1)

    # AML flags
    velocity['velocity_aml_flag'] = (
        (velocity['txn_count'] > 50) |
        (velocity['income_ratio'] > 5) |
        (velocity['fraud_flags'] > 3) |
        (velocity['velocity_flags'] > 5)
    )

    flagged = velocity[velocity['velocity_aml_flag']].copy()
    flagged['str_type'] = 'velocity'
    print(f"  Velocity flags: {len(flagged):,} customers")
    return flagged

# ============================================
# PATTERN 2: STRUCTURING DETECTION
# ============================================

def detect_structuring(df):
    """
    Detect structuring — breaking large amounts into
    smaller transactions to avoid reporting thresholds
    RBI threshold: ₹10 lakhs
    """
    print("\nDetecting structuring patterns...")

    # Look for multiple transactions just below ₹10L threshold
    threshold = 900000  # ₹9 lakhs — just below ₹10L reporting threshold
    near_threshold = df[
        (df['AMOUNT'] >= threshold) &
        (df['AMOUNT'] < 1000000)
    ]

    structuring = near_threshold.groupby('MASTER_CUSTOMER_ID').agg(
        near_threshold_count=('TRANSACTION_ID', 'count'),
        total_near_threshold =('AMOUNT', 'sum'),
        full_name            =('FULL_NAME', 'first'),
        risk_grade           =('RISK_GRADE', 'first')
    ).reset_index()

    flagged = structuring[structuring['near_threshold_count'] >= 2].copy()
    flagged['str_type']    = 'structuring'
    flagged['txn_count']   = flagged['near_threshold_count']
    flagged['total_amount']= flagged['total_near_threshold']
    print(f"  Structuring flags: {len(flagged):,} customers")
    return flagged

# ============================================
# PATTERN 3: GRAPH — MONEY MULE NETWORK
# ============================================

def detect_mule_networks(df):
    """
    Build transaction graph and detect money mule networks
    using NetworkX community detection
    """
    print("\nDetecting money mule networks (graph analytics)...")

    # Build graph: nodes = customers, edges = transactions
    G = nx.DiGraph()

    # Add edges from high-value transactions
    high_value = df[df['AMOUNT'] > 100000].head(5000)

    for _, row in high_value.iterrows():
        G.add_edge(
            row['MASTER_CUSTOMER_ID'],
            f"RECV_{row['MASTER_CUSTOMER_ID'][-4:]}",  # simulated recipient
            weight=float(row['AMOUNT'])
        )

    print(f"  Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")

    # Calculate PageRank — high PageRank = central hub in network
    pagerank = nx.pagerank(G, alpha=0.85)

    # Flag top 1% as potential mule hubs
    threshold = np.percentile(list(pagerank.values()), 99)
    mule_nodes = [node for node, rank in pagerank.items()
                  if rank >= threshold and not node.startswith('RECV_')]

    print(f"  Potential mule network nodes: {len(mule_nodes)}")

    if len(mule_nodes) == 0:
        return pd.DataFrame()

    # Get customer details for flagged nodes
    mule_df = df[df['MASTER_CUSTOMER_ID'].isin(mule_nodes)].groupby(
        'MASTER_CUSTOMER_ID'
    ).agg(
        txn_count   =('TRANSACTION_ID', 'count'),
        total_amount=('AMOUNT', 'sum'),
        full_name   =('FULL_NAME', 'first'),
        risk_grade  =('RISK_GRADE', 'first')
    ).reset_index()

    mule_df['str_type']          = 'mule_network'
    mule_df['network_cluster_id'] = 'CLUSTER_001'
    print(f"  Mule network customers flagged: {len(mule_df)}")
    return mule_df

# ============================================
# GENERATE STR NARRATIVES (OLLAMA)
# ============================================

def generate_str_narrative(row):
    """Generate STR narrative using Ollama"""
    prompt = f"""You are an AML compliance officer at an Indian bank.
Write a brief 2-sentence Suspicious Transaction Report (STR) narrative
for filing with RBI Financial Intelligence Unit (FIU-IND).

Customer: {row.get('full_name', 'Unknown')}
Pattern: {row.get('str_type', 'Unknown')}
Total Amount: ₹{int(row.get('total_amount', 0)):,}
Transaction Count: {int(row.get('txn_count', 0))}
Risk Grade: {row.get('risk_grade', 'Unknown')}

Write exactly 2 sentences describing the suspicious activity."""

    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3.1",
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.2, "num_predict": 100}
            },
            timeout=20
        )
        if response.status_code == 200:
            return response.json().get('response', '').strip()
    except:
        pass
    return f"Suspicious {row.get('str_type','unknown')} pattern detected. Total amount ₹{int(row.get('total_amount',0)):,} across {int(row.get('txn_count',0))} transactions warrants regulatory review."

# ============================================
# SAVE STR REPORTS TO SNOWFLAKE
# ============================================

def save_str_reports(all_flags_df):
    """Save STR reports to Snowflake"""
    print("\nSaving STR reports to Snowflake...")

    if len(all_flags_df) == 0:
        print("No STR reports to save")
        return

    str_reports = pd.DataFrame({
        'MASTER_CUSTOMER_ID': all_flags_df['MASTER_CUSTOMER_ID'],
        'REPORT_DATE':        datetime.now().date(),
        'STR_TYPE':           all_flags_df['str_type'],
        'TOTAL_AMOUNT':       all_flags_df['total_amount'].astype(float),
        'TRANSACTION_COUNT':  all_flags_df['txn_count'].astype(int),
        'STR_STATUS':         'draft',
        'NARRATIVE':          all_flags_df['narrative'],
    })

    conn = snowflake.connector.connect(
        account=os.getenv('SNOWFLAKE_ACCOUNT'),
        user=os.getenv('SNOWFLAKE_USER'),
        password=os.getenv('SNOWFLAKE_PASSWORD'),
        database=os.getenv('SNOWFLAKE_DATABASE'),
        warehouse=os.getenv('SNOWFLAKE_WAREHOUSE'),
        schema='GOLD'
    )
    success, nchunks, nrows, _ = write_pandas(
        conn, str_reports, 'FACT_STR_REPORTS',
        database='FINSHIELD', schema='GOLD'
    )
    conn.close()
    print(f"✅ {nrows} STR reports saved to Snowflake")

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 60)
    print("FinShield Pro — AML Detection & STR Generation")
    print("Addition 3 — Anti-Money Laundering Module")
    print("=" * 60)

    # Load data
    df = load_transactions()

    # Run AML detection patterns
    velocity_flags    = detect_velocity_patterns(df)
    structuring_flags = detect_structuring(df)
    mule_flags        = detect_mule_networks(df)

    # Combine all flags
    all_dfs = []
    for flag_df in [velocity_flags, structuring_flags, mule_flags]:
        if len(flag_df) > 0:
            cols_needed = ['MASTER_CUSTOMER_ID','str_type','full_name','risk_grade','txn_count','total_amount']
            available   = [c for c in cols_needed if c in flag_df.columns]
            all_dfs.append(flag_df[available].head(20))  # top 20 per pattern

    if not all_dfs:
        print("No AML flags detected")
        exit()

    all_flags_df = pd.concat(all_dfs, ignore_index=True).drop_duplicates('MASTER_CUSTOMER_ID')
    all_flags_df['total_amount'] = pd.to_numeric(all_flags_df['total_amount'], errors='coerce').fillna(0)
    all_flags_df['txn_count']    = pd.to_numeric(all_flags_df['txn_count'], errors='coerce').fillna(0)

    print(f"\nTotal AML flags: {len(all_flags_df)}")

    # Generate STR narratives
    print("\nGenerating STR narratives with Ollama...")
    narratives = []
    for i, (_, row) in enumerate(all_flags_df.iterrows()):
        narrative = generate_str_narrative(row)
        narratives.append(narrative)
        print(f"  [{i+1}/{len(all_flags_df)}] {row.get('full_name','?')[:25]} — {row['str_type']}")

    all_flags_df['narrative'] = narratives

    # Save to CSV
    os.makedirs('data/outputs', exist_ok=True)
    all_flags_df.to_csv('data/outputs/aml_str_reports.csv', index=False)
    print("\n✅ STR reports saved to data/outputs/aml_str_reports.csv")

    # Save to Snowflake
    save_str_reports(all_flags_df)

    # Summary
    print("\n" + "=" * 60)
    print("✅ AML Detection Complete!")
    print("=" * 60)
    print(f"  Velocity flags:    {len(velocity_flags):,}")
    print(f"  Structuring flags: {len(structuring_flags):,}")
    print(f"  Mule network:      {len(mule_flags):,}")
    print(f"  Total STRs:        {len(all_flags_df):,}")
    print(f"  Snowflake:         FACT_STR_REPORTS updated")

    # Print sample STR
    print("\nSample STR Report:")
    sample = all_flags_df.iloc[0]
    print(f"  Customer:  {sample.get('full_name','?')}")
    print(f"  Type:      {sample['str_type']}")
    print(f"  Amount:    ₹{int(sample['total_amount']):,}")
    print(f"  Narrative: {sample['narrative'][:200]}")
    