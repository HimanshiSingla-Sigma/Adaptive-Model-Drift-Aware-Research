"""Leakage-Safe Preprocessing Pipeline, Feature Engineering, and Split Strategy."""

from __future__ import annotations
from typing import Tuple, List, Dict, Any, Optional
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler, FunctionTransformer, LabelEncoder
from sklearn.feature_selection import mutual_info_classif
from sklearn.decomposition import PCA
from sklearn.pipeline import Pipeline
import joblib


def split_dataset(
    df: pd.DataFrame,
    target_column: str,
    train_ratio: float = 0.60,
    val_ratio: float = 0.20,
    test_ratio: float = 0.20,
    stratify: bool = True,
    shuffle: bool = True,
    random_state: int = 42,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, np.ndarray, np.ndarray, np.ndarray, LabelEncoder]:
    """Splits dataset strictly into Train, Validation, and Test sets without data leakage."""
    X = df.drop(columns=[target_column]).copy()
    y_raw = df[target_column].copy()

    label_encoder = LabelEncoder()
    y = label_encoder.fit_transform(y_raw)

    temp_ratio = val_ratio + test_ratio
    stratify_first = y if (stratify and shuffle) else None

    X_train, X_temp, y_train, y_temp = train_test_split(
        X,
        y,
        test_size=temp_ratio,
        shuffle=shuffle,
        stratify=stratify_first,
        random_state=random_state,
    )

    test_relative_ratio = test_ratio / temp_ratio
    stratify_second = y_temp if (stratify and shuffle) else None

    X_val, X_test, y_val, y_test = train_test_split(
        X_temp,
        y_temp,
        test_size=test_relative_ratio,
        shuffle=shuffle,
        stratify=stratify_second,
        random_state=random_state,
    )

    return X_train, X_val, X_test, y_train, y_val, y_test, label_encoder


def create_elec2_feature_pipeline(data: pd.DataFrame) -> pd.DataFrame:
    """Domain-independent conservative feature engineering for ELEC2 stream.

    Deterministic function of input columns; strictly does not consume target y.
    """
    out = data.copy()
    eps = 1e-6

    # Difference features
    if {"nswprice", "vicprice"}.issubset(out.columns):
        out["price_difference_nsw_vic"] = out["nswprice"] - out["vicprice"]
        out["price_ratio_nsw_vic"] = (out["nswprice"] + eps) / (out["vicprice"] + eps)

    if {"nswdemand", "vicdemand"}.issubset(out.columns):
        out["demand_difference_nsw_vic"] = out["nswdemand"] - out["vicdemand"]
        out["demand_ratio_nsw_vic"] = (out["nswdemand"] + eps) / (out["vicdemand"] + eps)

    if "transfer" in out.columns:
        out["absolute_transfer"] = out["transfer"].abs()

    # Cyclical encodings
    if "day" in out.columns:
        out["day_sin"] = np.sin(2 * np.pi * out["day"] / 7.0)
        out["day_cos"] = np.cos(2 * np.pi * out["day"] / 7.0)

    if "period" in out.columns:
        out["period_sin"] = np.sin(2 * np.pi * out["period"] / 48.0)
        out["period_cos"] = np.cos(2 * np.pi * out["period"] / 48.0)

    return out


class LeakageSafePreprocessor:
    """Fitted preprocessing pipeline enforcing zero data leakage from validation or test data."""

    def __init__(
        self,
        imputer_strategy: str = "median",
        apply_feature_engineering: bool = True,
        k_features: Optional[int] = 14,
        pca_components: Optional[int] = 9,
        random_state: int = 42,
    ):
        self.imputer_strategy = imputer_strategy
        self.apply_feature_engineering = apply_feature_engineering
        self.k_features = k_features
        self.pca_components = pca_components
        self.random_state = random_state

        self.imputer = SimpleImputer(strategy=self.imputer_strategy)
        self.scaler = StandardScaler()
        self.pca: Optional[PCA] = None
        self.selected_feature_names: List[str] = []
        self.engineered_feature_names: List[str] = []
        self.input_feature_names: List[str] = []
        self.is_fitted = False

    def fit(self, X_train: pd.DataFrame, y_train: Optional[np.ndarray] = None) -> LeakageSafePreprocessor:
        """Fits all transformers strictly on the training partition."""
        self.input_feature_names = list(X_train.columns)

        # 1. Feature Engineering
        if self.apply_feature_engineering:
            X_fe = create_elec2_feature_pipeline(X_train)
        else:
            X_fe = X_train.copy()
        self.engineered_feature_names = list(X_fe.columns)

        # 2. Imputation
        X_imp = self.imputer.fit_transform(X_fe)

        # 3. Supervised Feature Selection (Mutual Information if y provided, else all)
        if y_train is not None and self.k_features is not None and self.k_features < len(self.engineered_feature_names):
            mi_scores = mutual_info_classif(X_imp, y_train, random_state=self.random_state)
            top_indices = np.argsort(mi_scores)[::-1][: self.k_features]
            self.selected_feature_names = [self.engineered_feature_names[i] for i in top_indices]
            selected_indices = top_indices
        else:
            self.selected_feature_names = list(self.engineered_feature_names)
            selected_indices = np.arange(len(self.engineered_feature_names))

        X_sel = X_imp[:, selected_indices]

        # 4. Standard Scaling
        X_scaled = self.scaler.fit_transform(X_sel)

        # 5. Dimensionality Reduction (PCA)
        if self.pca_components is not None and self.pca_components < X_scaled.shape[1]:
            self.pca = PCA(n_components=self.pca_components, random_state=self.random_state)
            self.pca.fit(X_scaled)
        else:
            self.pca = None

        self.is_fitted = True
        return self

    def transform(self, X: pd.DataFrame) -> np.ndarray:
        """Transforms new data using solely the frozen training statistics."""
        if not self.is_fitted:
            raise RuntimeError("Preprocessor must be fitted before transforming data.")

        # 1. Feature Engineering
        if self.apply_feature_engineering:
            X_fe = create_elec2_feature_pipeline(X)
        else:
            X_fe = X.copy()

        # 2. Imputation
        X_imp = self.imputer.transform(X_fe)

        # 3. Feature Selection
        feature_to_idx = {name: i for i, name in enumerate(self.engineered_feature_names)}
        selected_indices = [feature_to_idx[name] for name in self.selected_feature_names]
        X_sel = X_imp[:, selected_indices]

        # 4. Standard Scaling
        X_scaled = self.scaler.transform(X_sel)

        # 5. Dimensionality Reduction (PCA)
        if self.pca is not None:
            return self.pca.transform(X_scaled)

        return X_scaled

    def fit_transform(self, X_train: pd.DataFrame, y_train: Optional[np.ndarray] = None) -> np.ndarray:
        return self.fit(X_train, y_train).transform(X_train)

    def save(self, filepath: str) -> None:
        """Saves fitted preprocessor to joblib artifact."""
        joblib.dump(self, filepath)

    @classmethod
    def load(cls, filepath: str) -> LeakageSafePreprocessor:
        """Loads fitted preprocessor from joblib artifact."""
        return joblib.load(filepath)
