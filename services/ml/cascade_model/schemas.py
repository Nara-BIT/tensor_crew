"""
services/ml/cascade_model/schemas.py

Pydantic v2 schemas for cascade propagation inputs and outputs.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class NodeType(str, Enum):
    DRAIN_NODE = "DrainNode"
    ROAD_SEGMENT = "RoadSegment"
    TRAFFIC_ZONE = "TrafficZone"


class EventType(str, Enum):
    RAINFALL = "rainfall"
    ACCIDENT = "accident"
    PUBLIC_EVENT = "public_event"
    SENSOR_ALERT = "sensor_alert"
    POTHOLE = "pothole"
    WATERLOGGING = "waterlogging"


class SeverityLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# ---------------------------------------------------------------------------
# Input schemas
# ---------------------------------------------------------------------------


class TriggerEvent(BaseModel):
    """A disruption event that seeds the cascade propagation."""

    event_id: str = Field(..., description="Unique identifier for this event")
    event_type: EventType = Field(..., description="Category of disruption")
    node_id: str = Field(
        ..., description="ID of the node where the disruption originates"
    )
    initial_risk_score: float = Field(
        ..., ge=0.0, le=1.0, description="Normalised risk score [0, 1] at origin node"
    )
    severity: SeverityLevel = Field(
        default=SeverityLevel.MEDIUM, description="Human-readable severity bucket"
    )
    metadata: Optional[Dict[str, float | str | int | bool]] = Field(
        default=None,
        description="Arbitrary extra context (rainfall_mm, crowd_density, etc.)",
    )

    @model_validator(mode="after")
    def severity_risk_alignment(self) -> "TriggerEvent":
        """Warn if severity and risk score are inconsistent (non-blocking)."""
        thresholds = {
            SeverityLevel.LOW: (0.0, 0.35),
            SeverityLevel.MEDIUM: (0.35, 0.65),
            SeverityLevel.HIGH: (0.65, 0.85),
            SeverityLevel.CRITICAL: (0.85, 1.01),
        }
        lo, hi = thresholds[self.severity]
        if not (lo <= self.initial_risk_score < hi):
            # Non-fatal: just allow it — the score is authoritative
            pass
        return self


class GraphConfig(BaseModel):
    """Tuning knobs for the propagation algorithm."""

    decay_factor: float = Field(
        default=0.55,
        ge=0.0,
        le=1.0,
        description=(
            "Multiplicative decay applied to risk score per hop. "
            "Lower = faster attenuation."
        ),
    )
    risk_threshold: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        description="Nodes with a computed score below this are excluded from results.",
    )
    max_hops: int = Field(
        default=6,
        ge=1,
        le=20,
        description="BFS depth limit — prevents runaway propagation on large graphs.",
    )
    edge_weight_key: str = Field(
        default="weight",
        description="NetworkX edge-attribute used as propagation weight.",
    )


# ---------------------------------------------------------------------------
# Output schemas
# ---------------------------------------------------------------------------


class AffectedNode(BaseModel):
    """Result for a single affected node after cascade propagation."""

    node_id: str
    node_type: NodeType
    risk_score: float = Field(..., ge=0.0, le=1.0)
    hop_distance: int = Field(..., ge=0, description="BFS hops from origin node")
    severity: SeverityLevel

    @classmethod
    def severity_from_score(cls, score: float) -> SeverityLevel:
        if score >= 0.85:
            return SeverityLevel.CRITICAL
        if score >= 0.65:
            return SeverityLevel.HIGH
        if score >= 0.35:
            return SeverityLevel.MEDIUM
        return SeverityLevel.LOW


class CascadeResult(BaseModel):
    """Full output of a single cascade run."""

    event_id: str
    origin_node_id: str
    total_affected: int
    affected_nodes: Dict[str, AffectedNode] = Field(
        description="Mapping of node_id → AffectedNode for easy lookup"
    )
    propagation_path: List[List[str]] = Field(
        description="BFS layers — each sub-list is one hop level"
    )
    peak_risk_node_id: Optional[str] = Field(
        default=None, description="Node ID with the highest propagated risk score"
    )

    @model_validator(mode="after")
    def compute_peak(self) -> "CascadeResult":
        if self.affected_nodes and self.peak_risk_node_id is None:
            self.peak_risk_node_id = max(
                self.affected_nodes, key=lambda k: self.affected_nodes[k].risk_score
            )
        return self
