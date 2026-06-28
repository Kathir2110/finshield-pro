-- ============================================
-- FinShield Pro — Database & Schema Creation
-- Sprint 1 | Step 3
-- ============================================

-- Create the database
IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = 'FinShieldDB')
BEGIN
    CREATE DATABASE FinShieldDB;
END
GO

USE FinShieldDB;
GO

-- ============================================
-- DIMENSION TABLES
-- ============================================

-- Customer master (MDM golden record goes here)
CREATE TABLE dim_customer (
    customer_id         INT IDENTITY(1,1) PRIMARY KEY,
    master_customer_id  VARCHAR(50) UNIQUE NOT NULL,
    full_name           VARCHAR(100) NOT NULL,
    pan_number          VARCHAR(20),
    aadhaar_last4       VARCHAR(4),
    date_of_birth       DATE,
    gender              VARCHAR(10),
    mobile_masked       VARCHAR(20),
    email               VARCHAR(100),
    city                VARCHAR(50),
    state               VARCHAR(50),
    pincode             VARCHAR(10),
    annual_income       DECIMAL(15,2),
    employment_type     VARCHAR(50),
    is_pep              BIT DEFAULT 0,
    is_sanctioned       BIT DEFAULT 0,
    kyc_tier            VARCHAR(20),   -- SDD / BasicKYC / EDD
    risk_grade          VARCHAR(10),   -- A / B / C / D
    is_golden_record    BIT DEFAULT 1,
    created_at          DATETIME DEFAULT GETDATE(),
    updated_at          DATETIME DEFAULT GETDATE()
);
GO

-- KYC tier reference
CREATE TABLE dim_kyc_tier (
    tier_id             INT IDENTITY(1,1) PRIMARY KEY,
    tier_code           VARCHAR(20) NOT NULL,  -- SDD / BasicKYC / EDD
    tier_name           VARCHAR(50) NOT NULL,
    risk_level          VARCHAR(20),
    income_min          DECIMAL(15,2),
    income_max          DECIMAL(15,2),
    pep_flag            BIT DEFAULT 0,
    description         VARCHAR(200)
);
GO

-- Insert RBI tier reference data
INSERT INTO dim_kyc_tier VALUES
('SDD',      'Simplified Due Diligence', 'Low',    0,       100000,  0, 'Low risk customers - fast track'),
('BasicKYC', 'Basic KYC',               'Medium', 100001, 1000000,  0, 'Standard verification required'),
('EDD',      'Enhanced Due Diligence',  'High',  1000001, 99999999, 1, 'High risk - PEP or high income');
GO

-- Date dimension
CREATE TABLE dim_date (
    date_id     INT PRIMARY KEY,
    full_date   DATE NOT NULL,
    day_num     INT,
    month_num   INT,
    month_name  VARCHAR(20),
    quarter     INT,
    year_num    INT,
    is_weekend  BIT
);
GO

-- Geography dimension
CREATE TABLE dim_geography (
    geo_id      INT IDENTITY(1,1) PRIMARY KEY,
    city        VARCHAR(50),
    state       VARCHAR(50),
    region      VARCHAR(50),
    pincode     VARCHAR(10)
);
GO

-- Risk hierarchy (simulates Oracle DRM)
CREATE TABLE dim_hierarchy (
    hierarchy_id    INT IDENTITY(1,1) PRIMARY KEY,
    parent_id       INT,
    level_num       INT,
    level_name      VARCHAR(50),
    label           VARCHAR(100),
    category        VARCHAR(50)   -- RiskTier / Product / Geography
);
GO

-- Insert Oracle DRM-style hierarchy
INSERT INTO dim_hierarchy (parent_id, level_num, level_name, label, category) VALUES
(NULL, 1, 'Root',       'All Customers',     'RiskTier'),
(1,    2, 'Risk Tier',  'High Risk',         'RiskTier'),
(1,    2, 'Risk Tier',  'Medium Risk',       'RiskTier'),
(1,    2, 'Risk Tier',  'Low Risk',          'RiskTier'),
(2,    3, 'Sub Type',   'Credit Risk',       'RiskTier'),
(2,    3, 'Sub Type',   'Fraud Risk',        'RiskTier'),
(2,    3, 'Sub Type',   'AML Risk',          'RiskTier');
GO

-- ============================================
-- FACT TABLES
-- ============================================

-- KYC events audit trail
CREATE TABLE fact_kyc_events (
    event_id            INT IDENTITY(1,1) PRIMARY KEY,
    master_customer_id  VARCHAR(50) NOT NULL,
    event_type          VARCHAR(50),  -- submitted / verified / rejected / expired / escalated
    document_type       VARCHAR(50),  -- PAN / Aadhaar / Photo / Income
    kyc_tier            VARCHAR(20),
    aadhaar_pan_match   VARCHAR(20),  -- verified / name_mismatch / dob_mismatch / expired
    pep_status          VARCHAR(20),  -- clean / pep_detected / sanctioned
    adverse_media       VARCHAR(20),  -- clean / adverse / uncertain
    rejection_reason    VARCHAR(200),
    verified_by         VARCHAR(50),
    event_timestamp     DATETIME DEFAULT GETDATE(),
    expiry_date         DATE,
    record_hash         VARCHAR(64)   -- SHA-256 for audit integrity
);
GO

-- Transactions
CREATE TABLE fact_transactions (
    transaction_id      VARCHAR(50) PRIMARY KEY,
    master_customer_id  VARCHAR(50) NOT NULL,
    transaction_date    DATETIME,
    amount              DECIMAL(15,2),
    transaction_type    VARCHAR(30),  -- UPI / NEFT / RTGS / IMPS / Cash
    channel             VARCHAR(30),  -- Mobile / Web / ATM / Branch
    merchant_category   VARCHAR(50),
    recipient_id        VARCHAR(50),
    city                VARCHAR(50),
    is_fraud_flagged    BIT DEFAULT 0,
    is_aml_flagged      BIT DEFAULT 0,
    fraud_score         DECIMAL(5,4),
    velocity_flag       BIT DEFAULT 0,
    created_at          DATETIME DEFAULT GETDATE()
);
GO

-- Risk scores (ML model output)
CREATE TABLE fact_risk_scores (
    score_id            INT IDENTITY(1,1) PRIMARY KEY,
    master_customer_id  VARCHAR(50) NOT NULL,
    score_date          DATE,
    credit_risk_score   DECIMAL(5,4),
    credit_decision     VARCHAR(20),  -- Approve / Review / Reject
    fraud_risk_score    DECIMAL(5,4),
    churn_risk_score    DECIMAL(5,4),
    aml_risk_score      DECIMAL(5,4),
    risk_grade          VARCHAR(10),  -- A / B / C / D
    shap_top_feature1   VARCHAR(100),
    shap_top_feature2   VARCHAR(100),
    shap_top_feature3   VARCHAR(100),
    ai_narrative        VARCHAR(MAX), -- Ollama GenAI output
    model_version       VARCHAR(20),
    created_at          DATETIME DEFAULT GETDATE()
);
GO

-- AML suspicious transaction reports
CREATE TABLE fact_str_reports (
    str_id              INT IDENTITY(1,1) PRIMARY KEY,
    master_customer_id  VARCHAR(50) NOT NULL,
    report_date         DATE,
    str_type            VARCHAR(50),   -- velocity / round_trip / mule_network / structuring
    total_amount        DECIMAL(15,2),
    transaction_count   INT,
    network_cluster_id  VARCHAR(50),
    str_status          VARCHAR(20),   -- draft / filed / closed
    filed_date          DATE,
    narrative           VARCHAR(MAX),
    created_at          DATETIME DEFAULT GETDATE()
);
GO

-- PEP & sanctions watchlist
CREATE TABLE dim_watchlist (
    watchlist_id        INT IDENTITY(1,1) PRIMARY KEY,
    entity_name         VARCHAR(100) NOT NULL,
    entity_type         VARCHAR(20),   -- PEP / Sanctioned / Adverse
    list_source         VARCHAR(50),   -- OFAC / UN / EU / RBI / Local
    country             VARCHAR(50),
    added_date          DATE,
    is_active           BIT DEFAULT 1
);
GO

-- ============================================
-- INDEXES for performance
-- ============================================

CREATE INDEX idx_kyc_customer ON fact_kyc_events(master_customer_id);
CREATE INDEX idx_txn_customer ON fact_transactions(master_customer_id);
CREATE INDEX idx_txn_date     ON fact_transactions(transaction_date);
CREATE INDEX idx_risk_customer ON fact_risk_scores(master_customer_id);
CREATE INDEX idx_str_customer  ON fact_str_reports(master_customer_id);
GO

-- ============================================
-- Verify all tables created
-- ============================================

SELECT 
    TABLE_NAME,
    TABLE_TYPE
FROM INFORMATION_SCHEMA.TABLES
WHERE TABLE_CATALOG = 'FinShieldDB'
ORDER BY TABLE_NAME;
GO

PRINT 'FinShieldDB schema created successfully!';
GO