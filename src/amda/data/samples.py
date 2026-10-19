"""Curated sample datasets and drifted streaming batches for instant 1-click testing in AMDA AutoML Studio."""

from __future__ import annotations
import os
from pathlib import Path
from typing import Dict, Any, List
import pandas as pd
import numpy as np


SAMPLES_DIR = Path("data/samples")
SAMPLES_DIR.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------------------------
# 1. BASELINE TRAINING DATASETS
# ------------------------------------------------------------------------------

def get_or_create_churn_dataset() -> pd.DataFrame:
    """Generates realistic Telecom Customer Churn baseline dataset."""
    csv_path = SAMPLES_DIR / "telecom_churn.csv"
    if csv_path.exists():
        return pd.read_csv(csv_path)

    np.random.seed(42)
    n_samples = 1200
    
    tenure = np.random.randint(1, 72, size=n_samples)
    monthly_charges = np.round(np.random.uniform(20.0, 115.0, size=n_samples), 2)
    total_charges = np.round(tenure * monthly_charges + np.random.normal(0, 15, size=n_samples), 2)
    contract = np.random.choice(["Month-to-month", "One year", "Two year"], size=n_samples, p=[0.55, 0.25, 0.20])
    internet_service = np.random.choice(["Fiber optic", "DSL", "No"], size=n_samples, p=[0.45, 0.35, 0.20])
    tech_support = np.random.choice(["Yes", "No"], size=n_samples, p=[0.35, 0.65])
    paperless_billing = np.random.choice(["Yes", "No"], size=n_samples, p=[0.60, 0.40])
    payment_method = np.random.choice(["Electronic check", "Mailed check", "Bank transfer", "Credit card"], size=n_samples)

    churn_score = (
        - 0.04 * tenure
        + 0.02 * monthly_charges
        + (contract == "Month-to-month") * 1.2
        + (internet_service == "Fiber optic") * 0.8
        - (tech_support == "Yes") * 0.6
        - 1.5
    )
    churn_prob = 1 / (1 + np.exp(-churn_score))
    churn = (np.random.rand(n_samples) < churn_prob).astype(int)

    df = pd.DataFrame({
        "tenure": tenure,
        "monthly_charges": monthly_charges,
        "total_charges": total_charges,
        "contract": contract,
        "internet_service": internet_service,
        "tech_support": tech_support,
        "paperless_billing": paperless_billing,
        "payment_method": payment_method,
        "churn": churn,
    })

    mask_charges = np.random.rand(n_samples) < 0.02
    df.loc[mask_charges, "total_charges"] = np.nan
    mask_support = np.random.rand(n_samples) < 0.015
    df.loc[mask_support, "tech_support"] = np.nan

    df.to_csv(csv_path, index=False)
    return df


def get_or_create_churn_drifted_batch() -> pd.DataFrame:
    """Generates a drifted streaming batch for Telecom Churn (tenure drops, monthly charges surge)."""
    csv_path = SAMPLES_DIR / "telecom_churn_drifted.csv"
    if csv_path.exists():
        return pd.read_csv(csv_path)

    np.random.seed(999)
    n_samples = 500

    # Strong covariate and concept drift: shorter tenure, higher charges
    tenure = np.random.randint(1, 24, size=n_samples) # Drastic drop in tenure
    monthly_charges = np.round(np.random.uniform(70.0, 140.0, size=n_samples), 2) # Jump in charges
    total_charges = np.round(tenure * monthly_charges + np.random.normal(0, 10, size=n_samples), 2)
    contract = np.random.choice(["Month-to-month", "One year", "Two year"], size=n_samples, p=[0.85, 0.10, 0.05])
    internet_service = np.random.choice(["Fiber optic", "DSL", "No"], size=n_samples, p=[0.75, 0.15, 0.10])
    tech_support = np.random.choice(["Yes", "No"], size=n_samples, p=[0.15, 0.85])
    paperless_billing = np.random.choice(["Yes", "No"], size=n_samples, p=[0.80, 0.20])
    payment_method = np.random.choice(["Electronic check", "Mailed check", "Bank transfer", "Credit card"], size=n_samples)

    churn_score = (
        - 0.05 * tenure
        + 0.025 * monthly_charges
        + (contract == "Month-to-month") * 1.5
        + (internet_service == "Fiber optic") * 1.0
        - 1.0
    )
    churn_prob = 1 / (1 + np.exp(-churn_score))
    churn = (np.random.rand(n_samples) < churn_prob).astype(int)

    df = pd.DataFrame({
        "tenure": tenure,
        "monthly_charges": monthly_charges,
        "total_charges": total_charges,
        "contract": contract,
        "internet_service": internet_service,
        "tech_support": tech_support,
        "paperless_billing": paperless_billing,
        "payment_method": payment_method,
        "churn": churn,
    })

    df.to_csv(csv_path, index=False)
    return df


def get_or_create_heart_disease_dataset() -> pd.DataFrame:
    """Generates realistic clinical Heart Disease baseline risk dataset."""
    csv_path = SAMPLES_DIR / "heart_disease.csv"
    if csv_path.exists():
        return pd.read_csv(csv_path)

    np.random.seed(123)
    n_samples = 950

    age = np.random.randint(29, 68, size=n_samples)
    sex = np.random.choice(["Male", "Female"], size=n_samples, p=[0.68, 0.32])
    chest_pain = np.random.choice(["typical_angina", "atypical_angina", "non_anginal", "asymptomatic"], size=n_samples)
    resting_bp = np.random.randint(94, 160, size=n_samples)
    cholesterol = np.random.randint(126, 320, size=n_samples)
    fasting_blood_sugar = np.random.choice(["High", "Normal"], size=n_samples, p=[0.15, 0.85])
    resting_ecg = np.random.choice(["Normal", "ST-T wave abnormality", "Left ventricular hypertrophy"], size=n_samples)
    max_heart_rate = np.random.randint(90, 195, size=n_samples)
    exercise_angina = np.random.choice(["Yes", "No"], size=n_samples, p=[0.33, 0.67])

    risk_score = (
        0.03 * (age - 50)
        + 0.5 * (sex == "Male")
        + 0.01 * (cholesterol - 200)
        - 0.02 * (max_heart_rate - 140)
        + 0.9 * (exercise_angina == "Yes")
        - 0.4
    )
    risk_prob = 1 / (1 + np.exp(-risk_score))
    heart_disease = (np.random.rand(n_samples) < risk_prob).astype(int)

    df = pd.DataFrame({
        "age": age,
        "sex": sex,
        "chest_pain": chest_pain,
        "resting_bp": resting_bp,
        "cholesterol": cholesterol,
        "fasting_blood_sugar": fasting_blood_sugar,
        "resting_ecg": resting_ecg,
        "max_heart_rate": max_heart_rate,
        "exercise_angina": exercise_angina,
        "heart_disease": heart_disease,
    })

    mask_chol = np.random.rand(n_samples) < 0.02
    df.loc[mask_chol, "cholesterol"] = np.nan

    df.to_csv(csv_path, index=False)
    return df


def get_or_create_heart_disease_drifted_batch() -> pd.DataFrame:
    """Generates drifted clinical patient batch (elevated age and cholesterol)."""
    csv_path = SAMPLES_DIR / "heart_disease_drifted.csv"
    if csv_path.exists():
        return pd.read_csv(csv_path)

    np.random.seed(888)
    n_samples = 400

    age = np.random.randint(58, 85, size=n_samples) # Shift to geriatric cohort
    sex = np.random.choice(["Male", "Female"], size=n_samples, p=[0.72, 0.28])
    chest_pain = np.random.choice(["typical_angina", "atypical_angina", "non_anginal", "asymptomatic"], size=n_samples)
    resting_bp = np.random.randint(130, 210, size=n_samples) # Hypertension drift
    cholesterol = np.random.randint(240, 430, size=n_samples) # Severe hyperlipidemia drift
    fasting_blood_sugar = np.random.choice(["High", "Normal"], size=n_samples, p=[0.35, 0.65])
    resting_ecg = np.random.choice(["Normal", "ST-T wave abnormality", "Left ventricular hypertrophy"], size=n_samples)
    max_heart_rate = np.random.randint(65, 145, size=n_samples) # Reduced cardiac reserve
    exercise_angina = np.random.choice(["Yes", "No"], size=n_samples, p=[0.55, 0.45])

    risk_score = (
        0.04 * (age - 50)
        + 0.6 * (sex == "Male")
        + 0.015 * (cholesterol - 200)
        - 0.02 * (max_heart_rate - 140)
        + 1.1 * (exercise_angina == "Yes")
    )
    risk_prob = 1 / (1 + np.exp(-risk_score))
    heart_disease = (np.random.rand(n_samples) < risk_prob).astype(int)

    df = pd.DataFrame({
        "age": age,
        "sex": sex,
        "chest_pain": chest_pain,
        "resting_bp": resting_bp,
        "cholesterol": cholesterol,
        "fasting_blood_sugar": fasting_blood_sugar,
        "resting_ecg": resting_ecg,
        "max_heart_rate": max_heart_rate,
        "exercise_angina": exercise_angina,
        "heart_disease": heart_disease,
    })

    df.to_csv(csv_path, index=False)
    return df


def get_elec2_sample() -> pd.DataFrame:
    """Returns sample of existing ELEC2 baseline dataset."""
    elec2_path = Path("data/raw/elec2.csv")
    if elec2_path.exists():
        df = pd.read_csv(elec2_path)
        return df.head(1500)
    
    np.random.seed(456)
    n = 1500
    return pd.DataFrame({
        "nswprice": np.random.uniform(0.01, 0.08, n),
        "nswdemand": np.random.uniform(0.1, 0.9, n),
        "vicprice": np.random.uniform(0.001, 0.05, n),
        "vicdemand": np.random.uniform(0.05, 0.6, n),
        "transfer": np.random.uniform(0.3, 0.8, n),
        "class": np.random.choice(["UP", "DOWN"], n),
    })


def get_elec2_drifted_batch() -> pd.DataFrame:
    """Returns drifted batch of ELEC2 dataset."""
    elec2_path = Path("data/raw/elec2.csv")
    if elec2_path.exists():
        df = pd.read_csv(elec2_path)
        return df.iloc[2000:3000].reset_index(drop=True)
    
    np.random.seed(777)
    n = 600
    return pd.DataFrame({
        "nswprice": np.random.uniform(0.06, 0.18, n), # Extreme price surge
        "nswdemand": np.random.uniform(0.5, 1.2, n),
        "vicprice": np.random.uniform(0.04, 0.15, n),
        "vicdemand": np.random.uniform(0.4, 0.9, n),
        "transfer": np.random.uniform(0.1, 0.5, n),
        "class": np.random.choice(["UP", "DOWN"], n, p=[0.75, 0.25]),
    })


def list_sample_catalogue() -> List[Dict[str, Any]]:
    """Metadata catalog for instant selection in UI."""
    return [
        {
            "id": "telecom_churn",
            "name": "Telecom Customer Churn (Baseline)",
            "description": "Predict whether a telecom customer will churn based on tenure, contract type, and service usage.",
            "target_column": "churn",
            "task_type": "binary_classification",
            "recommended_model": "random_forest",
            "row_count": 1200,
            "feature_count": 8,
            "tags": ["Baseline", "Customer Analytics"],
            "batch_type": "baseline",
            "drifted_pair_id": "telecom_churn_drifted",
        },
        {
            "id": "telecom_churn_drifted",
            "name": "Telecom Churn [Drifted Streaming Batch]",
            "description": "Subsequent week batch with market shift (tenure plummets, monthly charges spike). Tests AMDA Drift & Adaptation!",
            "target_column": "churn",
            "task_type": "binary_classification",
            "recommended_model": "random_forest",
            "row_count": 500,
            "feature_count": 8,
            "tags": ["Streaming Batch", "Covariate Drift", "Concept Drift"],
            "batch_type": "drifted",
            "baseline_pair_id": "telecom_churn",
        },
        {
            "id": "heart_disease",
            "name": "Clinical Heart Disease Risk (Baseline)",
            "description": "Predict coronary artery disease risk based on patient vitals, ECG, and cholesterol readings.",
            "target_column": "heart_disease",
            "task_type": "binary_classification",
            "recommended_model": "gradient_boosting",
            "row_count": 950,
            "feature_count": 9,
            "tags": ["Baseline", "Healthcare"],
            "batch_type": "baseline",
            "drifted_pair_id": "heart_disease_drifted",
        },
        {
            "id": "heart_disease_drifted",
            "name": "Heart Disease [Drifted Geriatric Cohort]",
            "description": "New clinical batch with severe age and cholesterol distribution shifts. Tests Algorithm 1 adaptation policy!",
            "target_column": "heart_disease",
            "task_type": "binary_classification",
            "recommended_model": "gradient_boosting",
            "row_count": 400,
            "feature_count": 9,
            "tags": ["Streaming Batch", "Population Shift", "Critical Drift"],
            "batch_type": "drifted",
            "baseline_pair_id": "heart_disease",
        },
        {
            "id": "elec2",
            "name": "Australian Electricity Market (ELEC2 Baseline)",
            "description": "Predict electricity price movement (UP / DOWN) on the New South Wales energy spot market.",
            "target_column": "class",
            "task_type": "binary_classification",
            "recommended_model": "gradient_boosting",
            "row_count": 1500,
            "feature_count": 5,
            "tags": ["Baseline", "Energy Benchmark"],
            "batch_type": "baseline",
            "drifted_pair_id": "elec2_drifted",
        },
        {
            "id": "elec2_drifted",
            "name": "ELEC2 [Drifted Peak Demand Window]",
            "description": "Peak summer surge window with extreme demand and transfer price volatility.",
            "target_column": "class",
            "task_type": "binary_classification",
            "recommended_model": "gradient_boosting",
            "row_count": 600,
            "feature_count": 5,
            "tags": ["Streaming Batch", "Energy Spike"],
            "batch_type": "drifted",
            "baseline_pair_id": "elec2",
        },
    ]


def load_sample_dataset(sample_id: str) -> pd.DataFrame:
    """Loads dataframe by sample ID."""
    if sample_id == "telecom_churn":
        return get_or_create_churn_dataset()
    elif sample_id == "telecom_churn_drifted":
        return get_or_create_churn_drifted_batch()
    elif sample_id == "heart_disease":
        return get_or_create_heart_disease_dataset()
    elif sample_id == "heart_disease_drifted":
        return get_or_create_heart_disease_drifted_batch()
    elif sample_id == "elec2":
        return get_elec2_sample()
    elif sample_id == "elec2_drifted":
        return get_elec2_drifted_batch()
    else:
        raise ValueError(f"Unknown sample dataset: {sample_id}")
