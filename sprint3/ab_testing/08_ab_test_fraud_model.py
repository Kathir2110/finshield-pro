"""
FinShield Pro — A/B Testing: Fraud Detection Models
Sprint 3 | Step 2
Model A: XGBoost (baseline)
Model B: Random Forest (challenger)
Statistical significance test: Chi-square + p-value
"""

import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import (
    classification_report, roc_auc_score,
    accuracy_score, confusion_matrix
)
from sklearn.ensemble import RandomForestClassifier
import xgboost as xgb
from scipy import stats
import mlflow
import mlflow.sklearn
import mlflow.xgboost
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import snowflake.connector
import os
import warnings
from dotenv import load_dotenv

load_dotenv()
warnings.filterwarnings('ignore')

# ============================================
# LOAD DATA
# ============================================

def load_fraud_data():
    print("Loading transaction data from Snowflake...")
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
            t.AMOUNT,
            t.IS_FRAUD_FLAGGED,
            t.FRAUD_SCORE,
            t.VELOCITY_FLAG,
            t.IS_AML_FLAGGED,
            CASE WHEN t.TRANSACTION_TYPE = 'UPI'   THEN 1 ELSE 0 END as IS_UPI,
            CASE WHEN t.TRANSACTION_TYPE = 'NEFT'  THEN 1 ELSE 0 END as IS_NEFT,
            CASE WHEN t.TRANSACTION_TYPE = 'Cash'  THEN 1 ELSE 0 END as IS_CASH,
            CASE WHEN t.CHANNEL = 'Mobile'         THEN 1 ELSE 0 END as IS_MOBILE,
            CASE WHEN t.CHANNEL = 'ATM'            THEN 1 ELSE 0 END as IS_ATM,
            c.CREDIT_SCORE,
            c.RISK_SCORE_100,
            c.IS_PEP,
            c.ANNUAL_INCOME,
            c.KYC_TIER
        FROM FINSHIELD.GOLD.FACT_TRANSACTIONS t
        JOIN FINSHIELD.GOLD.DIM_CUSTOMER c
            ON t.MASTER_CUSTOMER_ID = c.MASTER_CUSTOMER_ID
        LIMIT 50000
    """)
    df = pd.DataFrame(cursor.fetchall(), columns=[desc[0] for desc in cursor.description])
    conn.close()

    # Fix dtypes
    numeric_cols = [
        'AMOUNT','FRAUD_SCORE','CREDIT_SCORE','RISK_SCORE_100','ANNUAL_INCOME'
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

    bool_cols = [
        'IS_FRAUD_FLAGGED','VELOCITY_FLAG','IS_AML_FLAGGED',
        'IS_UPI','IS_NEFT','IS_CASH','IS_MOBILE','IS_ATM','IS_PEP'
    ]
    for col in bool_cols:
        df[col] = df[col].astype(int)

    le = LabelEncoder()
    df['KYC_TIER_ENC'] = le.fit_transform(df['KYC_TIER'].fillna('BasicKYC'))

    print(f"✅ Loaded {len(df):,} transactions")
    print(f"   Fraud flagged: {df['IS_FRAUD_FLAGGED'].sum():,} ({df['IS_FRAUD_FLAGGED'].mean()*100:.1f}%)")
    return df

# ============================================
# FEATURE ENGINEERING
# ============================================

FRAUD_FEATURES = [
    'AMOUNT','FRAUD_SCORE','VELOCITY_FLAG','IS_AML_FLAGGED',
    'IS_UPI','IS_NEFT','IS_CASH','IS_MOBILE','IS_ATM',
    'CREDIT_SCORE','RISK_SCORE_100','IS_PEP',
    'ANNUAL_INCOME','KYC_TIER_ENC'
]

def prepare_fraud_data(df):
    X = df[FRAUD_FEATURES].fillna(0).astype(float)
    y = df['IS_FRAUD_FLAGGED']

    # Split into two halves for A/B test
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.3, random_state=42, stratify=y
    )

    # Split test set into Group A and Group B
    mid = len(X_test) // 2
    X_test_a, y_test_a = X_test.iloc[:mid], y_test.iloc[:mid]
    X_test_b, y_test_b = X_test.iloc[mid:], y_test.iloc[mid:]

    print(f"\nTrain: {len(X_train):,}")
    print(f"Test Group A (XGBoost):       {len(X_test_a):,}")
    print(f"Test Group B (Random Forest): {len(X_test_b):,}")
    return X_train, X_test_a, X_test_b, y_train, y_test_a, y_test_b

# ============================================
# MODEL A — XGBOOST (BASELINE)
# ============================================

def train_model_a(X_train, y_train):
    print("\nTraining Model A — XGBoost (baseline)...")
    model = xgb.XGBClassifier(
        n_estimators=200, max_depth=5, learning_rate=0.1,
        subsample=0.8, colsample_bytree=0.8,
        random_state=42, verbosity=0,
        scale_pos_weight=10  # handle class imbalance
    )
    model.fit(X_train, y_train, verbose=False)
    print("✅ Model A trained")
    return model

# ============================================
# MODEL B — RANDOM FOREST (CHALLENGER)
# ============================================

def train_model_b(X_train, y_train):
    print("\nTraining Model B — Random Forest (challenger)...")
    model = RandomForestClassifier(
        n_estimators=200, max_depth=8,
        random_state=42, n_jobs=-1,
        class_weight='balanced'
    )
    model.fit(X_train, y_train)
    print("✅ Model B trained")
    return model

# ============================================
# EVALUATE MODELS
# ============================================

def evaluate_model(model, X_test, y_test, name):
    y_pred      = model.predict(X_test)
    y_pred_prob = model.predict_proba(X_test)[:, 1]
    accuracy    = accuracy_score(y_test, y_pred)
    auc         = roc_auc_score(y_test, y_pred_prob)
    cm          = confusion_matrix(y_test, y_pred)

    print(f"\n{name} Results:")
    print(f"  Accuracy: {accuracy:.4f}")
    print(f"  AUC-ROC:  {auc:.4f}")
    print(f"  Confusion Matrix:")
    print(f"    TN={cm[0][0]:,}  FP={cm[0][1]:,}")
    print(f"    FN={cm[1][0]:,}  TP={cm[1][1]:,}")
    print(classification_report(y_test, y_pred, target_names=['Legit','Fraud']))

    return accuracy, auc, y_pred, y_pred_prob

# ============================================
# A/B STATISTICAL SIGNIFICANCE TEST
# ============================================

def run_ab_test(y_test_a, y_pred_a, y_test_b, y_pred_b, auc_a, auc_b):
    print("\n" + "=" * 55)
    print("A/B TEST — STATISTICAL SIGNIFICANCE")
    print("=" * 55)

    # Correct predictions for each group
    correct_a = (y_pred_a == y_test_a.values).astype(int)
    correct_b = (y_pred_b == y_test_b.values).astype(int)

    # Chi-square test
    contingency_table = np.array([
        [correct_a.sum(),       len(correct_a) - correct_a.sum()],
        [correct_b.sum(),       len(correct_b) - correct_b.sum()]
    ])

    chi2, p_value, dof, expected = stats.chi2_contingency(contingency_table)

    # T-test on accuracy distributions
    t_stat, t_pvalue = stats.ttest_ind(correct_a, correct_b)

    print(f"\n  Hypothesis:")
    print(f"  H0: No significant difference between Model A and Model B")
    print(f"  H1: Model B significantly outperforms Model A")
    print(f"\n  Model A (XGBoost)       AUC: {auc_a:.4f}  Accuracy: {correct_a.mean():.4f}")
    print(f"  Model B (Random Forest) AUC: {auc_b:.4f}  Accuracy: {correct_b.mean():.4f}")
    print(f"\n  Chi-square statistic: {chi2:.4f}")
    print(f"  Degrees of freedom:   {dof}")
    print(f"  p-value:              {p_value:.6f}")
    print(f"  T-statistic:          {t_stat:.4f}")
    print(f"  T-test p-value:       {t_pvalue:.6f}")

    alpha = 0.05
    if p_value < alpha:
        if auc_b > auc_a:
            winner = "Model B (Random Forest)"
            conclusion = "REJECT H0 — Model B is significantly better"
        else:
            winner = "Model A (XGBoost)"
            conclusion = "REJECT H0 — Model A is significantly better"
    else:
        winner = "No clear winner"
        conclusion = "FAIL TO REJECT H0 — No significant difference"

    print(f"\n  α (significance level): {alpha}")
    print(f"  Result: {conclusion}")
    print(f"  Winner: {winner}")

    return {
        'chi2':        chi2,
        'p_value':     p_value,
        'dof':         dof,
        't_stat':      t_stat,
        't_pvalue':    t_pvalue,
        'auc_a':       auc_a,
        'auc_b':       auc_b,
        'acc_a':       correct_a.mean(),
        'acc_b':       correct_b.mean(),
        'winner':      winner,
        'conclusion':  conclusion
    }

# ============================================
# VISUALISE A/B RESULTS
# ============================================

def plot_ab_results(results):
    os.makedirs('data/outputs', exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    # AUC comparison
    models = ['Model A\n(XGBoost)', 'Model B\n(Random Forest)']
    aucs   = [results['auc_a'], results['auc_b']]
    colors = ['#4C72B0', '#DD8452']
    axes[0].bar(models, aucs, color=colors, alpha=0.8, edgecolor='black')
    axes[0].set_ylim(0, 1.1)
    axes[0].set_title('AUC-ROC Comparison', fontsize=14, fontweight='bold')
    axes[0].set_ylabel('AUC-ROC Score')
    for i, v in enumerate(aucs):
        axes[0].text(i, v + 0.01, f'{v:.4f}', ha='center', fontweight='bold')

    # p-value visualisation
    axes[1].bar(['p-value'], [results['p_value']], color='#C44E52', alpha=0.8, edgecolor='black')
    axes[1].axhline(y=0.05, color='green', linestyle='--', linewidth=2, label='α = 0.05')
    axes[1].set_title('Statistical Significance (p-value)', fontsize=14, fontweight='bold')
    axes[1].set_ylabel('p-value')
    axes[1].legend()
    axes[1].text(0, results['p_value'] + 0.001,
                 f"p={results['p_value']:.4f}", ha='center', fontweight='bold')

    plt.suptitle(f"A/B Test Results — {results['conclusion']}", fontsize=12)
    plt.tight_layout()
    plt.savefig('data/outputs/ab_test_results.png', dpi=150, bbox_inches='tight')
    plt.close()
    print("\n✅ A/B test plot saved to data/outputs/ab_test_results.png")

# ============================================
# LOG TO MLFLOW
# ============================================

def log_ab_to_mlflow(model_a, model_b, results):
    print("\nLogging A/B test to MLflow...")
    mlflow.set_experiment("finshield_fraud_ab_test")

    with mlflow.start_run(run_name="model_a_xgboost"):
        mlflow.log_metric("auc_roc",  results['auc_a'])
        mlflow.log_metric("accuracy", results['acc_a'])
        mlflow.xgboost.log_model(model_a, "fraud_xgboost")

    with mlflow.start_run(run_name="model_b_random_forest"):
        mlflow.log_metric("auc_roc",  results['auc_b'])
        mlflow.log_metric("accuracy", results['acc_b'])
        mlflow.sklearn.log_model(model_b, "fraud_rf")

    with mlflow.start_run(run_name="ab_test_comparison"):
        mlflow.log_metric("chi2_statistic", results['chi2'])
        mlflow.log_metric("p_value",        results['p_value'])
        mlflow.log_metric("auc_delta",      results['auc_b'] - results['auc_a'])
        mlflow.log_param("winner",          results['winner'])
        mlflow.log_param("conclusion",      results['conclusion'])
        mlflow.log_artifact("data/outputs/ab_test_results.png")

    print("✅ A/B test logged to MLflow")

# ============================================
# MAIN
# ============================================

if __name__ == "__main__":
    print("=" * 55)
    print("FinShield Pro — A/B Test: Fraud Detection Models")
    print("Model A: XGBoost  vs  Model B: Random Forest")
    print("=" * 55)

    # Load data
    df = load_fraud_data()

    # Prepare
    X_train, X_test_a, X_test_b, y_train, y_test_a, y_test_b = prepare_fraud_data(df)

    # Train both models
    model_a = train_model_a(X_train, y_train)
    model_b = train_model_b(X_train, y_train)

    # Evaluate
    acc_a, auc_a, y_pred_a, y_prob_a = evaluate_model(model_a, X_test_a, y_test_a, "Model A — XGBoost")
    acc_b, auc_b, y_pred_b, y_prob_b = evaluate_model(model_b, X_test_b, y_test_b, "Model B — Random Forest")

    # A/B statistical test
    results = run_ab_test(y_test_a, y_pred_a, y_test_b, y_pred_b, auc_a, auc_b)

    # Plot
    plot_ab_results(results)

    # Save results
    os.makedirs('data/outputs', exist_ok=True)
    pd.DataFrame([results]).to_csv('data/outputs/ab_test_results.csv', index=False)
    print("✅ Results saved to data/outputs/ab_test_results.csv")

    # Log to MLflow
    log_ab_to_mlflow(model_a, model_b, results)

    # Save models
    model_a.save_model('data/outputs/fraud_xgboost_model.json')
    import joblib
    joblib.dump(model_b, 'data/outputs/fraud_rf_model.pkl')

    print("\n" + "=" * 55)
    print("✅ A/B Test Complete!")
    print("=" * 55)
    print(f"  Model A AUC: {auc_a:.4f}")
    print(f"  Model B AUC: {auc_b:.4f}")
    print(f"  p-value:     {results['p_value']:.6f}")
    print(f"  Winner:      {results['winner']}")
    