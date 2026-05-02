"""
tests/ml/test_lstm_forecast.py

Unit + integration tests for the LSTM forecasting module.
Run:  pytest tests/ml/test_lstm_forecast.py -v
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
import torch

from services.ml.lstm_forecast.model import MultiHorizonLSTM
from services.ml.lstm_forecast.preprocessing import (
    ZoneScaler,
    build_sequences,
    prepare_inference_tensor,
)
from services.ml.lstm_forecast.schemas import LSTMConfig, TimeStep
from services.ml.lstm_forecast.inference import (
    predict_sync,
    register_model,
    invalidate_cache,
)

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

_BASE_TIME = datetime(2024, 6, 1, 8, 0, 0, tzinfo=timezone.utc)


def make_steps(n: int = 30) -> list:
    from datetime import timedelta

    return [
        TimeStep(
            timestamp=_BASE_TIME + timedelta(hours=i),
            rainfall_mm=float(i % 20) * 2.5,
            # abs(sin) keeps traffic_density strictly in [0, 1]
            traffic_density=abs(math.sin(2 * math.pi * i / 24)),
            incident_count=i % 7,
        )
        for i in range(n)
    ]


@pytest.fixture()
def default_config() -> LSTMConfig:
    return LSTMConfig(seq_len=12, hidden_size=32, num_layers=1, dropout=0.0)


@pytest.fixture()
def tiny_model(default_config) -> MultiHorizonLSTM:
    return MultiHorizonLSTM(default_config)


@pytest.fixture()
def scaler() -> ZoneScaler:
    return ZoneScaler("test-zone", rainfall_max=50.0, incident_max=10.0)


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------


class TestTimeStep:
    def test_rainfall_capped_at_200(self):
        step = TimeStep(
            timestamp=_BASE_TIME,
            rainfall_mm=999.0,
            traffic_density=0.5,
            incident_count=3,
        )
        assert step.rainfall_mm == 200.0

    def test_negative_rainfall_rejected(self):
        with pytest.raises(Exception):
            TimeStep(
                timestamp=_BASE_TIME,
                rainfall_mm=-1.0,
                traffic_density=0.5,
                incident_count=0,
            )

    def test_traffic_density_out_of_range_rejected(self):
        with pytest.raises(Exception):
            TimeStep(
                timestamp=_BASE_TIME,
                rainfall_mm=5.0,
                traffic_density=1.5,  # > 1.0
                incident_count=0,
            )


# ---------------------------------------------------------------------------
# Preprocessing tests
# ---------------------------------------------------------------------------


class TestZoneScaler:
    def test_transform_returns_7_features(self, scaler):
        steps = make_steps(1)
        vec = scaler.transform_step(steps[0])
        assert len(vec) == 7

    def test_features_bounded(self, scaler):
        steps = make_steps(50)
        for step in steps:
            vec = scaler.transform_step(step)
            # sin/cos cyclical features ∈ [-1, 1]; normalised features ∈ [0, 1]
            # so the widest valid range is [-1, 1]
            for v in vec:
                assert -1.0 <= v <= 1.0 + 1e-9, f"Feature out of range: {v}"

    def test_fit_from_steps(self):
        steps = make_steps(50)
        scaler = ZoneScaler.fit("fit-test", steps)
        assert scaler.rainfall_max > 0
        assert scaler.incident_max > 0


class TestBuildSequences:
    def test_output_shapes(self, scaler):
        steps = make_steps(50)
        labels = [[0.3, 0.4, 0.5]] * 50
        X, y = build_sequences(steps, labels, seq_len=12, scaler=scaler)
        assert X.shape == (38, 12, 7)   # 50 - 12 = 38 windows
        assert y.shape == (38, 3)

    def test_flat_labels_broadcast(self, scaler):
        steps = make_steps(20)
        flat_labels = [0.5] * 20
        X, y = build_sequences(steps, flat_labels, seq_len=12, scaler=scaler)
        assert y.shape[1] == 3

    def test_too_few_steps_raises(self, scaler):
        steps = make_steps(5)
        labels = [0.5] * 5
        with pytest.raises(ValueError):
            build_sequences(steps, labels, seq_len=12, scaler=scaler)

    def test_length_mismatch_raises(self, scaler):
        steps = make_steps(20)
        labels = [0.5] * 10   # wrong length
        with pytest.raises(ValueError):
            build_sequences(steps, labels, seq_len=12, scaler=scaler)


class TestPrepareInferenceTensor:
    def test_exact_length(self, scaler, default_config):
        steps = make_steps(12)
        tensor, used = prepare_inference_tensor(steps, default_config, scaler)
        assert tensor.shape == (1, 12, 7)
        assert used == 12

    def test_longer_sequence_truncated(self, scaler, default_config):
        steps = make_steps(30)
        tensor, used = prepare_inference_tensor(steps, default_config, scaler)
        assert tensor.shape == (1, 12, 7)
        assert used == 12

    def test_shorter_sequence_padded(self, scaler, default_config):
        steps = make_steps(5)
        tensor, used = prepare_inference_tensor(steps, default_config, scaler)
        assert tensor.shape == (1, 12, 7)
        assert used == 5
        # First 7 rows should be zero (padding)
        assert tensor[0, :7, :].abs().sum().item() == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Model architecture tests
# ---------------------------------------------------------------------------


class TestMultiHorizonLSTM:
    def test_output_shape(self, tiny_model):
        x = torch.randn(4, 12, 7)
        out = tiny_model(x)
        assert out.shape == (4, 3)

    def test_output_in_01(self, tiny_model):
        x = torch.randn(8, 12, 7)
        out = tiny_model(x)
        assert out.min().item() >= 0.0
        assert out.max().item() <= 1.0

    def test_mc_predict_shape(self, tiny_model):
        tiny_model.eval()
        x = torch.randn(2, 12, 7)
        mean, std = tiny_model.mc_predict(x, n_samples=5)
        assert mean.shape == (2, 3)
        assert std.shape == (2, 3)

    def test_std_nonzero_with_dropout(self, default_config):
        """MC-Dropout std should be > 0 when dropout > 0."""
        config = LSTMConfig(seq_len=12, hidden_size=32, num_layers=1, dropout=0.5)
        model = MultiHorizonLSTM(config)
        model.eval()
        x = torch.randn(1, 12, 7)
        _, std = model.mc_predict(x, n_samples=20)
        assert std.mean().item() > 0.0

    def test_save_load_roundtrip(self, tiny_model, tmp_path):
        path = str(tmp_path / "test_model.pt")
        tiny_model.save(path)
        loaded = MultiHorizonLSTM.load(path)
        x = torch.randn(1, 12, 7)
        tiny_model.eval()
        loaded.eval()
        out_orig = tiny_model(x)
        out_load = loaded(x)
        assert torch.allclose(out_orig, out_load, atol=1e-6)


# ---------------------------------------------------------------------------
# Inference (register → predict_sync) tests
# ---------------------------------------------------------------------------


class TestInference:
    def test_predict_sync_returns_forecast_result(self, tiny_model, scaler):
        invalidate_cache("test-zone")
        register_model("test-zone", tiny_model, scaler)
        steps = make_steps(20)
        result = predict_sync("test-zone", steps)
        assert result.zone_id == "test-zone"
        assert set(result.predictions.keys()) == {"1h", "3h", "6h"}

    def test_all_horizons_in_01(self, tiny_model, scaler):
        invalidate_cache("test-zone2")
        register_model("test-zone2", tiny_model, scaler)
        steps = make_steps(20)
        result = predict_sync("test-zone2", steps)
        for pred in result.predictions.values():
            assert 0.0 <= pred.severity_score <= 1.0

    def test_confidence_populated(self, tiny_model, scaler):
        invalidate_cache("test-zone3")
        register_model("test-zone3", tiny_model, scaler)
        steps = make_steps(20)
        result = predict_sync("test-zone3", steps)
        for pred in result.predictions.values():
            assert pred.confidence is not None

    def test_sequence_too_short_raises(self, tiny_model, scaler):
        invalidate_cache("test-zone4")
        register_model("test-zone4", tiny_model, scaler)
        with pytest.raises(ValueError, match="at least 4"):
            predict_sync("test-zone4", make_steps(3))

    def test_dict_sequence_accepted(self, tiny_model, scaler):
        invalidate_cache("test-zone5")
        register_model("test-zone5", tiny_model, scaler)
        steps_dict = [
            {
                "timestamp": _BASE_TIME.isoformat(),
                "rainfall_mm": 10.0,
                "traffic_density": 0.6,
                "incident_count": 2,
            }
            for _ in range(10)
        ]
        result = predict_sync("test-zone5", steps_dict)
        assert result.zone_id == "test-zone5"

    def test_sequence_length_used_correct(self, tiny_model, scaler):
        invalidate_cache("test-zone6")
        register_model("test-zone6", tiny_model, scaler)
        # More steps than seq_len (12) → used should be 12
        result = predict_sync("test-zone6", make_steps(30))
        assert result.sequence_length_used == 12

    def test_unknown_zone_raises(self):
        invalidate_cache("ghost-zone")
        with pytest.raises(FileNotFoundError):
            predict_sync("ghost-zone", make_steps(10))
