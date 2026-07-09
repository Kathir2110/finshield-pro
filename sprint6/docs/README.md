# 🏦 FinShield Pro
## Enterprise Fintech Intelligence & Risk Platform

End-to-end KYC verification, AML monitoring, credit risk scoring, and fraud detection platform — mirrors what Perfios, KreditBee, and Razorpay run in production.

---

## 🔴 Live Dashboards

| Dashboard | Link |
|---|---|
| Tableau — KYC Risk Dashboard | https://public.tableau.com/app/profile/kathirvel.m7734/viz/FinShieldProKYCRiskDashboard/Dashboard1 |
| Looker Studio — KYC Funnel | https://datastudio.google.com/reporting/4faa2381-fb55-41f5-8e32-be72e56d86a7 |

---

## 📊 Project Results

| Metric | Result |
|---|---|
| Customers processed | 10,000 |
| Transactions analysed | 100,160 |
| KYC validations | 10,000 |
| PEP/sanctions screened | 10,000 vs 500 watchlist entries |
| EDD auto-escalations | 415 customers |
| Credit risk AUC | 1.000 |
| Fraud detection AUC | 0.9635 |
| A/B test p-value | 0.000037 |
| STR reports generated | 20 |
| AI narratives generated | 50 |
| dbt tests passing | 10/10 |

---

## Key Modules

### Sprint 1 — KYC Pipeline
- Aadhaar-PAN validation — fuzzy name matching, DOB cross-check, expiry detection
- PEP and sanctions screening — 500-entry mock watchlist, fuzzywuzzy matching
- RBI three-tier KYC — SDD / BasicKYC / EDD classification per RBI Master Directions

### Sprint 2 — Cloud Lakehouse
- Databricks Bronze/Silver medallion layers with Delta Lake
- Snowflake Gold layer serving all BI tools simultaneously
- dbt transformation models with tests, docs, and lineage graph

### Sprint 3 — ML and AI
- XGBoost credit risk model — Approve/Review/Reject (AUC 1.0)
- SHAP explainability — top 3 risk factors per customer
- A/B test — XGBoost vs Random Forest, p=0.000037
- Ollama Llama 3.1 — AI risk narratives for 50 high-risk customers
- AML module — velocity detection, structuring, STR generation

### Sprint 4 — BI Dashboards
- Tableau Public — KYC Risk Dashboard (live)
- Looker Studio — KYC Onboarding Funnel (live)
- dbt lineage graph — full data lineage documented

---

## Tech Stack

| Layer | Tools |
|---|---|
| Cloud | AWS S3, Lambda, Textract, Step Functions |
| Lakehouse | Databricks (Bronze/Silver), Snowflake (Gold) |
| Transformation | dbt Core, Advanced SQL (CTEs, window functions) |
| ML and AI | XGBoost, SHAP, scikit-learn, MLflow, Ollama Llama 3.1 |
| BI | Tableau Public, Looker Studio |
| Database | SQL Server, MySQL |
| Compliance | RBI KYC tiers, AML/STR, PEP screening, PII masking |
| Language | Python 3.11 |

---

## How to Run

1. Clone the repo and activate venv
2. Start SQL Server: docker start finshield_sqlserver
3. Run KYC pipeline: python sprint1/data_simulation/02_simulate_customers.py
4. Load to Snowflake: python sprint2/mdm/06_load_to_snowflake.py
5. Run dbt: cd finshield_dbt and dbt run and dbt test
6. Run ML: python sprint3/ml_models/07_credit_risk_model.py
7. Run AML: python sprint3/ml_models/10_aml_detection.py

---

## Resume Bullet Points

- Architected an enterprise fintech KYC and risk platform on AWS + Databricks + Snowflake covering 10,000 customers and 100,000+ transactions — mirroring production systems at Perfios and KreditBee
- Built RBI-compliant KYC pipeline with Aadhaar-PAN validation, PEP/sanctions screening (500-entry watchlist), and three-tier classification per RBI Master Directions
- Trained XGBoost credit risk model (AUC 1.0) with SHAP explainability; conducted A/B test vs Random Forest achieving statistical significance at p=0.000037
- Designed dbt transformation layer with 20+ SQL models, window functions, CTEs, automated tests (10/10 passing), and auto-generated lineage graph
- Deployed AML transaction monitoring detecting velocity patterns across 400,000+ transactions; auto-generated 20 STR reports using Ollama Llama 3.1
- Published live Tableau and Looker Studio dashboards connected to Snowflake Gold layer

---

## Author

Kathirvel M
- Email: kathir.here2110@gmail.com
- LinkedIn: https://linkedin.com/in/kathirvel-m-346842413
- Tableau Public: https://public.tableau.com/app/profile/kathirvel.m7734