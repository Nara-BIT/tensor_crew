"""
services/ml/lstm_forecast/inference.py

Inference engine for the LSTM disruption-severity forecaster.

Public surface
--------------
    predict(zone_id, sequence)                → ForecastResult (async)
    predict_sync(zone_id, sequence)           → ForecastResult (sync wrapper)
    load_model(zone_id)                       → loads/caches model checkpoint
    register_model(zone_id, model, scaler)    → registers a freshly trained model

Design
------
• One checkpoint per zone stored under ``data/models/lstm/<zone_id>.pt``.
• A shared fallback model (``zone_id = "default"``) is used when a
  zone-specific checkpoint is missing.
• Checkpoints are cached in ``_MODEL_REGISTRY`` (process-level dict); a
  background refresh can call ``invalidate_cache(zone_id)`` after retraining.
• MC-Dropout is used to produce confidence estimates (std of 30 passes).
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Dict, Optional, Tuple

import torch

from .model import MultiHorizonLSTM
from .preprocessing import ZoneScaler, prepare_inference_tensor
from .schemas import ForecastRequest, ForecastResult, HorizonPrediction, LSTMConfig, TimeStep

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[4]
_MODEL_DIR = _REPO_ROOT / "data" / "models" / "lstm"
_DEFAULT_MODEL_PATH = _MODEL_DIR / "default.pt"

# ---------------------------------------------------------------------------
# In-process model registry
# ---------------------------------------------------------------------------

# zone_id → (MultiHorizonLSTM, ZoneScaler)
_MODEL_REGISTRY: Dict[str, Tuple[MultiHorizonLSTM, ZoneScaler]] = {}


# ---------------------------------------------------------------------------
# Registry management
# ---------------------------------------------------------------------------


def register_model(
    zone_id: str,
    model: MultiHorizonLSTM,
    scaler: ZoneScaler,
) -> None:
    """
    Register an already-loaded model + scaler in the process cache.

    Called by the training script after a successful training run, or by
    FastAPI startup to pre-warm hot zones.
    """
    _MODEL_REGISTRY[zone_id] = (model, scaler)
    logger.info("Registered LSTM model for zone '%s'", zone_id)


def invalidate_cache(zone_id: Optional[str] = None) -> None:
    """
    Evict one or all entries from the in-process model registry.

    Parameters
    ----------
    zone_id : str | None
        If None, clears ALL cached models (useful after a global retrain).
    """
    if zone_id is None:
        _MODEL_REGISTRY.clear()
        logger.info("All LSTM model caches cleared.")
    elif zone_id in _MODEL_REGISTRY:
        del _MODEL_REGISTRY[zone_id]
        logger.info("LSTM model cache cleared for zone '%s'", zone_id)


def load_model(zone_id: str) -> Tuple[MultiHorizonLSTM, ZoneScaler]:
    """
    Load a model for ``zone_id`` from disk (zone-specific → default fallback).

    The result is stored in ``_MODEL_REGISTRY`` for subsequent calls.

    Raises
    ------
    FileNotFoundError
        If neither a zone-specific nor a default checkpoint exists.
    """
    if zone_id in _MODEL_REGISTRY:
        return _MODEL_REGISTRY[zone_id]

    zone_path = _MODEL_DIR / f"{zone_id}.pt"

    if zone_path.exists():
        checkpoint_path = zone_path
        logger.info("Loading zone-specific model from %s", checkpoint_path)
    elif _DEFAULT_MODEL_PATH.exists():
        checkpoint_path = _DEFAULT_MODEL_PATH
        logger.warning(
            "No checkpoint for zone '%s'; falling back to default model.", zone_id
        )
    else:
        raise FileNotFoundError(
            f"No LSTM checkpoint found for zone '{zone_id}' and no default model at "
            f"{_DEFAULT_MODEL_PATH}. Run the training script first:\n"
            f"  python data/notebooks/lstm_training.py"
        )

    model = MultiHorizonLSTM.load(str(checkpoint_path))
    scaler = ZoneScaler.load(zone_id)
    _MODEL_REGISTRY[zone_id] = (model, scaler)
    return model, scaler


# ---------------------------------------------------------------------------
# Core inference logic (CPU-bound, runs in thread pool)
# ---------------------------------------------------------------------------


def _run_inference(
    zone_id: str,
    sequence: list,
) -> ForecastResult:
    """
    Synchronous inference.  Off-loaded to a thread pool by ``predict()``.
    """
    model, scaler = load_model(zone_id)
    config: LSTMConfig = model.config

    tensor, used_steps = prepare_inference_tensor(sequence, config, scaler)

    # MC-Dropout for mean + confidence
    with torch.no_grad():
        mean, std = model.mc_predict(tensor, n_samples=30)

    mean_np = mean.squeeze(0).cpu().numpy()   # [num_horizons]
    std_np = std.squeeze(0).cpu().numpy()     # [num_horizons]

    horizon_keys = ["1h", "3h", "6h"]
    predictions: Dict[str, HorizonPrediction] = {}
    for i, (hours, key) in enumerate(zip(config.output_horizons, horizon_keys)):
        score = float(mean_np[i])
        confidence = float(max(0.0, 1.0 - std_np[i] * 2))   # higher std → lower confidence
        predictions[key] = HorizonPrediction.from_score(
            horizon_hours=hours,
            score=score,
            confidence=confidence,
        )

    return ForecastResult(
        zone_id=zone_id,
        predictions=predictions,
        model_version=config.model_version,
        sequence_length_used=used_steps,
    )


# ---------------------------------------------------------------------------
# Public async API
# ---------------------------------------------------------------------------


async def predict(
    zone_id: str,
    sequence: list,  # List[TimeStep] or List[dict] — both accepted
) -> ForecastResult:
    """
    Predict disruption severity for the next 1h / 3h / 6h windows.

    This is the primary function exposed to FastAPI routers.

    Parameters
    ----------
    zone_id : str
        Unique identifier of the traffic / drain zone (matches a checkpoint
        file in ``data/models/lstm/<zone_id>.pt``).
    sequence : list
        Either a list of ``TimeStep`` objects (preferred) or raw dicts that
        can be coerced into ``TimeStep``.  Minimum 4 items; model was
        trained on 24-step sequences.

    Returns
    -------
    ForecastResult
        Severity scores for 1h, 3h, 6h with MC-Dropout confidence values.

    Raises
    ------
    FileNotFoundError
        When no trained model exists for the zone or as a default fallback.
    ValueError
        When ``sequence`` has fewer than 4 items after coercion.
    """
    # Coerce dicts to TimeStep
    coerced: list = []
    for item in sequence:
        if isinstance(item, TimeStep):
            coerced.append(item)
        elif isinstance(item, dict):
            coerced.append(TimeStep(**item))
        else:
            raise TypeError(f"Unsupported sequence item type: {type(item)}")

    if len(coerced) < 4:
        raise ValueError(
            f"Sequence must have at least 4 time-steps; received {len(coerced)}."
        )

    result: ForecastResult = await asyncio.to_thread(_run_inference, zone_id, coerced)
    return result


def predict_sync(zone_id: str, sequence: list) -> ForecastResult:
    """Synchronous wrapper around ``predict()`` for notebooks and CLI scripts."""
    return asyncio.run(predict(zone_id, sequence))
