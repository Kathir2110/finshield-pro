"""
FinShield Pro — Credit Risk Model
Sprint 3 | Step 1
XGBoost credit risk scoring with SHAP explainability
"""

import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import classification_report, roc_auc_score, accuracy_score
import xgboost as xgb
import shap
import mlflow
import mlflow.xgboost
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas
import os
import warnings
from dotenv import load_dotenv

load_dotenv()
warnings.filterwarnings('ignore')

MODEL_VERSION = "v1.0"

def load_data():
    print("Loading data from Snowflake...")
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
            c.ANNUAL_INCOME,
            c.CREDIT_SCORE,
            c.IS_PEP,
            c.IS_SANCTIONED,
            c.RISK_SCORE_100,
            c.KYC_TIER,
            c.RISK_GRADE,
            c.PEP_STATUS,
            c.KYC_VALIDATION_STATUS,
            c.CONFIDENCE_SCORE,
            COUNT(t.TRANSACTION_ID)              as TXN_COUNT,
            COALESCE(SUM(t.AMOUNT), 0)           as TOTAL_AMOUNT,
            COALESCE(AVG(t.AMOUNT), 0)           as AVG_AMOUNT,
            COALESCE(MAX(t.AMOUNT), 0)           as MAX_AMOUNT,
            COALESCE(AVG(t.FRAUD_SCORE), 0)      as AVG_FRAUD_SCORE,
            COALESCE(SUM(CASE WHEN t.IS_FRAUD_FLAGGED THEN 1 ELSE 0 END), 0) as FRAUD_FLAG_COUNT,
            COALESCE(SUM(CASE WHEN t.VELOCITY_FLAG THEN 1 ELSE 0 END), 0)    as VELOCITY_FLAG_COUNT
        FROM FINSHIELD.GOLD.DIM_CUSTOMER c
        LEFT JOIN FINSHIELD.GOLD.FACT_TRANSACTIONS t
            ON c.MASTER_CUSTOMER_ID = t.MASTER_CUSTOMER_ID
        GROUP BY
            c.MASTER_CUSTOMER_ID, c.ANNUAL_INCOME, c.CREDIT_SCORE,
            c.IS_PEP, c.IS_SANCTIONED, c.RISK_SCORE_100, c.KYC_TIER,
            c.RISK_GRADE, c.PEP_STATUS, c.KYC_VALIDATION_STATUS,
            c.CONFIDENCE_SCORE
    """)
    df = pd.DataFrame(cursor.fetchall(), columns=[desc[0] for desc in cursor.description])
    conn.close()

    # Fix dtypes — convert all numeric columns
    numeric_cols = [
        'ANNUAL_INCOME','CREDIT_SCORE','RISK_SCORE_100','CONFIDENCE_SCORE',
        'TXN_COUNT','TOTAL_AMOUNT','AVG_AMOUNT','MAX_AMOUNT',
        'AVG_FRAUD_SCORE','FRAUD_FLAG_COUNT','VELOCITY_FLAG_COUNT'
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0)

    df['IS_PEP']       = df['IS_PEP'].astype(int)
    df['IS_SANCTIONED'] = df['IS_SANCTIONED'].astype(int)

    print(f"✅ Loaded {len(df):,} records from Snowflake")
    return df

def engineer_features(df):
    print("\nEngineering features...")
    le = LabelEncoder()
    df['KYC_TIER_ENC']       = le.fit_transform(df['KYC_TIER'].fillna('BasicKYC'))
    df['PEP_STATUS_ENC']     = le.fit_transform(df['PEP_STATUS'].fillna('clean'))
    df['KYC_VALIDATION_ENC'] = le.fit_transform(df['KYC_VALIDATION_STATUS'].fillna('verified'))
    df['INCOME_TXN_RATIO']   = df['ANNUAL_INCOME'] / (df['TXN_COUNT'] + 1)
    df['FRAUD_RATE']         = df['FRAUD_FLAG_COUNT'] / (df['TXN_COUNT'] + 1)
    df['AVG_AMT_INCOME_RATIO'] = df['AVG_AMOUNT'] / (df['ANNUAL_INCOME'] + 1)

    def assign_decision(row):
        if row['CREDIT_SCORE'] >= 750 and row['RISK_SCORE_100'] < 40 and not row['IS_PEP']:
            return 0  # Approve
        elif row['CREDIT_SCORE'] >= 600 and row['RISK_SCORE_100'] < 70:
            return 1  # Review
        else:
            return 2  # Reject

    df['CREDIT_DECISION'] = df.apply(assign_decision, axis=1)
    decision_map = {0: 'Approve', 1: 'Review', 2: 'Reject'}

    print("\nCredit decision distribution:")
    for k, v in decision_map.items():
        count = (df['CREDIT_DECISION'] == k).sum()
        print(f"  {v:<10} {count:>5,}  ({round(count/len(df)*100,1)}%)")

    return df, decision_map

FEATURES = [
    'ANNUAL_INCOME','CREDIT_SCORE','IS_PEP','IS_SANCTIONED',
    'RISK_SCORE_100','KYC_TIER_ENC','PEP_STATUS_ENC',
    'KYC_VALIDATION_ENC','CONFIDENCE_SCORE',
    'TXN_COUNT','TOTAL_AMOUNT','AVG_AMOUNT','MAX_AMOUNT',
    'AVG_FRAUD_SCORE','FRAUD_FLAG_COUNT','VELOCITY_FLAG_COUNT',
    'INCOME_TXN_RATIO','FRAUD_RATE','AVG_AMT_INCOME_RATIO'
]

def prepare_data(df):
    X = df[FEATURES].fillna(0).astype(float)
    y = df['CREDIT_DECISION']
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )
    print(f"\nTrain: {len(X_train):,} | Test: {len(X_test):,}")
    return X_train, X_test, y_train, y_test

def train_model(X_train, y_train):
    print("\nTraining XGBoost credit risk model...")
    model = xgb.XGBClassifier(
        n_estimators=300, max_depth=6, learning_rate=0.05,
        subsample=0.8, colsample_bytree=0.8, random_state=42,
        eval_metric='mlogloss', verbosity=0
    )
    model.fit(X_train, y_train, eval_set=[(X_train, y_train)], verbose=False)
    print("✅ Model trained")
    return model

def evaluate_model(model, X_test, y_test, decision_map):
    print("\nEvaluating model...")
    y_pred      = model.predict(X_test)
    y_pred_prob = model.predict_proba(X_test)
    accuracy    = accuracy_score(y_test, y_pred)
    auc         = roc_auc_score(y_test, y_pred_prob, multi_class='ovr')
    print(f"  Accuracy: {accuracy:.4f}")
    print(f"  AUC-ROC:  {auc:.4f}")
    print("\nClassification Report:")
    print(classification_report(y_test, y_pred, target_names=list(decision_map.values())))
    return accuracy, auc, y_pred, y_pred_prob

def run_shap(model, X_test):
    print("\nRunning SHAP explainability...")
    explainer   = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(X_test)
    os.makedirs('data/outputs', exist_ok=True)
    # shap_values shape: (2000, 19, 3) for multiclass
    # Use class 0 (Approve) for summary plot
    shap_class0 = shap_values[:, :, 0]
    plt.figure(figsize=(10, 8))
    shap.summary_plot(shap_class0, X_test, feature_names=FEATURES, show=False)
    plt.title('SHAP Feature Importance — Credit Risk (Approve class)')
    plt.tight_layout()
    plt.savefig('data/outputs/shap_credit_risk.png', dpi=150, bbox_inches='tight')
    plt.close()
    print("✅ SHAP plot saved to data/outputs/shap_credit_risk.png")
    shap_df      = pd.DataFrame(shap_class0, columns=FEATURES)
    top_features = [row.abs().nlargest(3).index.tolist() for _, row in shap_df.iterrows()]
    return shap_values, top_features

def save_scores_to_snowflake(df, y_pred, y_pred_prob, top_features, decision_map):
    print("\nSaving risk scores to Snowflake...")
    test_size = len(y_pred)
    test_df   = df.tail(test_size).copy()
    scores    = pd.DataFrame({
        'MASTER_CUSTOMER_ID': test_df['MASTER_CUSTOMER_ID'].values,
        'SCORE_DATE':         pd.Timestamp.now().date(),
        'CREDIT_RISK_SCORE':  y_pred_prob[:, 2].round(4),
        'CREDIT_DECISION':    [decision_map[p] for p in y_pred],
        'FRAUD_RISK_SCORE':   test_df['AVG_FRAUD_SCORE'].values.round(4),
        'CHURN_RISK_SCORE':   np.random.uniform(0.1, 0.9, test_size).round(4),
        'RISK_GRADE':         test_df['RISK_GRADE'].values,
        'MODEL_VERSION':      MODEL_VERSION,
    })
    conn = snowflake.connector.connect(
        account=os.getenv('SNOWFLAKE_ACCOUNT'),
        user=os.getenv('SNOWFLAKE_USER'),
        password=os.getenv('SNOWFLAKE_PASSWORD'),
        database=os.getenv('SNOWFLAKE_DATABASE'),
        warehouse=os.getenv('SNOWFLAKE_WAREHOUSE'),
        schema='GOLD'
    )
    cursor = conn.cursor()
    try:
        cursor.execute("ALTER TABLE FINSHIELD.GOLD.FACT_RISK_SCORES ADD COLUMN MODEL_VERSION VARCHAR(20)")
    except: pass
    success, nchunks, nrows, _ = write_pandas(
        conn, scores, 'FACT_RISK_SCORES', database='FINSHIELD', schema='GOLD'
    )
    conn.close()
    print(f"✅ {nrows:,} risk scores saved to Snowflake")

def log_to_mlflow(model, accuracy, auc):
    print("\nLogging to MLflow...")
    mlflow.set_experiment("finshield_credit_risk")
    with mlflow.start_run(run_name="xgboost_credit_risk_v1"):
        mlflow.log_params({'n_estimators':300,'max_depth':6,'learning_rate':0.05})
        mlflow.log_metric("accuracy", accuracy)
        mlflow.log_metric("auc_roc",  auc)
        mlflow.xgboost.log_model(model, "credit_risk_model")
        mlflow.log_artifact("data/outputs/shap_credit_risk.png")
    print("✅ Logged to MLflow")

if __name__ == "__main__":
    print("=" * 55)
    print("FinShield Pro — XGBoost Credit Risk Model")
    print("=" * 55)
    df                               = load_data()
    df, decision_map                 = engineer_features(df)
    X_train, X_test, y_train, y_test = prepare_data(df)
    model                            = train_model(X_train, y_train)
    accuracy, auc, y_pred, y_pred_prob = evaluate_model(model, X_test, y_test, decision_map)
    shap_values, top_features        = run_shap(model, X_test)
    save_scores_to_snowflake(df, y_pred, y_pred_prob, top_features, decision_map)
    log_to_mlflow(model, accuracy, auc)
    os.makedirs('data/outputs', exist_ok=True)
    model.save_model('data/outputs/credit_risk_model.json')
    print("\n" + "=" * 55)
    print("✅ Credit Risk Model Complete!")
    print("=" * 55)
    print(f"  Accuracy: {accuracy:.4f}")
    print(f"  AUC-ROC:  {auc:.4f}")
