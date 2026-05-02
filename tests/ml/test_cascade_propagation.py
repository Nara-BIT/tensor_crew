"""
tests/ml/test_cascade_propagation.py

Unit tests for the cascade propagation engine.
Verifies that a drain overflow event correctly propagates risk
to adjacent road segments and traffic zones.
"""
import pytest
from services.ml.cascade_model.graph_builder import build_from_records
from services.ml.cascade_model.propagation import propagate
from services.ml.cascade_model.schemas import (
    TriggerEvent, GraphConfig, EventType, SeverityLevel, NodeType,
)


@pytest.fixture
def city_graph():
    """Build a small test graph: DrainNode → RoadSegment → TrafficZone."""
    nodes = [
        {"id": "DN-001", "type": "DrainNode",    "capacity_liters": 500, "current_fill_pct": 0.95},
        {"id": "DN-002", "type": "DrainNode",    "capacity_liters": 800, "current_fill_pct": 0.60},
        {"id": "RS-001", "type": "RoadSegment",  "length_m": 400, "surface_condition": 0.7},
        {"id": "RS-002", "type": "RoadSegment",  "length_m": 600, "surface_condition": 0.3},
        {"id": "TZ-001", "type": "TrafficZone",  "avg_daily_vehicles": 12000},
    ]
    edges = [
        {"src": "DN-001", "dst": "DN-002", "weight": 0.9},   # DRAINS_INTO
        {"src": "DN-001", "dst": "RS-001", "weight": 0.85},  # drain floods road
        {"src": "DN-002", "dst": "RS-002", "weight": 0.7},   # drain floods road
        {"src": "RS-001", "dst": "TZ-001", "weight": 0.8},   # FEEDS_TRAFFIC
        {"src": "RS-002", "dst": "TZ-001", "weight": 0.6},   # FEEDS_TRAFFIC
        {"src": "RS-001", "dst": "RS-002", "weight": 0.5},   # ADJACENT_TO
    ]
    return build_from_records(nodes, edges)


@pytest.fixture
def drain_overflow_event():
    return TriggerEvent(
        event_id="test-drain-overflow",
        event_type=EventType.WATERLOGGING,
        node_id="DN-001",
        initial_risk_score=0.95,
        severity=SeverityLevel.CRITICAL,
    )


class TestCascadePropagation:
    """Tests for drain overflow → road segment → traffic zone cascade."""

    def test_origin_node_is_affected(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert "DN-001" in result.affected_nodes
        assert result.affected_nodes["DN-001"].risk_score == 0.95
        assert result.affected_nodes["DN-001"].hop_distance == 0

    def test_risk_propagates_to_adjacent_drain(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert "DN-002" in result.affected_nodes
        dn002 = result.affected_nodes["DN-002"]
        assert dn002.node_type == NodeType.DRAIN_NODE
        assert dn002.hop_distance == 1
        assert dn002.risk_score > 0

    def test_risk_propagates_to_road_segments(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert "RS-001" in result.affected_nodes
        rs001 = result.affected_nodes["RS-001"]
        assert rs001.node_type == NodeType.ROAD_SEGMENT
        assert rs001.hop_distance == 1

    def test_risk_propagates_to_traffic_zone(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert "TZ-001" in result.affected_nodes
        tz001 = result.affected_nodes["TZ-001"]
        assert tz001.node_type == NodeType.TRAFFIC_ZONE
        assert tz001.hop_distance >= 2

    def test_risk_decays_with_hops(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        origin_score = result.affected_nodes["DN-001"].risk_score
        for node_id, node in result.affected_nodes.items():
            if node.hop_distance > 0:
                assert node.risk_score < origin_score

    def test_total_affected_count(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert result.total_affected >= 3  # at least origin + 2 neighbors

    def test_propagation_path_layers(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert len(result.propagation_path) >= 2
        assert result.propagation_path[0] == ["DN-001"]

    def test_peak_risk_is_origin(self, city_graph, drain_overflow_event):
        result = propagate(city_graph, drain_overflow_event)
        assert result.peak_risk_node_id == "DN-001"

    def test_unknown_origin_raises(self, city_graph):
        bad_event = TriggerEvent(
            event_id="bad", event_type=EventType.WATERLOGGING,
            node_id="NONEXISTENT", initial_risk_score=0.9, severity=SeverityLevel.HIGH,
        )
        with pytest.raises(KeyError):
            propagate(city_graph, bad_event)

    def test_high_threshold_prunes_weak(self, city_graph, drain_overflow_event):
        strict_cfg = GraphConfig(risk_threshold=0.5, decay_factor=0.55, max_hops=6)
        result = propagate(city_graph, drain_overflow_event, config=strict_cfg)
        for node in result.affected_nodes.values():
            assert node.risk_score >= 0.5

    def test_max_hops_limits_depth(self, city_graph, drain_overflow_event):
        shallow = GraphConfig(max_hops=1)
        result = propagate(city_graph, drain_overflow_event, config=shallow)
        for node in result.affected_nodes.values():
            assert node.hop_distance <= 1
