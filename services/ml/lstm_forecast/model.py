"""
services/ml/lstm_forecast/model.py

PyTorch LSTM model for multi-horizon disruption severity forecasting.

Architecture
------------
Input  → [batch, seq_len, input_size]
LSTM   → stacked bi-directional hidden states (2 layers, dropout between)
Pool   → last hidden state (or mean pooling — configurable)
Heads  → 3 independent linear heads, one per forecast horizon (1h / 3h / 6h)
Output → sigmoid(logits) → [batch, 3] severity scores in [0, 1]

Design choices
--------------
• Separate heads per horizon avoid multi-task interference while sharing
  the expensive LSTM encoder.
• LayerNorm on the LSTM output stabilises training when rainfall_mm spikes
  create large-magnitude inputs.
• MC-Dropout (keep dropout active at inference, average N forward passes)
  gives cheap uncertainty estimates without a full Bayesian model.
• The model is zone-agnostic: zone identity is handled at the registry
  level (one checkpoint per zone, or a shared model fine-tuned per zone).
"""

from __future__ import annotations

from typing import List, Optional, Tuple

import torch
import torch.nn as nn

from .schemas import LSTMConfig


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------


class MultiHorizonLSTM(nn.Module):
    """
    Multi-output LSTM for disruption severity forecasting.

    Parameters
    ----------
    config : LSTMConfig
        Architecture hyper-parameters.  Must be the same object used at
        training time and serialised alongside the checkpoint.
    """

    def __init__(self, config: LSTMConfig) -> None:
        super().__init__()
        self.config = config

        self.lstm = nn.LSTM(
            input_size=config.input_size,
            hidden_size=config.hidden_size,
            num_layers=config.num_layers,
            dropout=config.dropout if config.num_layers > 1 else 0.0,
            batch_first=True,
        )

        # LayerNorm over the hidden dimension for stable training
        self.norm = nn.LayerNorm(config.hidden_size)

        # Dropout applied BEFORE each head (enables MC-Dropout at inference)
        self.head_dropout = nn.Dropout(p=config.dropout)

        # One linear head per forecast horizon
        self.heads = nn.ModuleList(
            [
                nn.Sequential(
                    nn.Linear(config.hidden_size, 64),
                    nn.ReLU(),
                    nn.Linear(64, 1),
                )
                for _ in config.output_horizons
            ]
        )

    # ------------------------------------------------------------------
    # Forward
    # ------------------------------------------------------------------

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Parameters
        ----------
        x : torch.Tensor
            Shape ``[batch, seq_len, input_size]``

        Returns
        -------
        torch.Tensor
            Shape ``[batch, num_horizons]`` — severity scores in [0, 1].
        """
        # lstm_out: [batch, seq_len, hidden_size]
        lstm_out, _ = self.lstm(x)

        # Use the last time-step as the "context" vector
        context = lstm_out[:, -1, :]          # [batch, hidden_size]
        context = self.norm(context)
        context = self.head_dropout(context)

        # Each head produces a single logit → sigmoid → [0, 1]
        preds: List[torch.Tensor] = [
            torch.sigmoid(head(context))  # [batch, 1]
            for head in self.heads
        ]

        return torch.cat(preds, dim=-1)    # [batch, num_horizons]

    # ------------------------------------------------------------------
    # MC-Dropout inference
    # ------------------------------------------------------------------

    def mc_predict(
        self, x: torch.Tensor, n_samples: int = 30
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        Monte-Carlo Dropout uncertainty estimate.

        Keeps dropout *active* (train mode) for ``n_samples`` forward
        passes, then computes mean and std over the stochastic outputs.

        Parameters
        ----------
        x : torch.Tensor
            Shape ``[batch, seq_len, input_size]``
        n_samples : int
            Number of stochastic forward passes (30 is a good default).

        Returns
        -------
        mean : torch.Tensor  [batch, num_horizons]
        std  : torch.Tensor  [batch, num_horizons]
        """
        # Activate dropout only in the dropout layers (not LSTM's own recurrent dropout)
        self.head_dropout.train()
        samples = torch.stack(
            [self.forward(x) for _ in range(n_samples)], dim=0
        )  # [n_samples, batch, num_horizons]
        self.head_dropout.eval()

        mean = samples.mean(dim=0)
        std = samples.std(dim=0)
        return mean, std

    # ------------------------------------------------------------------
    # Serialisation helpers
    # ------------------------------------------------------------------

    def save(self, path: str) -> None:
        """Save model weights + config dict to a single file."""
        torch.save(
            {
                "model_state_dict": self.state_dict(),
                "config": self.config.model_dump(),
            },
            path,
        )

    @classmethod
    def load(cls, path: str, device: Optional[torch.device] = None) -> "MultiHorizonLSTM":
        """Load a checkpoint saved with ``save()``."""
        device = device or torch.device("cpu")
        checkpoint = torch.load(path, map_location=device, weights_only=False)
        config = LSTMConfig(**checkpoint["config"])
        model = cls(config)
        model.load_state_dict(checkpoint["model_state_dict"])
        model.eval()
        return model
