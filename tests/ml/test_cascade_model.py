"""
tests/ml/test_cascade_model.py

Unit tests for the cascade propagation engine.
Run with:  pytest tests/ml/test_cascade_model.py -v
"""

from __future__ import annotations

import pytest
from pathlib import Path

from services.ml.cascade_model.graph_builder import build_from_records, graph_summary, get_nodes_by_type
from services.ml.cascade_model.propagation import propagate, overlay_cascades
from services.ml.cascade_model.schemas import (
    AffectedNode,
    CascadeResult,
    EventType,
    GraphConfig,
    NodeType,
    SeverityLevel,
    TriggerEvent,
)
from services.ml.cascade_model.engine import run_cascade_sync, load_graph_from_seed

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SEED_PATH = Path(__file__).resolve().parents[2] / "data" / "seed" / "city_graph.json"

SAMPLE_NODES = [
    {"id": "DN-A", "type": "DrainNode"},
    {"id": "RS-A", "type": "RoadSegment"},
    {"id": "RS-B", "type": "RoadSegment"},
    {"id": "TZ-A", "type": "TrafficZone"},
    {"id": "TZ-B", "type": "TrafficZone"},
]

SAMPLE_EDGES = [
    {"src": "DN-A", "dst": "RS-A", "weight": 0.9},
    {"src": "RS-A", "dst": "RS-B", "weight": 0.8},
    {"src": "RS-A", "dst": "TZ-A", "weight": 0.85},
    {"src": "RS-B", "dst": "TZ-B", "weight": 0.75},
]


@pytest.fixture()
def simple_graph():
    return build_from_records(SAMPLE_NODES, SAMPLE_EDGES)


@pytest.fixture()
def seed_graph():
    return load_graph_from_seed(SEED_PATH)


@pytest.fixture()
def base_event():
    return TriggerEvent(
        event_id="evt-test-001",
        event_type=EventType.RAINFALL,
        node_id="DN-A",
        initial_risk_score=0.9,
        severity=SeverityLevel.CRITICAL,
    )


# ---------------------------------------------------------------------------
# graph_builder tests
# ---------------------------------------------------------------------------


class TestGraphBuilder:
    def test_node_count(self, simple_graph):
        assert simple_graph.number_of_nodes() == 5

    def test_edge_count(self, simple_graph):
        assert simple_graph.number_of_edges() == 4

    def test_node_type_attribute(self, simple_graph):
        assert simple_graph.nodes["DN-A"]["node_type"] == NodeType.DRAIN_NODE
        assert simple_graph.nodes["TZ-A"]["node_type"] == NodeType.TRAFFIC_ZONE

    def test_edge_weight(self, simple_graph):
        assert simple_graph["DN-A"]["RS-A"]["weight"] == pytest.approx(0.9)

    def test_get_nodes_by_type(self, simple_graph):
        roads = get_nodes_by_type(simple_graph, NodeType.ROAD_SEGMENT)
        assert set(roads) == {"RS-A", "RS-B"}

    def test_invalid_node_type_raises(self):
        bad_nodes = [{"id": "X-1", "type": "UnknownType"}]
        with pytest.raises(ValueError, match="Unknown node type"):
            build_from_records(bad_nodes, [])

    def test_edge_references_unknown_node_raises(self):
        good_nodes = [{"id": "DN-A", "type": "DrainNode"}]
        bad_edges = [{"src": "DN-A", "dst": "GHOST", "weight": 0.5}]
        with pytest.raises(KeyError):
            build_from_records(good_nodes, bad_edges)

    def test_invalid_edge_weight_raises(self):
        nodes = [
            {"id": "DN-A", "type": "DrainNode"},
            {"id": "RS-A", "type": "RoadSegment"},
        ]
        bad_edges = [{"src": "DN-A", "dst": "RS-A", "weight": 1.5}]
        with pytest.raises(ValueError, match="weight must be in"):
            build_from_records(nodes, bad_edges)

    def test_graph_summary_keys(self, simple_graph):
        summary = graph_summary(simple_graph)
        assert "total_nodes" in summary
        assert "total_edges" in summary
        assert "is_dag" in summary


# ---------------------------------------------------------------------------
# Propagation tests
# ---------------------------------------------------------------------------


class TestPropagation:
    def test_origin_always_included(self, simple_graph, base_event):
        result = propagate(simple_graph, base_event)
        assert base_event.node_id in result.affected_nodes

    def test_origin_risk_equals_initial(self, simple_graph, base_event):
        result = propagate(simple_graph, base_event)
        assert result.affected_nodes["DN-A"].risk_score == pytest.approx(
            base_event.initial_risk_score
        )

    def test_risk_decays_with_hops(self, simple_graph, base_event):
        result = propagate(simple_graph, base_event)
        # TZ-A is at hop 2; its score must be less than RS-A (hop 1)
        if "TZ-A" in result.affected_nodes and "RS-A" in result.affected_nodes:
            assert (
                result.affected_nodes["TZ-A"].risk_score
                < result.affected_nodes["RS-A"].risk_score
            )

    def test_max_hops_respected(self, simple_graph, base_event):
        cfg = GraphConfig(max_hops=1)
        result = propagate(simple_graph, base_event, cfg)
        for node in result.affected_nodes.values():
            assert node.hop_distance <= 1

    def test_threshold_prunes_nodes(self, simple_graph, base_event):
        cfg = GraphConfig(risk_threshold=0.999)   # extremely high threshold
        result = propagate(simple_graph, base_event, cfg)
        # Only the origin node should survive (its score = 0.9 < 0.999 threshold
        # for successors, but origin is always included)
        assert "DN-A" in result.affected_nodes

    def test_unknown_origin_raises(self, simple_graph):
        bad_event = TriggerEvent(
            event_id="evt-bad",
            event_type=EventType.ACCIDENT,
            node_id="NONEXISTENT",
            initial_risk_score=0.8,
        )
        with pytest.raises(KeyError):
            propagate(simple_graph, bad_event)

    def test_propagation_path_layer_structure(self, simple_graph, base_event):
        result = propagate(simple_graph, base_event)
        # Layer 0 should be just the origin
        assert result.propagation_path[0] == ["DN-A"]

    def test_cascade_result_total_matches_dict_len(self, simple_graph, base_event):
        result = propagate(simple_graph, base_event)
        assert result.total_affected == len(result.affected_nodes)

    def test_peak_risk_node_is_origin_on_high_decay(self, simple_graph, base_event):
        cfg = GraphConfig(decay_factor=0.01)   # extreme decay → origin wins
        result = propagate(simple_graph, base_event, cfg)
        assert result.peak_risk_node_id == "DN-A"


# ---------------------------------------------------------------------------
# overlay_cascades tests
# ---------------------------------------------------------------------------


class TestOverlay:
    def test_max_wins(self, simple_graph):
        e1 = TriggerEvent(
            event_id="e1", event_type=EventType.RAINFALL, node_id="DN-A",
            initial_risk_score=0.9,
        )
        e2 = TriggerEvent(
            event_id="e2", event_type=EventType.ACCIDENT, node_id="RS-A",
            initial_risk_score=0.5,
        )
        r1 = propagate(simple_graph, e1)
        r2 = propagate(simple_graph, e2)
        merged = overlay_cascades([r1, r2])
        # RS-A was origin of e2 → score 0.5; but may also be affected by e1
        # Either way, merged must be >= both individual contributions
        if "RS-A" in r1.affected_nodes:
            assert merged["RS-A"] >= r1.affected_nodes["RS-A"].risk_score
        assert merged["RS-A"] >= 0.5


# ---------------------------------------------------------------------------
# Engine (sync) tests
# ---------------------------------------------------------------------------


class TestEngine:
    def test_run_cascade_sync_returns_result(self):
        load_graph_from_seed(SEED_PATH)
        event = TriggerEvent(
            event_id="engine-test",
            event_type=EventType.WATERLOGGING,
            node_id="DN-001",
            initial_risk_score=0.95,
            severity=SeverityLevel.CRITICAL,
        )
        result = run_cascade_sync(event)
        assert isinstance(result, CascadeResult)
        assert result.origin_node_id == "DN-001"
        assert result.total_affected > 0

    def test_seed_graph_all_node_types_present(self):
        load_graph_from_seed(SEED_PATH)
        summary = graph_summary(__import__(
            "services.ml.cascade_model.engine", fromlist=["_GRAPH"]
        )._GRAPH)
        counts = summary["node_type_counts"]
        assert "DrainNode" in counts
        assert "RoadSegment" in counts
        assert "TrafficZone" in counts
