"""Model Prediction and Inference Service."""

from __future__ import annotations
from typing import Any, Optional, Dict, Tuple
import numpy as np
import pandas as pd


class ModelPredictor:
    """Inference wrapper handling both raw DataFrames (via pipeline) and transformed arrays."""

    def __init__(self, model: Any, preprocessor: Optional[Any] = None, label_encoder: Optional[Any] = None):
        self.model = model
        self.preprocessor = preprocessor
        self.label_encoder = label_encoder

    def predict(self, X: Any) -> np.ndarray:
        """Generates class predictions."""
        X_features = self._prepare_features(X)
        pred = self.model.predict(X_features)
        return pred

    def predict_proba(self, X: Any) -> Optional[np.ndarray]:
        """Generates class probabilities if supported by the model."""
        X_features = self._prepare_features(X)
        if hasattr(self.model, "predict_proba"):
            return self.model.predict_proba(X_features)
        elif hasattr(self.model, "decision_function"):
            df_vals = self.model.decision_function(X_features)
            # Sigmoid mapping for binary decision function
            proba_pos = 1.0 / (1.0 + np.exp(-df_vals))
            return np.column_stack([1.0 - proba_pos, proba_pos])
        return None

    def predict_with_confidence(self, X: Any) -> Tuple[np.ndarray, Optional[np.ndarray]]:
        """Returns predictions along with confidence (highest class probability)."""
        preds = self.predict(X)
        probas = self.predict_proba(X)
        if probas is not None:
            confidence = np.max(probas, axis=1)
        else:
            confidence = None
        return preds, confidence

    def _prepare_features(self, X: Any) -> np.ndarray:
        if isinstance(X, pd.DataFrame):
            if self.preprocessor is not None:
                return self.preprocessor.transform(X)
            return X.to_numpy()
        return np.asarray(X)
