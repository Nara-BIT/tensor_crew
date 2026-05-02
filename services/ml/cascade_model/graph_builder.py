"""
services/ml/cascade_model/graph_builder.py

Constructs the city infrastructure NetworkX DiGraph from seed data or
live DB records.  Each node carries a `node_type` attribute; each edge
carries a `weight` attribute in [0, 1] representing coupling strength
(how strongly a failure in the source propagates to the target).

Node-type hierarchy (failure propagation direction):
    DrainNode  →  RoadSegment  →  TrafficZone

The builder exposes two surfaces:
    • build_from_seed()  — loads the bundled sample graph (JSON/CSV) for
                           local dev / unit tests.
    • build_from_records(nodes, edges) — accepts plain dicts so callers
                                         (FastAPI, tests) can inject live
                                         DB data without touching files.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import networkx as nx

from .schemas import NodeType

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Public type aliases
# ---------------------------------------------------------------------------

NodeRecord = Dict[str, Any]   # {"id": str, "type": NodeType, **attrs}
EdgeRecord = Dict[str, Any]   # {"src": str, "dst": str, "weight": float, **attrs}

# ---------------------------------------------------------------------------
# Seed-data path (data/seed/city_graph.json relative to repo root)
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[4]   # tensor_crew/
_SEED_PATH = _REPO_ROOT / "data" / "seed" / "city_graph.json"


# ---------------------------------------------------------------------------
# Core builder helpers
# ---------------------------------------------------------------------------


def _validate_node_type(raw_type: str) -> NodeType:
    try:
        return NodeType(raw_type)
    except ValueError:
        valid = [e.value for e in NodeType]
        raise ValueError(f"Unknown node type '{raw_type}'. Must be one of {valid}.")


def _add_nodes(graph: nx.DiGraph, nodes: Sequence[NodeRecord]) -> None:
    for node in nodes:
        nid: str = node["id"]
        ntype: NodeType = _validate_node_type(node["type"])
        attrs = {k: v for k, v in node.items() if k not in ("id", "type")}
        graph.add_node(nid, node_type=ntype, **attrs)
        logger.debug("Added node %s (%s)", nid, ntype.value)


def _add_edges(graph: nx.DiGraph, edges: Sequence[EdgeRecord]) -> None:
    for edge in edges:
        src: str = edge["src"]
        dst: str = edge["dst"]
        weight: float = float(edge.get("weight", 0.8))

        if not (0.0 <= weight <= 1.0):
            raise ValueError(
                f"Edge weight must be in [0, 1]; got {weight} for {src} → {dst}"
            )

        if src not in graph:
            raise KeyError(f"Source node '{src}' not found in graph.")
        if dst not in graph:
            raise KeyError(f"Destination node '{dst}' not found in graph.")

        attrs = {k: v for k, v in edge.items() if k not in ("src", "dst")}
        attrs.setdefault("weight", weight)
        graph.add_edge(src, dst, **attrs)
        logger.debug("Added edge %s → %s (weight=%.2f)", src, dst, weight)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def build_from_records(
    nodes: Sequence[NodeRecord],
    edges: Sequence[EdgeRecord],
) -> nx.DiGraph:
    """
    Build a city infrastructure DiGraph from plain-dict records.

    Parameters
    ----------
    nodes:
        Sequence of node dicts.  Each must have at minimum:
        - ``id``  (str)   — unique identifier
        - ``type`` (str)  — one of NodeType values
    edges:
        Sequence of edge dicts.  Each must have at minimum:
        - ``src``    (str)   — source node id
        - ``dst``    (str)   — destination node id
        - ``weight`` (float) — propagation coupling [0, 1]

    Returns
    -------
    nx.DiGraph
        Directed graph ready for cascade propagation.
    """
    graph: nx.DiGraph = nx.DiGraph()
    _add_nodes(graph, nodes)
    _add_edges(graph, edges)
    logger.info(
        "City graph built — %d nodes, %d edges", graph.number_of_nodes(), graph.number_of_edges()
    )
    return graph


def build_from_seed(seed_path: Optional[Path] = None) -> nx.DiGraph:
    """
    Build the city graph from the bundled JSON seed file.

    Seed file schema (``data/seed/city_graph.json``):
    ```json
    {
      "nodes": [{"id": "...", "type": "DrainNode", ...}, ...],
      "edges": [{"src": "...", "dst": "...", "weight": 0.8, ...}, ...]
    }
    ```

    Parameters
    ----------
    seed_path:
        Override the default seed-file path.  Useful in tests.

    Returns
    -------
    nx.DiGraph
    """
    path = seed_path or _SEED_PATH
    if not path.exists():
        raise FileNotFoundError(
            f"Seed file not found at {path}. "
            "Run `python data/seed/generate_seed.py` to create it."
        )
    with path.open("r", encoding="utf-8") as fh:
        raw: Dict[str, List[Dict[str, Any]]] = json.load(fh)

    nodes: List[NodeRecord] = raw.get("nodes", [])
    edges: List[EdgeRecord] = raw.get("edges", [])

    if not nodes:
        raise ValueError("Seed file contains no nodes.")

    logger.info("Loading seed graph from %s", path)
    return build_from_records(nodes, edges)


# ---------------------------------------------------------------------------
# Convenience introspection helpers
# ---------------------------------------------------------------------------


def get_nodes_by_type(graph: nx.DiGraph, node_type: NodeType) -> List[str]:
    """Return all node IDs of the given type."""
    return [
        nid
        for nid, attrs in graph.nodes(data=True)
        if attrs.get("node_type") == node_type
    ]


def graph_summary(graph: nx.DiGraph) -> Dict[str, Any]:
    """Return a human-readable summary dict for logging / health checks."""
    type_counts: Dict[str, int] = {}
    for _, attrs in graph.nodes(data=True):
        t = attrs.get("node_type", NodeType.ROAD_SEGMENT).value
        type_counts[t] = type_counts.get(t, 0) + 1

    return {
        "total_nodes": graph.number_of_nodes(),
        "total_edges": graph.number_of_edges(),
        "node_type_counts": type_counts,
        "is_dag": nx.is_directed_acyclic_graph(graph),
        "weakly_connected_components": nx.number_weakly_connected_components(graph),
    }
