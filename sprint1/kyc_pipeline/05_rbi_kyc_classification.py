"""
FinShield Pro — RBI Three-Tier KYC Classification
Sprint 1 | Step 7 | Addition 2
Classifies every customer into SDD / BasicKYC / EDD
based on RBI Master Directions on KYC 2016 (updated 2023)
"""

import pandas as pd
import numpy as np
import pymssql
from datetime import datetime, date, timedelta
import os
import random

random.seed(42)

# ============================================
# RBI KYC RULES ENGINE
# ============================================

def classify_kyc_tier(row):
    """
    RBI Master Directions — KYC three-tier classification
    
    SDD  — Simplified Due Diligence
           Low risk, small accounts, govt beneficiaries
           
    BasicKYC — Standard verification
               Most retail customers
               
    EDD  — Enhanced Due Diligence
           High risk: PEP, high income, foreign nationals,
           sanctioned, adverse media, high-value transactions
    """

    # --- EDD triggers (any one = EDD) ---
    if row.get('is_pep', 0) == 1:
        return 'EDD', 'PEP detected'

    if row.get('is_sanctioned', 0) == 1:
        return 'EDD', 'Sanctioned entity'

    if row.get('pep_status', 'clean') in ['pep_detected', 'sanctioned']:
        return 'EDD', f"Watchlist match: {row.get('pep_status')}"

    if row.get('is_foreign', 0) == 1:
        return 'EDD', 'Foreign national'

    if float(row.get('annual_income', 0)) > 1000000:
        return 'EDD', 'High income (>10L)'

    if row.get('kyc_validation_status', 'verified') in ['expired', 'name_mismatch']:
        return 'EDD', f"Document issue: {row.get('kyc_validation_status')}"

    if row.get('adverse_media', '') == 'adverse':
        return 'EDD', 'Adverse media detected'

    # --- SDD triggers ---
    if float(row.get('annual_income', 0)) < 100000:
        return 'SDD', 'Low income (<1L) - simplified KYC'

    if row.get('employment_type', '') == 'Student':
        return 'SDD', 'Student account - simplified KYC'

    if row.get('employment_type', '') == 'Government Employee':
        if float(row.get('annual_income', 0)) < 500000:
            return 'SDD', 'Govt employee - low risk'

    # --- BasicKYC (default) ---
    return 'BasicKYC', 'Standard retail customer'


def calculate_kyc_expiry(tier, base_date=None):
    """
    RBI mandated KYC renewal periods:
    SDD      — 5 years
    BasicKYC — 2 years  
    EDD      — 1 year
    """
    if base_date is None:
        base_date = date.today()

    expiry_days = {
        'SDD':      365 * 5,
        'BasicKYC': 365 * 2,
        'EDD':      365 * 1
    }
    days = expiry_days.get(tier, 365 * 2)
    return base_date + timedelta(days=days)


def calculate_risk_score(row, tier):
    """
    Composite risk score 0-100
    Higher = riskier
    """
    score = 0

    # Base score from tier
    tier_scores = {'SDD': 10, 'BasicKYC': 30, 'EDD': 70}
    score += tier_scores.get(tier, 30)

    # Income factor
    income = float(row.get('annual_income', 0))
    if income > 5000000:
        score += 20
    elif income > 1000000:
        score += 10

    # PEP/sanctions
    if row.get('is_pep', 0) == 1:
        score += 25
    if row.get('is_sanctioned', 0) == 1:
        score += 30

    # Document issues
    if row.get('kyc_validation_status', 'verified') != 'verified':
        score += 15

    # Adverse media
    if row.get('pep_status', 'clean') == 'adverse_media':
        score += 10

    return min(score, 100)


# ============================================
# MERGE ALL KYC DATA
# ============================================

def load_and_merge_data():
    """Load and merge customers + validation + screening results"""
    print("Loading data...")

    customers_df   = pd.read_csv('data/raw/customers.csv')
    validation_df  = pd.read_csv('data/processed/kyc_validation_results.csv')
    screening_df   = pd.read_csv('data/processed/pep_screening_results.csv')

    # Rename validation status column
    validation_df  = validation_df.rename(columns={
        'validation_status': 'kyc_validation_status'
    })
    screening_df   = screening_df.rename(columns={
        'kyc_tier': 'screening_kyc_tier'
    })

    # Merge all three
    merged = customers_df.merge(
        validation_df[['master_customer_id', 'kyc_validation_status', 'confidence_score']],
        on='master_customer_id', how='left'
    ).merge(
        screening_df[['master_customer_id', 'pep_status', 'match_score', 'auto_edd_triggered']],
        on='master_customer_id', how='left'
    )

    print(f"✅ Merged dataset: {len(merged):,} customers")
    return merged


# ============================================
# RUN CLASSIFICATION
# ============================================

def run_classification(merged_df):
    """Apply RBI classification rules to all customers"""
    print("\nApplying RBI KYC classification rules...")

    final_tiers    = []
    tier_reasons   = []
    risk_scores    = []
    expiry_dates   = []

    for _, row in merged_df.iterrows():
        tier, reason = classify_kyc_tier(row)
        risk_score   = calculate_risk_score(row, tier)
        expiry_date  = calculate_kyc_expiry(tier)

        final_tiers.append(tier)
        tier_reasons.append(reason)
        risk_scores.append(risk_score)
        expiry_dates.append(expiry_date)

    merged_df['final_kyc_tier']  = final_tiers
    merged_df['tier_reason']     = tier_reasons
    merged_df['risk_score_100']  = risk_scores
    merged_df['kyc_expiry_date'] = expiry_dates

    return merged_df


# ============================================
# UPDATE SQL SERVER
# ============================================

def update_sql_server(classified_df):
    """Update dim_customer with final KYC tier and log events"""
    print("\nUpdating SQL Server with final KYC classifications...")
    try:
        conn = pymssql.connect(
            server='localhost', port=1433,
            user='sa', password='FinShield@2024',
            database='FinShieldDB'
        )
        cursor = conn.cursor()
        updated = 0

        for _, row in classified_df.iterrows():
            # Update customer record
            cursor.execute("""
                UPDATE dim_customer
                SET kyc_tier   = %s,
                    updated_at = GETDATE()
                WHERE master_customer_id = %s
            """, (row['final_kyc_tier'], row['master_customer_id']))

            # Log classification event to KYC vault
            cursor.execute("""
                INSERT INTO fact_kyc_events (
                    master_customer_id, event_type, document_type,
                    kyc_tier, aadhaar_pan_match, pep_status,
                    rejection_reason, verified_by,
                    event_timestamp, expiry_date
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                row['master_customer_id'],
                'classified',
                'RBI_KYC_Tier',
                row['final_kyc_tier'],
                row.get('kyc_validation_status', 'verified'),
                row.get('pep_status', 'clean'),
                row['tier_reason'],
                'FinShield-RBI-Engine-v1',
                datetime.now(),
                str(row['kyc_expiry_date'])
            ))

            updated += 1
            if updated % 2000 == 0:
                conn.commit()
                print(f"  {updated:,} customers classified...")

        conn.commit()
        conn.close()
        print(f"✅ {updated:,} customers classified and logged")

    except Exception as e:
        print(f"❌ SQL Server error: {e}")


# ============================================
# GENERATE COMPLIANCE REPORT
# ============================================

def generate_compliance_report(classified_df):
    """Generate KYC compliance summary report"""

    report = classified_df.groupby('final_kyc_tier').agg(
        customer_count    =('master_customer_id', 'count'),
        avg_income        =('annual_income', 'mean'),
        avg_risk_score    =('risk_score_100', 'mean'),
        pep_count         =('is_pep', 'sum'),
        avg_confidence    =('confidence_score', 'mean')
    ).round(2)

    report.to_csv('data/processed/kyc_compliance_report.csv')
    print("\n✅ Compliance report saved to data/processed/kyc_compliance_report.csv")
    return report


# ============================================
# PRINT SUMMARY
# ============================================

def print_summary(classified_df):
    print("\n" + "=" * 55)
    print("RBI KYC Classification Summary")
    print("=" * 55)

    tier_counts = classified_df['final_kyc_tier'].value_counts()
    total = len(classified_df)

    for tier, count in tier_counts.items():
        pct = round(count / total * 100, 1)
        print(f"  {tier:<12} {count:>6,}  ({pct}%)")

    print(f"\n  Total classified:     {total:,}")
    print(f"  Avg risk score:       {classified_df['risk_score_100'].mean():.1f}/100")

    print("\nTop tier reasons:")
    reason_counts = classified_df['tier_reason'].value_counts().head(8)
    for reason, count in reason_counts.items():
        print(f"  {reason:<40} {count:>5,}")

    print("\nKYC Expiry Summary:")
    classified_df['kyc_expiry_date'] = pd.to_datetime(classified_df['kyc_expiry_date'])
    expiry_2025 = (classified_df['kyc_expiry_date'].dt.year <= 2025).sum()
    expiry_2026 = (classified_df['kyc_expiry_date'].dt.year == 2026).sum()
    expiry_2027 = (classified_df['kyc_expiry_date'].dt.year >= 2027).sum()
    print(f"  Expiring ≤2025:  {expiry_2025:,}")
    print(f"  Expiring 2026:   {expiry_2026:,}")
    print(f"  Expiring ≥2027:  {expiry_2027:,}")


# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 55)
    print("FinShield Pro — RBI Three-Tier KYC Classification")
    print("Addition 2 — RBI Master Directions Compliance")
    print("=" * 55)

    # Load and merge all data
    merged_df = load_and_merge_data()

    # Run RBI classification
    classified_df = run_classification(merged_df)

    # Save results
    os.makedirs('data/processed', exist_ok=True)
    classified_df.to_csv('data/processed/kyc_classified.csv', index=False)
    print("✅ Classified data saved to data/processed/kyc_classified.csv")

    # Update SQL Server
    update_sql_server(classified_df)

    # Generate compliance report
    report = generate_compliance_report(classified_df)
    print("\nCompliance Report by Tier:")
    print(report)

    # Print summary
    print_summary(classified_df)

    print("\n✅ RBI KYC Classification Complete!")
    print("\nSprint 1 — KYC Pipeline Done:")
    print("  ✅ Aadhaar-PAN Validation")
    print("  ✅ PEP & Sanctions Screening")
    print("  ✅ RBI Three-Tier Classification")
    print("  ✅ KYC Vault with full audit trail")
    