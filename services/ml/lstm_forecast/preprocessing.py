"""
services/ml/lstm_forecast/preprocessing.py

Feature engineering and data preparation pipeline for the LSTM forecaster.

Responsibilities
----------------
1. Encode timestamps cyclically (avoids discontinuity at midnight / year-end).
2. Normalise continuous features using per-zone statistics (persisted to disk).
3. Build sliding-window sequences for training.
4. Pad or truncate sequences at inference time to match ``seq_len``.

Cyclical encoding
-----------------
    sin(2π × value / period) and cos(2π × value / period)

This gives the model a smooth, continuous representation of hour-of-day and
day-of-week without injecting the raw integer (which implies false ordinal
relationships: hour 23 ≠ hour 0 + 1 for the model without encoding).

Feature vector layout (7 features, matches LSTMConfig.input_size)
-----------------------------------------------------------------
    0  hour_sin
    1  hour_cos
    2  dow_sin          (day-of-week)
    3  dow_cos
    4  rainfall_mm_norm
    5  traffic_density  (already [0, 1] — no further scaling needed)
    6  incident_count_norm
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from .schemas import LSTMConfig, TimeStep

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[4]
_SCALER_DIR = _REPO_ROOT / "data" / "scalers" / "lstm"

# Normalisation bounds (soft upper caps from domain knowledge)
_RAINFALL_CAP = 150.0     # mm — beyond this, scene is flooded
_INCIDENT_CAP = 50.0      # incidents per interval per zone

INPUT_SIZE = 7            # must match LSTMConfig.input_size default


# ---------------------------------------------------------------------------
# Cyclical encoding
# ---------------------------------------------------------------------------


def _cyclic(value: float, period: float) -> Tuple[float, float]:
    """Return (sin, cos) cyclical encoding of ``value`` within ``period``."""
    angle = 2 * math.pi * value / period
    return math.sin(angle), math.cos(angle)


# ---------------------------------------------------------------------------
# Normalisation (zone-specific stats, persisted as JSON)
# ---------------------------------------------------------------------------


class ZoneScaler:
    """
    Min-max scaler for rainfall_mm and incident_count, persisted per zone.

    These two features are the only ones requiring learned normalisation;
    traffic_density is already bounded [0, 1].

    Attributes
    ----------
    rainfall_max : float
        Maximum rainfall_mm observed in training data for this zone.
    incident_max : float
        Maximum incident_count observed in training data for this zone.
    """

    def __init__(
        self,
        zone_id: str,
        rainfall_max: float = _RAINFALL_CAP,
        incident_max: float = _INCIDENT_CAP,
    ) -> None:
        self.zone_id = zone_id
        self.rainfall_max = max(rainfall_max, 1e-6)   # avoid division by zero
        self.incident_max = max(incident_max, 1e-6)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    @property
    def _path(self) -> Path:
        _SCALER_DIR.mkdir(parents=True, exist_ok=True)
        return _SCALER_DIR / f"{self.zone_id}.json"

    def save(self) -> None:
        with self._path.open("w") as fh:
            json.dump(
                {
                    "zone_id": self.zone_id,
                    "rainfall_max": self.rainfall_max,
                    "incident_max": self.incident_max,
                },
                fh,
                indent=2,
            )

    @classmethod
    def load(cls, zone_id: str) -> "ZoneScaler":
        path = _SCALER_DIR / f"{zone_id}.json"
        if not path.exists():
            # Return defaults — acceptable for inference against unseen zones
            return cls(zone_id)
        with path.open() as fh:
            data = json.load(fh)
        return cls(
            zone_id=data["zone_id"],
            rainfall_max=data["rainfall_max"],
            incident_max=data["incident_max"],
        )

    @classmethod
    def fit(cls, zone_id: str, steps: List[TimeStep]) -> "ZoneScaler":
        """Compute scaler statistics from a list of TimeSteps (training data)."""
        rainfall_max = max(s.rainfall_mm for s in steps)
        incident_max = max(float(s.incident_count) for s in steps)
        return cls(
            zone_id=zone_id,
            rainfall_max=max(rainfall_max, 1.0),
            incident_max=max(incident_max, 1.0),
        )

    # ------------------------------------------------------------------
    # Transformation
    # ------------------------------------------------------------------

    def transform_step(self, step: TimeStep) -> List[float]:
        """Convert one TimeStep into a 7-element feature vector."""
        hour = step.timestamp.hour + step.timestamp.minute / 60.0
        dow = step.timestamp.weekday()    # 0=Monday … 6=Sunday

        h_sin, h_cos = _cyclic(hour, 24.0)
        d_sin, d_cos = _cyclic(dow, 7.0)

        rainfall_norm = min(step.rainfall_mm / self.rainfall_max, 1.0)
        incident_norm = min(step.incident_count / self.incident_max, 1.0)

        return [h_sin, h_cos, d_sin, d_cos, rainfall_norm, step.traffic_density, incident_norm]


# ---------------------------------------------------------------------------
# Sequence construction
# ---------------------------------------------------------------------------


def build_sequences(
    steps: List[TimeStep],
    labels: List[float],
    seq_len: int,
    scaler: ZoneScaler,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Slide a window of length ``seq_len`` over ``steps`` to produce
    (X, y) arrays suitable for DataLoader.

    Parameters
    ----------
    steps  : List[TimeStep]  — full time-series for one zone
    labels : List[float]     — disruption severity targets aligned to steps;
                               each label has 3 values (1h, 3h, 6h) or is a
                               flat float that gets replicated.  Must have the
                               same length as steps.
    seq_len : int
    scaler  : ZoneScaler

    Returns
    -------
    X : np.ndarray  shape [N, seq_len, 7]
    y : np.ndarray  shape [N, 3]
    """
    if len(steps) != len(labels):
        raise ValueError(
            f"steps length ({len(steps)}) != labels length ({len(labels)})"
        )

    features = np.array(
        [scaler.transform_step(s) for s in steps], dtype=np.float32
    )  # [T, 7]

    # Normalise labels to [0, 1] if they are raw counts/scalars
    labels_arr: np.ndarray
    if isinstance(labels[0], (list, tuple)):
        labels_arr = np.array(labels, dtype=np.float32)   # [T, 3]
    else:
        flat = np.clip(np.array(labels, dtype=np.float32), 0.0, 1.0)
        labels_arr = np.stack([flat, flat, flat], axis=-1)  # [T, 3]

    X_list, y_list = [], []
    for i in range(len(steps) - seq_len):
        X_list.append(features[i : i + seq_len])     # [seq_len, 7]
        y_list.append(labels_arr[i + seq_len])        # [3]

    if not X_list:
        raise ValueError(
            f"Not enough steps to build sequences: need > {seq_len}, got {len(steps)}"
        )

    return np.array(X_list, dtype=np.float32), np.array(y_list, dtype=np.float32)


# ---------------------------------------------------------------------------
# Inference-time sequence preparation
# ---------------------------------------------------------------------------


def prepare_inference_tensor(
    steps: List[TimeStep],
    config: LSTMConfig,
    scaler: ZoneScaler,
):
    """
    Convert a variable-length list of TimeSteps into a model-ready tensor.

    • If ``len(steps) > config.seq_len`` → take the most recent ``seq_len`` steps.
    • If ``len(steps) < config.seq_len`` → left-pad with zeros (neutral context).

    Returns
    -------
    torch.Tensor : shape [1, seq_len, input_size]
    int          : actual number of steps used (before padding)
    """
    import torch

    features = np.array(
        [scaler.transform_step(s) for s in steps], dtype=np.float32
    )  # [T, 7]

    seq_len = config.seq_len

    if len(features) >= seq_len:
        window = features[-seq_len:]
        used = seq_len
    else:
        pad_len = seq_len - len(features)
        pad = np.zeros((pad_len, config.input_size), dtype=np.float32)
        window = np.concatenate([pad, features], axis=0)
        used = len(features)

    tensor = torch.tensor(window, dtype=torch.float32).unsqueeze(0)  # [1, seq_len, 7]
    return tensor, used
