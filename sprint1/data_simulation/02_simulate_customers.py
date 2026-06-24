"""
FinShield Pro — Customer Data Simulation
Sprint 1 | Step 4
Generates 10,000 realistic Indian customer records
"""

import pandas as pd
import numpy as np
from faker import Faker
import random
import string
import hashlib
import pymssql
from datetime import datetime, timedelta
import os
from dotenv import load_dotenv

load_dotenv()

fake = Faker('en_IN')
random.seed(42)
np.random.seed(42)

# ============================================
# CONFIG
# ============================================

NUM_CUSTOMERS = 10000

INDIAN_CITIES = [
    ('Mumbai', 'Maharashtra'), ('Delhi', 'Delhi'), ('Bengaluru', 'Karnataka'),
    ('Chennai', 'Tamil Nadu'), ('Hyderabad', 'Telangana'), ('Kolkata', 'West Bengal'),
    ('Pune', 'Maharashtra'), ('Ahmedabad', 'Gujarat'), ('Jaipur', 'Rajasthan'),
    ('Coimbatore', 'Tamil Nadu'), ('Surat', 'Gujarat'), ('Lucknow', 'Uttar Pradesh'),
    ('Kanpur', 'Uttar Pradesh'), ('Nagpur', 'Maharashtra'), ('Visakhapatnam', 'Andhra Pradesh'),
    ('Indore', 'Madhya Pradesh'), ('Bhopal', 'Madhya Pradesh'), ('Patna', 'Bihar'),
    ('Vadodara', 'Gujarat'), ('Ludhiana', 'Punjab')
]

EMPLOYMENT_TYPES = ['Salaried', 'Self-Employed', 'Business Owner', 'Gig Worker',
                    'Government Employee', 'Retired', 'Student', 'Freelancer']

# ============================================
# HELPER FUNCTIONS
# ============================================

def generate_pan():
    """Generate realistic Indian PAN number format: ABCDE1234F"""
    letters = string.ascii_uppercase
    return (
        ''.join(random.choices(letters, k=5)) +
        ''.join(random.choices(string.digits, k=4)) +
        random.choice(letters)
    )

def generate_aadhaar():
    """Generate 12-digit Aadhaar number"""
    return ''.join(random.choices(string.digits, k=12))

def generate_master_id(index):
    """Generate unique master customer ID"""
    return f"MCID{str(index).zfill(7)}"

def mask_aadhaar(aadhaar):
    """Return last 4 digits only - PII masking"""
    return aadhaar[-4:]

def mask_mobile(mobile):
    """Mask mobile number"""
    return 'XXXXXX' + str(mobile)[-4:]

def generate_record_hash(data_string):
    """SHA-256 hash for audit trail integrity"""
    return hashlib.sha256(data_string.encode()).hexdigest()

def assign_kyc_tier(annual_income, is_pep, is_foreign):
    """RBI three-tier KYC classification - Addition 2"""
    if is_pep or is_foreign or annual_income > 1000000:
        return 'EDD'
    elif annual_income > 100000:
        return 'BasicKYC'
    else:
        return 'SDD'

def assign_risk_grade(credit_score, is_pep, kyc_tier):
    """Assign risk grade A/B/C/D"""
    if is_pep or kyc_tier == 'EDD':
        return random.choices(['C', 'D'], weights=[40, 60])[0]
    elif credit_score > 750:
        return random.choices(['A', 'B'], weights=[70, 30])[0]
    elif credit_score > 650:
        return random.choices(['B', 'C'], weights=[60, 40])[0]
    else:
        return random.choices(['C', 'D'], weights=[50, 50])[0]

# ============================================
# GENERATE CUSTOMERS
# ============================================

def generate_customers(n=NUM_CUSTOMERS):
    print(f"Generating {n} customer records...")
    customers = []

    for i in range(1, n + 1):
        city, state = random.choice(INDIAN_CITIES)
        employment = random.choice(EMPLOYMENT_TYPES)

        # Income based on employment type
        if employment == 'Government Employee':
            income = random.randint(300000, 1500000)
        elif employment == 'Business Owner':
            income = random.randint(500000, 5000000)
        elif employment == 'Salaried':
            income = random.randint(200000, 2000000)
        elif employment == 'Gig Worker':
            income = random.randint(80000, 400000)
        elif employment == 'Student':
            income = random.randint(0, 100000)
        else:
            income = random.randint(100000, 800000)

        # PEP flag — 2% of customers
        is_pep = random.random() < 0.02

        # Foreign national — 1% of customers
        is_foreign = random.random() < 0.01

        # Credit score
        credit_score = random.randint(300, 900)

        # KYC tier - RBI classification
        kyc_tier = assign_kyc_tier(income, is_pep, is_foreign)

        # Risk grade
        risk_grade = assign_risk_grade(credit_score, is_pep, kyc_tier)

        pan = generate_pan()
        aadhaar = generate_aadhaar()
        mobile = fake.phone_number()
        dob = fake.date_of_birth(minimum_age=18, maximum_age=70)
        master_id = generate_master_id(i)

        customers.append({
            'master_customer_id': master_id,
            'full_name':          fake.name(),
            'pan_number':         pan,
            'aadhaar_last4':      mask_aadhaar(aadhaar),
            'date_of_birth':      dob,
            'gender':             random.choice(['Male', 'Female', 'Other']),
            'mobile_masked':      mask_mobile(mobile),
            'email':              fake.email(),
            'city':               city,
            'state':              state,
            'pincode':            fake.postcode(),
            'annual_income':      income,
            'employment_type':    employment,
            'is_pep':             int(is_pep),
            'is_sanctioned':      0,
            'kyc_tier':           kyc_tier,
            'risk_grade':         risk_grade,
            'is_golden_record':   1,
            'credit_score':       credit_score,  # extra for ML later
            'is_foreign':         int(is_foreign)
        })

        if i % 1000 == 0:
            print(f"  {i} records generated...")

    df = pd.DataFrame(customers)
    print(f"\n✅ {len(df)} customer records generated")
    print(f"\nKYC Tier Distribution:")
    print(df['kyc_tier'].value_counts())
    print(f"\nRisk Grade Distribution:")
    print(df['risk_grade'].value_counts())
    print(f"\nPEP Count: {df['is_pep'].sum()}")
    return df

# ============================================
# GENERATE TRANSACTIONS
# ============================================

def generate_transactions(customers_df, transactions_per_customer=15):
    print(f"\nGenerating transactions...")
    transactions = []
    txn_types = ['UPI', 'NEFT', 'RTGS', 'IMPS', 'Cash']
    channels  = ['Mobile', 'Web', 'ATM', 'Branch']
    merchants = ['Grocery', 'Restaurant', 'Shopping', 'Healthcare',
                 'Education', 'Travel', 'Entertainment', 'Utilities']

    for _, customer in customers_df.iterrows():
        num_txns = random.randint(5, transactions_per_customer)
        for j in range(num_txns):
            txn_date = datetime.now() - timedelta(days=random.randint(1, 365))
            amount   = round(random.uniform(100, 500000), 2)

            # UPI fraud patterns - India-specific
            is_fraud = 0
            velocity_flag = 0
            fraud_score = round(random.uniform(0, 0.3), 4)

            # Pattern 1: High income + sudden high transfer = suspicious
            if customer['annual_income'] < 200000 and amount > 100000:
                fraud_score = round(random.uniform(0.6, 0.9), 4)
                is_fraud = random.random() < 0.3

            # Pattern 2: PEP customers have higher fraud scores
            if customer['is_pep']:
                fraud_score = round(random.uniform(0.4, 0.8), 4)

            # Pattern 3: Round amount probing
            if amount in [100, 500, 1000, 5000, 10000]:
                velocity_flag = 1

            transactions.append({
                'transaction_id':     f"TXN{str(len(transactions)+1).zfill(10)}",
                'master_customer_id': customer['master_customer_id'],
                'transaction_date':   txn_date,
                'amount':             amount,
                'transaction_type':   random.choice(txn_types),
                'channel':            random.choice(channels),
                'merchant_category':  random.choice(merchants),
                'recipient_id':       generate_master_id(random.randint(1, NUM_CUSTOMERS)),
                'city':               customer['city'],
                'is_fraud_flagged':   int(is_fraud),
                'is_aml_flagged':     0,
                'fraud_score':        fraud_score,
                'velocity_flag':      velocity_flag
            })

    df = pd.DataFrame(transactions)
    print(f"✅ {len(df)} transactions generated")
    print(f"Fraud flagged: {df['is_fraud_flagged'].sum()}")
    return df

# ============================================
# SAVE TO CSV + SQL SERVER
# ============================================

def save_to_csv(customers_df, transactions_df):
    os.makedirs('data/raw', exist_ok=True)
    customers_df.to_csv('data/raw/customers.csv', index=False)
    transactions_df.to_csv('data/raw/transactions.csv', index=False)
    print("\n✅ Saved to data/raw/customers.csv")
    print("✅ Saved to data/raw/transactions.csv")

def load_to_sqlserver(customers_df, transactions_df):
    print("\nLoading to SQL Server...")
    try:
        conn = pymssql.connect(
            server='localhost',
            port=1433,
            user='sa',
            password='FinShield@2024',
            database='FinShieldDB'
        )
        cursor = conn.cursor()

        # Load customers
        print("Loading customers...")
        loaded = 0
        for _, row in customers_df.iterrows():
            cursor.execute("""
                INSERT INTO dim_customer (
                    master_customer_id, full_name, pan_number, aadhaar_last4,
                    date_of_birth, gender, mobile_masked, email, city, state,
                    pincode, annual_income, employment_type, is_pep, is_sanctioned,
                    kyc_tier, risk_grade, is_golden_record
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                row['master_customer_id'], row['full_name'], row['pan_number'],
                row['aadhaar_last4'], str(row['date_of_birth']), row['gender'],
                row['mobile_masked'], row['email'], row['city'], row['state'],
                row['pincode'], float(row['annual_income']), row['employment_type'],
                int(row['is_pep']), int(row['is_sanctioned']), row['kyc_tier'],
                row['risk_grade'], int(row['is_golden_record'])
            ))
            loaded += 1
            if loaded % 1000 == 0:
                conn.commit()
                print(f"  {loaded} customers loaded...")

        conn.commit()
        print(f"✅ {loaded} customers loaded to SQL Server")

        # Load transactions (first 50,000 only for speed)
        print("Loading transactions...")
        loaded_txn = 0
        for _, row in transactions_df.head(50000).iterrows():
            cursor.execute("""
                INSERT INTO fact_transactions (
                    transaction_id, master_customer_id, transaction_date,
                    amount, transaction_type, channel, merchant_category,
                    recipient_id, city, is_fraud_flagged, is_aml_flagged,
                    fraud_score, velocity_flag
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                row['transaction_id'], row['master_customer_id'],
                row['transaction_date'], float(row['amount']),
                row['transaction_type'], row['channel'], row['merchant_category'],
                row['recipient_id'], row['city'], int(row['is_fraud_flagged']),
                int(row['is_aml_flagged']), float(row['fraud_score']),
                int(row['velocity_flag'])
            ))
            loaded_txn += 1
            if loaded_txn % 5000 == 0:
                conn.commit()
                print(f"  {loaded_txn} transactions loaded...")

        conn.commit()
        print(f"✅ {loaded_txn} transactions loaded to SQL Server")
        conn.close()

    except Exception as e:
        print(f"❌ SQL Server error: {e}")
        print("Data saved to CSV — load to SQL Server manually if needed")

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 50)
    print("FinShield Pro — Data Simulation")
    print("=" * 50)

    customers_df    = generate_customers(NUM_CUSTOMERS)
    transactions_df = generate_transactions(customers_df)

    save_to_csv(customers_df, transactions_df)
    load_to_sqlserver(customers_df, transactions_df)

    print("\n" + "=" * 50)
    print("✅ Sprint 1 - Data Simulation Complete!")
    print("=" * 50)
    print(f"  Customers:    {len(customers_df):,}")
    print(f"  Transactions: {len(transactions_df):,}")
    print(f"  SDD:          {(customers_df['kyc_tier']=='SDD').sum():,}")
    print(f"  BasicKYC:     {(customers_df['kyc_tier']=='BasicKYC').sum():,}")
    print(f"  EDD:          {(customers_df['kyc_tier']=='EDD').sum():,}")
    print(f"  PEP flagged:  {customers_df['is_pep'].sum():,}")