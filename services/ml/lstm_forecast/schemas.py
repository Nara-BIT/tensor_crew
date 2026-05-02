"""
services/ml/lstm_forecast/schemas.py

Pydantic v2 schemas for the LSTM disruption-severity forecaster.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


# ---------------------------------------------------------------------------
# Feature vector (one time-step)
# ---------------------------------------------------------------------------


class TimeStep(BaseModel):
    """
    A single observation in the input sequence.

    ``timestamp`` is used only for cyclical time-encoding; it is NOT fed
    raw into the model (avoids non-stationarity from wall-clock values).
    """

    timestamp: datetime = Field(..., description="UTC wall-clock time of this reading")
    rainfall_mm: float = Field(..., ge=0.0, description="Rainfall in mm over the observation interval")
    traffic_density: float = Field(..., ge=0.0, le=1.0, description="Normalised traffic density [0, 1]")
    incident_count: int = Field(..., ge=0, description="Number of reported incidents in this interval")

    @model_validator(mode="after")
    def clamp_rainfall(self) -> "TimeStep":
        # Soft cap at 200 mm/hr (extreme cloudburst) — values above this
        # are physically implausible and would skew the model.
        if self.rainfall_mm > 200.0:
            self.rainfall_mm = 200.0
        return self


# ---------------------------------------------------------------------------
# Inference request / response
# ---------------------------------------------------------------------------


class ForecastRequest(BaseModel):
    """Input payload for the predict() function / FastAPI endpoint."""

    zone_id: str = Field(..., description="Unique identifier of the traffic / drain zone")
    sequence: List[TimeStep] = Field(
        ...,
        min_length=4,
        description=(
            "Ordered time-series of observations (oldest → newest). "
            "Minimum 4 steps; model was trained on 24-step sequences. "
            "Shorter sequences are left-padded with zeros."
        ),
    )


class HorizonPrediction(BaseModel):
    """Disruption severity prediction for a single look-ahead window."""

    horizon_hours: int = Field(..., description="Look-ahead window in hours")
    severity_score: float = Field(..., ge=0.0, le=1.0, description="Predicted disruption severity [0, 1]")
    confidence: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Model confidence (MC-Dropout estimate). None when not available.",
    )
    label: str = Field(..., description="Human-readable severity bucket")

    @classmethod
    def from_score(
        cls, horizon_hours: int, score: float, confidence: Optional[float] = None
    ) -> "HorizonPrediction":
        if score >= 0.80:
            label = "critical"
        elif score >= 0.60:
            label = "high"
        elif score >= 0.35:
            label = "medium"
        else:
            label = "low"
        return cls(
            horizon_hours=horizon_hours,
            severity_score=round(float(score), 4),
            confidence=round(float(confidence), 4) if confidence is not None else None,
            label=label,
        )


class ForecastResult(BaseModel):
    """Full inference output for one zone."""

    zone_id: str
    predictions: Dict[str, HorizonPrediction] = Field(
        description="Keys are '1h', '3h', '6h'. Values are HorizonPrediction objects."
    )
    model_version: str = Field(default="1.0.0")
    sequence_length_used: int = Field(description="Number of time-steps actually fed to the model")


# ---------------------------------------------------------------------------
# Model hyper-parameters (used in both training and inference loading)
# ---------------------------------------------------------------------------


class LSTMConfig(BaseModel):
    """Hyper-parameters that define the LSTM architecture."""

    input_size: int = Field(
        default=7,
        description=(
            "Number of input features per time-step: "
            "hour_sin, hour_cos, day_sin, day_cos, rainfall_mm_norm, "
            "traffic_density, incident_count_norm."
        ),
    )
    hidden_size: int = Field(default=128, description="LSTM hidden state dimension")
    num_layers: int = Field(default=2, description="Number of stacked LSTM layers")
    dropout: float = Field(default=0.3, ge=0.0, le=1.0, description="Dropout between LSTM layers")
    output_horizons: List[int] = Field(
        default=[1, 3, 6], description="Prediction horizons in hours"
    )
    seq_len: int = Field(default=24, description="Training sequence length (time-steps)")
    model_version: str = Field(default="1.0.0")
