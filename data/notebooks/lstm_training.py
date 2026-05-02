#!/usr/bin/env python
"""
data/notebooks/lstm_training.py

LSTM Disruption-Severity Forecaster — Training Script
======================================================

Run from the repo root:
    python data/notebooks/lstm_training.py [--zones TZ-001 TZ-002] [--epochs 50]

What it does
------------
1.  Generates (or loads from CSV) a synthetic time-series for each zone.
2.  Fits ZoneScaler on training split, saves scaler JSON.
3.  Builds sliding-window (X, y) sequences.
4.  Trains MultiHorizonLSTM with:
    • Adam optimiser + cosine-annealing LR scheduler
    • Gradient clipping (norm=1.0) for LSTM stability
    • Early stopping (patience=10 epochs, monitored on val loss)
    • MSE loss averaged across all three horizon heads
5.  Saves best checkpoint to data/models/lstm/<zone_id>.pt.
6.  Prints final train/val metrics and a per-horizon breakdown.

Synthetic data model
--------------------
Each zone gets T=2000 hourly readings.  Severity is defined as:

    severity = clip(
        0.4 * rainfall_norm + 0.35 * traffic_density + 0.25 * incident_norm,
        0, 1
    )

Three horizon labels:
    y_1h = severity at t+1
    y_3h = mean(severity[t+1 : t+4])
    y_6h = mean(severity[t+1 : t+7])

Real data mode
--------------
Pass ``--data-dir data/seed/lstm_csvs/`` containing files named
``<zone_id>.csv`` with columns:
    timestamp,rainfall_mm,traffic_density,incident_count,severity_1h,severity_3h,severity_6h
"""

from __future__ import annotations

import argparse
import logging
import math
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

# ── ensure repo root is on sys.path ──────────────────────────────────────────
_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset, random_split

from services.ml.lstm_forecast.model import MultiHorizonLSTM
from services.ml.lstm_forecast.preprocessing import ZoneScaler, build_sequences
from services.ml.lstm_forecast.schemas import LSTMConfig, TimeStep

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("lstm_training")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_MODEL_DIR = _REPO_ROOT / "data" / "models" / "lstm"
_MODEL_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Reproducibility
# ---------------------------------------------------------------------------


def seed_everything(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


# ---------------------------------------------------------------------------
# Synthetic data generator
# ---------------------------------------------------------------------------


def generate_zone_series(
    zone_id: str,
    n_steps: int = 2000,
    start: Optional[datetime] = None,
) -> Tuple[List[TimeStep], List[List[float]]]:
    """
    Generate a realistic synthetic hourly time-series for a single zone.

    Returns
    -------
    steps  : List[TimeStep]        length = n_steps
    labels : List[List[float]]     shape  = [n_steps, 3]  (1h, 3h, 6h severities)
    """
    rng = np.random.default_rng(abs(hash(zone_id)) % (2**31))
    start = start or datetime(2024, 1, 1, tzinfo=timezone.utc)

    # -- Base signals ---------------------------------------------------------
    hours = np.arange(n_steps, dtype=float)

    # Rainfall: Poisson bursts (monsoon-like)
    rainfall_mm = rng.poisson(lam=2.0, size=n_steps).astype(float)
    # Add 5 heavy-rain events
    for _ in range(5):
        onset = rng.integers(0, n_steps - 12)
        duration = rng.integers(4, 13)
        rainfall_mm[onset : onset + duration] += rng.uniform(30, 80, size=duration)
    rainfall_mm = np.clip(rainfall_mm, 0, 150)

    # Traffic density: sinusoidal peaks at rush hours + noise
    hour_of_day = hours % 24
    traffic_base = (
        0.4 * np.sin(2 * math.pi * (hour_of_day - 8) / 24) ** 2   # morning peak
        + 0.35 * np.sin(2 * math.pi * (hour_of_day - 17) / 24) ** 2  # evening peak
        + 0.15
    )
    traffic_density = np.clip(
        traffic_base + rng.normal(0, 0.05, n_steps), 0.0, 1.0
    )

    # Incident count: correlated with rain + traffic
    incident_base = 0.5 * (rainfall_mm / 150) + 0.5 * traffic_density
    incident_count = rng.poisson(lam=incident_base * 8).astype(int)
    incident_count = np.clip(incident_count, 0, 50)

    # -- Severity (ground truth) -----------------------------------------------
    severity_raw = (
        0.40 * np.clip(rainfall_mm / 150, 0, 1)
        + 0.35 * traffic_density
        + 0.25 * np.clip(incident_count / 50, 0, 1)
    )
    severity = np.clip(severity_raw, 0.0, 1.0).astype(np.float32)

    # -- Build labels for 3 horizons -------------------------------------------
    def horizon_label(offset_start: int, offset_end: int) -> np.ndarray:
        """Mean severity over [t+offset_start .. t+offset_end) clipped to valid range."""
        padded = np.pad(severity, (0, offset_end), mode="edge")
        out = np.array(
            [padded[i + offset_start : i + offset_end].mean() for i in range(n_steps)],
            dtype=np.float32,
        )
        return np.clip(out, 0.0, 1.0)

    y_1h = horizon_label(1, 2)      # t+1
    y_3h = horizon_label(1, 4)      # mean of t+1 … t+3
    y_6h = horizon_label(1, 7)      # mean of t+1 … t+6

    labels: List[List[float]] = [
        [float(y_1h[i]), float(y_3h[i]), float(y_6h[i])] for i in range(n_steps)
    ]

    # -- Build TimeStep list ---------------------------------------------------
    steps: List[TimeStep] = [
        TimeStep(
            timestamp=start + timedelta(hours=int(i)),
            rainfall_mm=float(rainfall_mm[i]),
            traffic_density=float(traffic_density[i]),
            incident_count=int(incident_count[i]),
        )
        for i in range(n_steps)
    ]

    return steps, labels


# ---------------------------------------------------------------------------
# Dataset helpers
# ---------------------------------------------------------------------------


def make_dataloaders(
    X: np.ndarray,
    y: np.ndarray,
    val_fraction: float = 0.15,
    batch_size: int = 64,
) -> Tuple[DataLoader, DataLoader]:
    X_t = torch.tensor(X, dtype=torch.float32)
    y_t = torch.tensor(y, dtype=torch.float32)
    dataset = TensorDataset(X_t, y_t)
    val_size = int(len(dataset) * val_fraction)
    train_size = len(dataset) - val_size
    train_ds, val_ds = random_split(
        dataset, [train_size, val_size], generator=torch.Generator().manual_seed(42)
    )
    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size * 2, shuffle=False)
    return train_loader, val_loader


# ---------------------------------------------------------------------------
# Early stopping
# ---------------------------------------------------------------------------


class EarlyStopping:
    def __init__(self, patience: int = 10, min_delta: float = 1e-5) -> None:
        self.patience = patience
        self.min_delta = min_delta
        self.best_loss = float("inf")
        self.counter = 0
        self.best_state: Optional[Dict] = None

    def __call__(self, val_loss: float, model: nn.Module) -> bool:
        """Returns True if training should stop."""
        if val_loss < self.best_loss - self.min_delta:
            self.best_loss = val_loss
            self.counter = 0
            self.best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            self.counter += 1
        return self.counter >= self.patience

    def restore_best(self, model: nn.Module) -> None:
        if self.best_state is not None:
            model.load_state_dict(self.best_state)


# ---------------------------------------------------------------------------
# Training loop
# ---------------------------------------------------------------------------


def train_zone(
    zone_id: str,
    steps: List[TimeStep],
    labels: List[List[float]],
    config: LSTMConfig,
    epochs: int = 50,
    lr: float = 1e-3,
    batch_size: int = 64,
    device: Optional[torch.device] = None,
) -> MultiHorizonLSTM:
    """
    Full training pipeline for a single zone.

    Returns the best model (restored from early-stopping checkpoint).
    """
    device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info("Training zone=%s  device=%s  epochs=%d", zone_id, device, epochs)

    # ── Preprocessing ─────────────────────────────────────────────────────
    scaler = ZoneScaler.fit(zone_id, steps)
    scaler.save()

    X, y = build_sequences(steps, labels, config.seq_len, scaler)
    logger.info("  Sequences: X=%s  y=%s", X.shape, y.shape)

    train_loader, val_loader = make_dataloaders(X, y, batch_size=batch_size)

    # ── Model + optimiser ─────────────────────────────────────────────────
    model = MultiHorizonLSTM(config).to(device)
    optimiser = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=1e-5)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimiser, T_max=epochs, eta_min=lr * 0.01
    )
    criterion = nn.MSELoss()
    early_stop = EarlyStopping(patience=10)

    best_val_loss = float("inf")
    history: List[Dict[str, float]] = []

    # ── Epoch loop ────────────────────────────────────────────────────────
    for epoch in range(1, epochs + 1):
        # -- Train --
        model.train()
        train_losses: List[float] = []
        for X_batch, y_batch in train_loader:
            X_batch = X_batch.to(device)
            y_batch = y_batch.to(device)
            optimiser.zero_grad()
            preds = model(X_batch)            # [batch, 3]
            loss = criterion(preds, y_batch)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimiser.step()
            train_losses.append(loss.item())
        scheduler.step()

        # -- Validate --
        model.eval()
        val_losses: List[float] = []
        horizon_losses = [[] for _ in config.output_horizons]
        with torch.no_grad():
            for X_batch, y_batch in val_loader:
                X_batch = X_batch.to(device)
                y_batch = y_batch.to(device)
                preds = model(X_batch)
                val_losses.append(criterion(preds, y_batch).item())
                for h_idx in range(len(config.output_horizons)):
                    horizon_losses[h_idx].append(
                        criterion(preds[:, h_idx], y_batch[:, h_idx]).item()
                    )

        train_loss = float(np.mean(train_losses))
        val_loss = float(np.mean(val_losses))
        h_losses = [float(np.mean(hl)) for hl in horizon_losses]

        history.append({"epoch": epoch, "train": train_loss, "val": val_loss})

        if epoch % 5 == 0 or epoch == 1:
            h_str = "  ".join(
                f"{h}h={hl:.4f}"
                for h, hl in zip(config.output_horizons, h_losses)
            )
            lr_now = optimiser.param_groups[0]["lr"]
            logger.info(
                "  epoch=%3d  train=%.4f  val=%.4f  [%s]  lr=%.2e",
                epoch, train_loss, val_loss, h_str, lr_now,
            )

        # -- Early stopping --
        if early_stop(val_loss, model):
            logger.info("  Early stop triggered at epoch %d (best val=%.4f)", epoch, early_stop.best_loss)
            break

    # Restore best weights
    early_stop.restore_best(model)

    # Save checkpoint
    save_path = _MODEL_DIR / f"{zone_id}.pt"
    model.save(str(save_path))
    logger.info("  Checkpoint saved → %s", save_path)

    # ── Final per-horizon validation report ────────────────────────────────
    model.eval()
    all_preds, all_targets = [], []
    with torch.no_grad():
        for X_batch, y_batch in val_loader:
            all_preds.append(model(X_batch.to(device)).cpu().numpy())
            all_targets.append(y_batch.numpy())

    preds_np = np.concatenate(all_preds, axis=0)
    targets_np = np.concatenate(all_targets, axis=0)
    mae_per_horizon = np.abs(preds_np - targets_np).mean(axis=0)

    logger.info("  Final val MAE: " +
        "  ".join(f"{h}h={mae:.4f}" for h, mae in zip(config.output_horizons, mae_per_horizon))
    )

    return model


# ---------------------------------------------------------------------------
# CLI entry-point
# ---------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train LSTM disruption severity forecaster")
    parser.add_argument(
        "--zones",
        nargs="+",
        default=["TZ-001", "TZ-002", "TZ-003", "TZ-004", "TZ-005", "default"],
        help="Zone IDs to train models for (default: all seed zones + 'default')",
    )
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--seq-len", type=int, default=24,
                        help="LSTM sequence length in time-steps")
    parser.add_argument("--hidden-size", type=int, default=128)
    parser.add_argument("--num-layers", type=int, default=2)
    parser.add_argument("--n-steps", type=int, default=2000,
                        help="Synthetic time-series length per zone")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=(
            "Optional CSV directory. If provided, load real data instead of "
            "generating synthetic series. CSVs must be named <zone_id>.csv with "
            "columns: timestamp,rainfall_mm,traffic_density,incident_count,"
            "severity_1h,severity_3h,severity_6h"
        ),
    )
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def load_csv_zone(
    csv_path: Path,
) -> Tuple[List[TimeStep], List[List[float]]]:
    """Load real zone data from a CSV file."""
    import csv

    steps: List[TimeStep] = []
    labels: List[List[float]] = []
    with csv_path.open() as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            steps.append(TimeStep(
                timestamp=datetime.fromisoformat(row["timestamp"]),
                rainfall_mm=float(row["rainfall_mm"]),
                traffic_density=float(row["traffic_density"]),
                incident_count=int(row["incident_count"]),
            ))
            labels.append([
                float(row["severity_1h"]),
                float(row["severity_3h"]),
                float(row["severity_6h"]),
            ])
    return steps, labels


def main() -> None:
    args = parse_args()
    seed_everything(args.seed)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    logger.info("Device: %s", device)

    config = LSTMConfig(
        hidden_size=args.hidden_size,
        num_layers=args.num_layers,
        seq_len=args.seq_len,
    )

    for zone_id in args.zones:
        logger.info("=" * 60)
        logger.info("Zone: %s", zone_id)

        if args.data_dir is not None:
            csv_path = args.data_dir / f"{zone_id}.csv"
            if not csv_path.exists():
                logger.warning("CSV not found for zone '%s' — skipping.", zone_id)
                continue
            steps, labels = load_csv_zone(csv_path)
            logger.info("  Loaded %d real steps from %s", len(steps), csv_path)
        else:
            steps, labels = generate_zone_series(zone_id, n_steps=args.n_steps)
            logger.info("  Generated %d synthetic steps", len(steps))

        train_zone(
            zone_id=zone_id,
            steps=steps,
            labels=labels,
            config=config,
            epochs=args.epochs,
            lr=args.lr,
            batch_size=args.batch_size,
            device=device,
        )

    logger.info("=" * 60)
    logger.info("All zones trained. Models saved to %s", _MODEL_DIR)


if __name__ == "__main__":
    main()
