import os
import numpy as np
import joblib
from pathlib import Path
from sklearn.ensemble import RandomForestClassifier
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from typing import List, Optional

from .schemas import SeverityFeatureRequest, SeverityPrediction, SeverityLabel

_REPO_ROOT = Path(__file__).resolve().parents[3]
_MODEL_DIR = _REPO_ROOT / "data" / "models" / "severity"
_MODEL_PATH = _MODEL_DIR / "rf_classifier.joblib"

class IncidentSeverityClassifier:
    """
    A scikit-learn RandomForestClassifier wrapper for incident severity prediction.
    Features: incident_type, weather_condition, location_risk_score, time_of_day (cyclical), photo_embedding
    """
    def __init__(self, embedding_dim: int = 512):
        self.embedding_dim = embedding_dim
        self.is_fitted = False
        
        # We use a scikit-learn Pipeline to cleanly encapsulate preprocessing
        self.pipeline = Pipeline([
            ('classifier', RandomForestClassifier(n_estimators=100, max_depth=10, random_state=42))
        ])
        
        # Preprocessor for mixed data types
        # Column 0: incident_type (categorical)
        # Column 1: weather_condition (categorical)
        # Columns 2 to end: numerical (location_risk_score, time_sin, time_cos, embedding)
        self.preprocessor = ColumnTransformer(
            transformers=[
                ('cat', OneHotEncoder(handle_unknown='ignore'), [0, 1]),
                ('num', StandardScaler(), slice(2, 5 + self.embedding_dim))
            ],
            remainder='passthrough'
        )

    def _extract_features(self, req: SeverityFeatureRequest) -> np.ndarray:
        """Transforms a request into a raw 1D feature array for the preprocessor."""
        # Cyclical encoding for time of day to capture midnight rollover
        time_sin = np.sin(2 * np.pi * req.time_of_day / 24.0)
        time_cos = np.cos(2 * np.pi * req.time_of_day / 24.0)
        
        embedding = req.photo_embedding
        if not embedding or len(embedding) != self.embedding_dim:
            embedding = [0.0] * self.embedding_dim
            
        features = [
            req.incident_type.value,
            req.weather_condition.value,
            req.location_risk_score,
            time_sin,
            time_cos,
            *embedding
        ]
        return np.array([features], dtype=object)

    def fit(self, X_requests: List[SeverityFeatureRequest], y_labels: List[SeverityLabel]) -> None:
        """Trains the Random Forest and saves it to disk."""
        X_raw = np.vstack([self._extract_features(req) for req in X_requests])
        y_raw = np.array([label.value for label in y_labels])
        
        # Fit preprocessor
        X_processed = self.preprocessor.fit_transform(X_raw)
        
        # Fit classifier
        self.pipeline.fit(X_processed, y_raw)
        self.is_fitted = True
        
        # Persist model
        os.makedirs(_MODEL_DIR, exist_ok=True)
        joblib.dump({'pipeline': self.pipeline, 'preprocessor': self.preprocessor}, _MODEL_PATH)

    def load(self) -> bool:
        """Loads a pre-trained model from disk if it exists."""
        if _MODEL_PATH.exists():
            saved = joblib.load(_MODEL_PATH)
            self.pipeline = saved['pipeline']
            self.preprocessor = saved['preprocessor']
            self.is_fitted = True
            return True
        return False

    def predict(self, req: SeverityFeatureRequest) -> SeverityPrediction:
        """Predicts the severity label and confidence score for a new incident."""
        if not self.is_fitted:
            if not self.load():
                # Fallback if no model is trained yet
                return SeverityPrediction(label=SeverityLabel.MEDIUM, confidence=0.5)
                
        X_raw = self._extract_features(req)
        try:
            X_processed = self.preprocessor.transform(X_raw)
        except Exception:
            return SeverityPrediction(label=SeverityLabel.MEDIUM, confidence=0.5)
            
        probas = self.pipeline.predict_proba(X_processed)[0]
        classes = self.pipeline.classes_
        
        max_idx = np.argmax(probas)
        predicted_class = classes[max_idx]
        confidence = probas[max_idx]
        
        return SeverityPrediction(
            label=SeverityLabel(predicted_class),
            confidence=float(confidence)
        )
