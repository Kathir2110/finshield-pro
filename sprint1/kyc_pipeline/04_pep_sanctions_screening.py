"""
FinShield Pro — PEP & Sanctions Screening Module
Sprint 1 | Step 6 | Addition 4
Screens all customers against simulated PEP and sanctions watchlist
Flags: clean / pep_detected / sanctioned / adverse_media
"""

import pandas as pd
import numpy as np
from fuzzywuzzy import fuzz
from faker import Faker
import random
import pymssql
from datetime import datetime
import os

fake = Faker('en_IN')
random.seed(42)

# ============================================
# GENERATE MOCK WATCHLIST
# ============================================

def generate_watchlist():
    """
    Generate a realistic mock watchlist of:
    - 200 PEP names (politicians, govt officials)
    - 200 sanctioned entities (OFAC/UN style)
    - 100 adverse media names
    """
    print("Generating mock watchlist...")

    # Indian PEP names (politicians, bureaucrats)
    pep_titles   = ['Minister', 'Secretary', 'Commissioner', 'Director General',
                    'Chief Minister', 'Governor', 'Judge', 'Ambassador']
    pep_names    = []
    for _ in range(200):
        name   = fake.name()
        title  = random.choice(pep_titles)
        source = random.choice(['RBI', 'ED', 'CBI', 'PMO', 'Finance Ministry'])
        pep_names.append({
            'entity_name':  name,
            'entity_type':  'PEP',
            'list_source':  source,
            'country':      'India',
            'added_date':   fake.date_between(start_date='-3y', end_date='today'),
            'is_active':    1,
            'title':        title
        })

    # Sanctioned entities (OFAC/UN style)
    sanctioned_names = []
    countries = ['Iran', 'North Korea', 'Russia', 'Syria', 'Myanmar', 'Venezuela']
    for _ in range(200):
        name   = fake.name()
        source = random.choice(['OFAC', 'UN', 'EU', 'UK_HMT'])
        sanctioned_names.append({
            'entity_name':  name,
            'entity_type':  'Sanctioned',
            'list_source':  source,
            'country':      random.choice(countries),
            'added_date':   fake.date_between(start_date='-5y', end_date='today'),
            'is_active':    1,
            'title':        'Sanctioned Entity'
        })

    # Adverse media names
    adverse_names = []
    for _ in range(100):
        name = fake.name()
        adverse_names.append({
            'entity_name':  name,
            'entity_type':  'Adverse',
            'list_source':  'Local_News',
            'country':      'India',
            'added_date':   fake.date_between(start_date='-2y', end_date='today'),
            'is_active':    1,
            'title':        'Adverse Media'
        })

    watchlist_df = pd.DataFrame(pep_names + sanctioned_names + adverse_names)
    print(f"✅ Watchlist generated: {len(watchlist_df)} entries")
    print(watchlist_df['entity_type'].value_counts())
    return watchlist_df

# ============================================
# SAVE WATCHLIST
# ============================================

def save_watchlist(watchlist_df):
    os.makedirs('data/watchlists', exist_ok=True)
    watchlist_df.to_csv('data/watchlists/pep_sanctions_watchlist.csv', index=False)
    print("✅ Watchlist saved to data/watchlists/pep_sanctions_watchlist.csv")

def load_watchlist_to_sql(watchlist_df):
    """Load watchlist to dim_watchlist table"""
    try:
        conn = pymssql.connect(
            server='localhost', port=1433,
            user='sa', password='FinShield@2024',
            database='FinShieldDB'
        )
        cursor = conn.cursor()
        loaded = 0
        for _, row in watchlist_df.iterrows():
            cursor.execute("""
                INSERT INTO dim_watchlist (
                    entity_name, entity_type, list_source,
                    country, added_date, is_active
                ) VALUES (%s,%s,%s,%s,%s,%s)
            """, (
                row['entity_name'], row['entity_type'], row['list_source'],
                row['country'], str(row['added_date']), int(row['is_active'])
            ))
            loaded += 1
        conn.commit()
        conn.close()
        print(f"✅ {loaded} watchlist entries loaded to SQL Server")
    except Exception as e:
        print(f"❌ SQL Server error: {e}")

# ============================================
# SCREENING ENGINE
# ============================================

def screen_customer(customer_name, watchlist_df, threshold=85):
    """
    Screen one customer against full watchlist.
    Uses fuzzy matching to catch name variations.
    Returns best match result.
    """
    customer_name_upper = str(customer_name).upper().strip()
    best_score  = 0
    best_match  = None
    match_type  = 'clean'

    for _, watch_entry in watchlist_df.iterrows():
        watch_name = str(watch_entry['entity_name']).upper().strip()

        # Token sort ratio handles name order differences
        score = fuzz.token_sort_ratio(customer_name_upper, watch_name)

        if score > best_score:
            best_score  = score
            best_match  = watch_entry
            if score >= threshold:
                match_type = watch_entry['entity_type'].lower()
                if match_type == 'pep':
                    match_type = 'pep_detected'
                elif match_type == 'sanctioned':
                    match_type = 'sanctioned'
                elif match_type == 'adverse':
                    match_type = 'adverse_media'

    if best_score < threshold:
        match_type = 'clean'

    return {
        'match_type':       match_type,
        'best_score':       best_score,
        'matched_name':     best_match['entity_name'] if best_match is not None else None,
        'matched_source':   best_match['list_source'] if best_match is not None else None,
        'matched_country':  best_match['country'] if best_match is not None else None,
    }

# ============================================
# BATCH SCREENING
# ============================================

def run_batch_screening(customers_df, watchlist_df):
    """Screen all customers against watchlist"""
    print(f"\nScreening {len(customers_df):,} customers against {len(watchlist_df)} watchlist entries...")
    print("This may take 2-3 minutes...")

    results = []
    for i, (_, customer) in enumerate(customers_df.iterrows()):
        screen_result = screen_customer(customer['full_name'], watchlist_df)

        # Also check customers already flagged as PEP in our data
        if customer['is_pep'] == 1 or customer['is_pep'] == True:
            screen_result['match_type'] = 'pep_detected'
            screen_result['best_score'] = max(screen_result['best_score'], 90)

        results.append({
            'master_customer_id':   customer['master_customer_id'],
            'full_name':            customer['full_name'],
            'kyc_tier':             customer['kyc_tier'],
            'pep_status':           screen_result['match_type'],
            'match_score':          screen_result['best_score'],
            'matched_name':         screen_result['matched_name'],
            'matched_source':       screen_result['matched_source'],
            'matched_country':      screen_result['matched_country'],
            'screened_at':          datetime.now(),
            'auto_edd_triggered':   1 if screen_result['match_type'] in
                                    ['pep_detected', 'sanctioned'] else 0
        })

        if (i + 1) % 1000 == 0:
            print(f"  Screened {i+1:,} customers...")

    return pd.DataFrame(results)

# ============================================
# UPDATE KYC TIER FOR PEP/SANCTIONED
# ============================================

def update_edd_tier_in_sql(screening_df):
    """Auto-upgrade PEP/sanctioned customers to EDD tier"""
    print("\nUpdating EDD tier for flagged customers...")
    edd_customers = screening_df[
        screening_df['pep_status'].isin(['pep_detected', 'sanctioned'])
    ]

    if len(edd_customers) == 0:
        print("No customers to upgrade to EDD")
        return

    try:
        conn = pymssql.connect(
            server='localhost', port=1433,
            user='sa', password='FinShield@2024',
            database='FinShieldDB'
        )
        cursor = conn.cursor()
        updated = 0

        for _, row in edd_customers.iterrows():
            is_pep        = 1 if row['pep_status'] == 'pep_detected' else 0
            is_sanctioned = 1 if row['pep_status'] == 'sanctioned' else 0

            cursor.execute("""
                UPDATE dim_customer
                SET kyc_tier     = 'EDD',
                    is_pep       = %s,
                    is_sanctioned = %s,
                    updated_at   = GETDATE()
                WHERE master_customer_id = %s
            """, (is_pep, is_sanctioned, row['master_customer_id']))
            updated += 1

        conn.commit()

        # Log EDD escalation events
        for _, row in edd_customers.iterrows():
            cursor.execute("""
                INSERT INTO fact_kyc_events (
                    master_customer_id, event_type, document_type,
                    kyc_tier, pep_status, rejection_reason,
                    verified_by, event_timestamp
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                row['master_customer_id'],
                'escalated',
                'Watchlist_Screen',
                'EDD',
                row['pep_status'],
                f"Watchlist match: {row['matched_name']} (score:{row['match_score']})",
                'FinShield-PEP-Screen-v1',
                row['screened_at']
            ))

        conn.commit()
        conn.close()
        print(f"✅ {updated} customers upgraded to EDD tier")

    except Exception as e:
        print(f"❌ SQL Server error: {e}")

# ============================================
# PRINT SUMMARY
# ============================================

def print_summary(screening_df):
    print("\n" + "=" * 50)
    print("PEP & Sanctions Screening Summary")
    print("=" * 50)

    status_counts = screening_df['pep_status'].value_counts()
    total = len(screening_df)

    for status, count in status_counts.items():
        pct = round(count / total * 100, 2)
        print(f"  {status:<20} {count:>6,}  ({pct}%)")

    print(f"\n  Total screened:       {total:,}")
    print(f"  Auto EDD triggered:   {screening_df['auto_edd_triggered'].sum():,}")
    print(f"  Avg match score:      {screening_df['match_score'].mean():.1f}")

    print("\nScreening by KYC Tier:")
    tier_pep = screening_df.groupby(['kyc_tier', 'pep_status']).size().unstack(fill_value=0)
    print(tier_pep)

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 50)
    print("FinShield Pro — PEP & Sanctions Screening")
    print("Addition 4 — Compliance Watchlist Engine")
    print("=" * 50)

    # Generate and save watchlist
    watchlist_df = generate_watchlist()
    save_watchlist(watchlist_df)
    load_watchlist_to_sql(watchlist_df)

    # Load customers
    customers_df = pd.read_csv('data/raw/customers.csv')
    print(f"\nLoaded {len(customers_df):,} customers")

    # Run screening
    screening_df = run_batch_screening(customers_df, watchlist_df)

    # Save results
    screening_df.to_csv('data/processed/pep_screening_results.csv', index=False)
    print("✅ Results saved to data/processed/pep_screening_results.csv")

    # Update EDD tier in SQL Server
    update_edd_tier_in_sql(screening_df)

    # Print summary
    print_summary(screening_df)

    print("\n✅ PEP & Sanctions Screening Complete!")