"""FCIP Fraud Isolation Forest Anomaly Detection Module.

Implements unsupervised anomaly scoring for transaction outliers.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

from backend.aml.random_forest import FEATURES, NUMERIC, CATEGORICAL

FRAUD_FEATURES = FEATURES
FRAUD_NUMERIC = NUMERIC
FRAUD_CATEGORICAL = CATEGORICAL


class FraudIsolationForest(BaseEstimator, ClassifierMixin):
    """Sigmoid-transformed Isolation Forest score for Fraud Detection.
    
    Provides a scikit-learn compatible interface. The sigmoid scores are not
    calibrated probabilities:
      - predict_proba(X) -> [[1 - score, score], ...] (uncalibrated)
      - predict(X) -> [0 (NORMAL) or 1 (SUSPICIOUS)]
      - decision_function(X) -> raw isolation score
      - predict_risk_scores(X) -> sigmoid-transformed anomaly score
    """

    def __init__(
        self,
        n_estimators: int = 200,
        contamination: float = 0.05,
        max_samples: str | int = "auto",
        random_state: int = 42,
        n_jobs: int = -1,
        calibration_slope: float = 12.0,
    ):
        self.n_estimators = n_estimators
        self.contamination = contamination
        self.max_samples = max_samples
        self.random_state = random_state
        self.n_jobs = n_jobs
        self.calibration_slope = calibration_slope
        self.classes_ = np.array([0, 1])

        # Underlying estimators
        self.preprocessor_ = None
        self.isolation_forest_ = None
        self.feature_names_in_ = np.array(FRAUD_FEATURES)
        self.n_features_in_ = len(FRAUD_FEATURES)

    def _build_preprocessor(self) -> ColumnTransformer:
        num_pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="median", add_indicator=False))
        ])
        cat_pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ])
        return ColumnTransformer([
            ("numeric", num_pipe, FRAUD_NUMERIC),
            ("categorical", cat_pipe, FRAUD_CATEGORICAL),
        ])

    def _prepare_features(self, X: pd.DataFrame) -> pd.DataFrame:
        if not isinstance(X, pd.DataFrame):
            X = pd.DataFrame(X, columns=FRAUD_FEATURES)
        X = X[FRAUD_FEATURES].copy()
        for column in FRAUD_CATEGORICAL:
            values = X[column].astype("string")
            X[column] = values.astype(object).where(values.notna(), np.nan)
        return X

    def fit(self, X: pd.DataFrame, y=None):
        X = self._prepare_features(X)
        self.preprocessor_ = self._build_preprocessor()
        X_trans = self.preprocessor_.fit_transform(X)

        self.isolation_forest_ = IsolationForest(
            n_estimators=self.n_estimators,
            contamination=self.contamination,
            max_samples=self.max_samples,
            random_state=self.random_state,
            n_jobs=self.n_jobs,
        )
        self.isolation_forest_.fit(X_trans)
        return self

    def decision_function(self, X: pd.DataFrame) -> np.ndarray:
        """Returns raw isolation forest decision score (higher = normal, lower = anomaly)."""
        X = self._prepare_features(X)
        X_trans = self.preprocessor_.transform(X)
        return self.isolation_forest_.decision_function(X_trans)

    def predict_risk_scores(self, X: pd.DataFrame) -> np.ndarray:
        """Maps isolation decision scores to a bounded [0.0, 1.0] ranking score.
        
        The logistic sigmoid is a monotonic transformation, not probability
        calibration. A decision score of 0.0 maps to 0.50.
        """
        raw = self.decision_function(X)
        scores = 1.0 / (1.0 + np.exp(self.calibration_slope * raw))
        return np.clip(scores, 0.0001, 0.9999)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        """Returns uncalibrated score pairs [[1 - score, score], ...]."""
        risk = self.predict_risk_scores(X)
        return np.column_stack([1.0 - risk, risk])

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        """Returns binary predictions: 0 for NORMAL, 1 for SUSPICIOUS."""
        risk = self.predict_risk_scores(X)
        return (risk >= 0.50).astype(int)
