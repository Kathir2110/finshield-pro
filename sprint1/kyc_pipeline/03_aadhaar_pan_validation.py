"""
FinShield Pro — Aadhaar-PAN Validation Module
Sprint 1 | Step 5 | Addition 1
Cross-validates Aadhaar and PAN document fields
Flags: verified / name_mismatch / dob_mismatch / expired / format_invalid
"""

import pandas as pd
import numpy as np
from fuzzywuzzy import fuzz
import random
import string
import hashlib
import pymssql
from datetime import datetime, date
import re
import os

random.seed(42)

# ============================================
# PAN FORMAT VALIDATOR
# ============================================

def validate_pan_format(pan):
    """
    PAN format: ABCDE1234F
    5 letters + 4 digits + 1 letter
    """
    if not pan:
        return False
    pattern = r'^[A-Z]{5}[0-9]{4}[A-Z]{1}$'
    return bool(re.match(pattern, str(pan).upper().strip()))

# ============================================
# AADHAAR FORMAT VALIDATOR
# ============================================

def validate_aadhaar_format(aadhaar_last4):
    """Validate last 4 digits of Aadhaar"""
    if not aadhaar_last4:
        return False
    return bool(re.match(r'^\d{4}$', str(aadhaar_last4).strip()))

# ============================================
# NAME FUZZY MATCH
# ============================================

def match_names(name_pan, name_aadhaar, threshold=80):
    """
    Fuzzy match names from PAN vs Aadhaar
    Returns: (match_score, is_match)
    """
    if not name_pan or not name_aadhaar:
        return 0, False

    name_pan     = str(name_pan).upper().strip()
    name_aadhaar = str(name_aadhaar).upper().strip()

    # Token sort ratio handles name order differences
    # e.g. "KUMAR RAHUL" vs "RAHUL KUMAR"
    score = fuzz.token_sort_ratio(name_pan, name_aadhaar)
    return score, score >= threshold

# ============================================
# SIMULATE DOCUMENT DATA
# (In production this comes from Textract OCR)
# ============================================

def simulate_document_data(customer_row):
    """
    Simulates what AWS Textract would extract from
    PAN card and Aadhaar card documents.
    Introduces realistic mismatch scenarios.
    """
    name    = customer_row['full_name']
    pan     = customer_row['pan_number']
    dob     = customer_row['date_of_birth']
    aadhaar = customer_row['aadhaar_last4']

    # Simulate document expiry (5% expired docs)
    is_expired = random.random() < 0.05

    # Simulate name mismatch scenarios (8% of records)
    mismatch_type = random.random()
    if mismatch_type < 0.04:
        # Slight name variation (typo or spelling difference)
        name_on_aadhaar = name[:-1] + random.choice(string.ascii_uppercase)
    elif mismatch_type < 0.08:
        # Different name order
        parts = name.split()
        if len(parts) > 1:
            name_on_aadhaar = ' '.join(reversed(parts))
        else:
            name_on_aadhaar = name
    else:
        name_on_aadhaar = name

    # Simulate DOB mismatch (3% of records)
    if random.random() < 0.03:
        dob_on_aadhaar = str(date(
            int(str(dob)[:4]) + random.choice([-1, 1]),
            random.randint(1, 12),
            random.randint(1, 28)
        ))
    else:
        dob_on_aadhaar = str(dob)

    return {
        'pan_name':         name,
        'pan_number':       pan,
        'aadhaar_name':     name_on_aadhaar,
        'aadhaar_last4':    aadhaar,
        'dob_on_pan':       str(dob),
        'dob_on_aadhaar':   dob_on_aadhaar,
        'is_expired':       is_expired
    }

# ============================================
# CORE VALIDATION ENGINE
# ============================================

def validate_kyc_documents(customer_row):
    """
    Main validation function.
    Returns validation result for one customer.
    """
    doc_data = simulate_document_data(customer_row)

    result = {
        'master_customer_id':   customer_row['master_customer_id'],
        'full_name':            customer_row['full_name'],
        'kyc_tier':             customer_row['kyc_tier'],
        'pan_format_valid':     False,
        'aadhaar_format_valid': False,
        'name_match_score':     0,
        'name_match':           False,
        'dob_match':            False,
        'is_expired':           doc_data['is_expired'],
        'validation_status':    'pending',
        'rejection_reason':     None,
        'confidence_score':     0.0,
        'validated_at':         datetime.now()
    }

    # Step 1: Format validation
    result['pan_format_valid']     = validate_pan_format(doc_data['pan_number'])
    result['aadhaar_format_valid'] = validate_aadhaar_format(doc_data['aadhaar_last4'])

    if not result['pan_format_valid']:
        result['validation_status'] = 'format_invalid'
        result['rejection_reason']  = 'PAN format invalid'
        result['confidence_score']  = 0.0
        return result

    # Step 2: Expiry check
    if doc_data['is_expired']:
        result['validation_status'] = 'expired'
        result['rejection_reason']  = 'Document expired'
        result['confidence_score']  = 0.1
        return result

    # Step 3: Name fuzzy match
    score, name_match = match_names(
        doc_data['pan_name'],
        doc_data['aadhaar_name']
    )
    result['name_match_score'] = score
    result['name_match']       = name_match

    # Step 4: DOB match
    result['dob_match'] = (doc_data['dob_on_pan'] == doc_data['dob_on_aadhaar'])

    # Step 5: Final decision
    if not name_match:
        result['validation_status'] = 'name_mismatch'
        result['rejection_reason']  = f'Name mismatch (score: {score})'
        result['confidence_score']  = round(score / 100 * 0.5, 3)

    elif not result['dob_match']:
        result['validation_status'] = 'dob_mismatch'
        result['rejection_reason']  = 'Date of birth mismatch'
        result['confidence_score']  = 0.4

    else:
        result['validation_status'] = 'verified'
        result['rejection_reason']  = None
        result['confidence_score']  = round(0.7 + (score / 100 * 0.3), 3)

    return result

# ============================================
# BATCH VALIDATION
# ============================================

def run_batch_validation(customers_df):
    """Run validation on all customers"""
    print("Running Aadhaar-PAN validation on all customers...")
    results = []

    for i, (_, row) in enumerate(customers_df.iterrows()):
        result = validate_kyc_documents(row)
        results.append(result)

        if (i + 1) % 1000 == 0:
            print(f"  Validated {i+1} customers...")

    df = pd.DataFrame(results)
    return df

# ============================================
# LOAD RESULTS TO SQL SERVER
# ============================================

def load_kyc_events_to_sql(validation_df):
    """Load KYC validation events to fact_kyc_events"""
    print("\nLoading KYC events to SQL Server...")
    try:
        conn = pymssql.connect(
            server='localhost',
            port=1433,
            user='sa',
            password='FinShield@2024',
            database='FinShieldDB'
        )
        cursor = conn.cursor()

        loaded = 0
        for _, row in validation_df.iterrows():
            record_data = f"{row['master_customer_id']}{row['validation_status']}{row['validated_at']}"
            record_hash = hashlib.sha256(record_data.encode()).hexdigest()

            cursor.execute("""
                INSERT INTO fact_kyc_events (
                    master_customer_id, event_type, document_type,
                    kyc_tier, aadhaar_pan_match, rejection_reason,
                    verified_by, event_timestamp, record_hash
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                row['master_customer_id'],
                'submitted',
                'PAN+Aadhaar',
                row['kyc_tier'],
                row['validation_status'],
                row['rejection_reason'],
                'FinShield-AutoKYC-v1',
                row['validated_at'],
                record_hash
            ))
            loaded += 1
            if loaded % 2000 == 0:
                conn.commit()
                print(f"  {loaded} KYC events loaded...")

        conn.commit()
        conn.close()
        print(f"✅ {loaded} KYC events loaded to SQL Server")

    except Exception as e:
        print(f"❌ SQL Server error: {e}")

# ============================================
# PRINT SUMMARY
# ============================================

def print_summary(validation_df):
    print("\n" + "=" * 50)
    print("Aadhaar-PAN Validation Summary")
    print("=" * 50)

    status_counts = validation_df['validation_status'].value_counts()
    total = len(validation_df)

    for status, count in status_counts.items():
        pct = round(count / total * 100, 1)
        print(f"  {status:<20} {count:>6,}  ({pct}%)")

    print(f"\n  Total validated:     {total:,}")
    print(f"  Avg name match score: {validation_df['name_match_score'].mean():.1f}")
    print(f"  Avg confidence:       {validation_df['confidence_score'].mean():.3f}")

    print("\nValidation by KYC Tier:")
    tier_status = validation_df.groupby(['kyc_tier', 'validation_status']).size().unstack(fill_value=0)
    print(tier_status)

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 50)
    print("FinShield Pro — Aadhaar-PAN Validation")
    print("Addition 1 — India KYC Compliance")
    print("=" * 50)

    # Load customers from CSV
    customers_df = pd.read_csv('data/raw/customers.csv')
    print(f"Loaded {len(customers_df):,} customers from CSV")

    # Run validation
    validation_df = run_batch_validation(customers_df)

    # Save results
    os.makedirs('data/processed', exist_ok=True)
    validation_df.to_csv('data/processed/kyc_validation_results.csv', index=False)
    print("\n✅ Results saved to data/processed/kyc_validation_results.csv")

    # Load to SQL Server
    load_kyc_events_to_sql(validation_df)

    # Print summary
    print_summary(validation_df)

    print("\n✅ Aadhaar-PAN Validation Module Complete!")