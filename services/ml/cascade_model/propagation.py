"""
services/ml/cascade_model/propagation.py

Weighted BFS cascade propagation engine.

Algorithm
---------
Starting from the origin node of a TriggerEvent, we perform a
breadth-first traversal over the city DiGraph.  At each hop the
propagated risk score is attenuated by:

    score_dst = score_src  ×  edge_weight  ×  decay_factor^hop

where
    • ``edge_weight``  is the coupling strength stored on the edge
    • ``decay_factor`` is a global tuning knob in GraphConfig
    • ``hop``          is the 1-indexed BFS depth

Nodes with a final score below ``risk_threshold`` are pruned from the
output, and traversal does NOT continue past them (natural containment).
Traversal is also hard-capped at ``max_hops`` to prevent runaway
propagation on large or cyclic graphs.

Concurrency note
----------------
This module is stateless — ``propagate`` is a pure function.  All mutable
state lives in the caller (engine.py).  Safe to call from async FastAPI
routes via ``asyncio.to_thread``.
"""

from __future__ import annotations

import logging
from collections import deque
from typing import Deque, Dict, List, Optional, Set, Tuple

import networkx as nx

from .schemas import AffectedNode, CascadeResult, GraphConfig, NodeType, TriggerEvent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

# (node_id, hop_distance, accumulated_risk_score)
_QueueItem = Tuple[str, int, float]


# ---------------------------------------------------------------------------
# Core propagation logic
# ---------------------------------------------------------------------------


def propagate(
    graph: nx.DiGraph,
    event: TriggerEvent,
    config: Optional[GraphConfig] = None,
) -> CascadeResult:
    """
    Run a single cascade propagation from the event origin node.

    Parameters
    ----------
    graph:
        A ``nx.DiGraph`` built by ``graph_builder.build_from_records`` or
        ``graph_builder.build_from_seed``.  Node attributes must include
        ``node_type`` (NodeType).
    event:
        The triggering disruption event.  ``event.node_id`` must exist in
        the graph.
    config:
        Optional tuning parameters.  Defaults are used if not provided.

    Returns
    -------
    CascadeResult
        Full propagation result including per-node risk scores and BFS
        layer structure.

    Raises
    ------
    KeyError
        If ``event.node_id`` is not present in the graph.
    """
    cfg = config or GraphConfig()

    if event.node_id not in graph:
        raise KeyError(
            f"Origin node '{event.node_id}' not found in the city graph. "
            "Ensure the graph is loaded with current DB data."
        )

    logger.info(
        "Starting cascade — event_id=%s, origin=%s, initial_risk=%.3f, "
        "decay=%.2f, max_hops=%d",
        event.event_id,
        event.node_id,
        event.initial_risk_score,
        cfg.decay_factor,
        cfg.max_hops,
    )

    # ------------------------------------------------------------------
    # BFS traversal
    # ------------------------------------------------------------------
    affected: Dict[str, AffectedNode] = {}
    propagation_path: List[List[str]] = []  # BFS layers
    visited: Set[str] = set()

    queue: Deque[_QueueItem] = deque()
    queue.append((event.node_id, 0, event.initial_risk_score))
    visited.add(event.node_id)

    while queue:
        current_id, hop, current_score = queue.popleft()

        # Expand the BFS-layer list when we enter a new depth
        while len(propagation_path) <= hop:
            propagation_path.append([])
        propagation_path[hop].append(current_id)

        # Record this node as affected
        node_attrs = graph.nodes[current_id]
        node_type: NodeType = node_attrs.get("node_type", NodeType.ROAD_SEGMENT)
        severity = AffectedNode.severity_from_score(current_score)

        affected[current_id] = AffectedNode(
            node_id=current_id,
            node_type=node_type,
            risk_score=round(current_score, 6),
            hop_distance=hop,
            severity=severity,
        )

        logger.debug(
            "  hop=%d  node=%-20s  type=%-15s  risk=%.4f  severity=%s",
            hop,
            current_id,
            node_type.value,
            current_score,
            severity.value,
        )

        # Stop expanding if we've hit the hop limit
        if hop >= cfg.max_hops:
            continue

        # Propagate to successors
        for neighbor_id, edge_attrs in graph[current_id].items():
            if neighbor_id in visited:
                continue

            edge_weight: float = float(
                edge_attrs.get(cfg.edge_weight_key, 1.0)
            )
            # Attenuate: multiply by edge coupling AND per-hop decay
            propagated_score = (
                current_score * edge_weight * (cfg.decay_factor ** (hop + 1))
            )

            if propagated_score < cfg.risk_threshold:
                logger.debug(
                    "  Pruned %s — score %.4f below threshold %.4f",
                    neighbor_id,
                    propagated_score,
                    cfg.risk_threshold,
                )
                continue

            visited.add(neighbor_id)
            queue.append((neighbor_id, hop + 1, propagated_score))

    logger.info(
        "Cascade complete — %d nodes affected across %d hops",
        len(affected),
        len(propagation_path),
    )

    return CascadeResult(
        event_id=event.event_id,
        origin_node_id=event.node_id,
        total_affected=len(affected),
        affected_nodes=affected,
        propagation_path=propagation_path,
    )


# ---------------------------------------------------------------------------
# Utility: multi-event overlay
# ---------------------------------------------------------------------------


def overlay_cascades(results: List[CascadeResult]) -> Dict[str, float]:
    """
    Merge multiple cascade results into a single node → max_risk_score map.

    Useful for simulating compound disasters (e.g. rainfall + accident
    happening simultaneously).  Uses element-wise max so that the worst
    event's impact governs each node.

    Parameters
    ----------
    results:
        List of ``CascadeResult`` objects from individual ``propagate`` calls.

    Returns
    -------
    Dict[str, float]
        ``{node_id: max_risk_score}`` across all provided cascades.
    """
    merged: Dict[str, float] = {}
    for result in results:
        for node_id, affected_node in result.affected_nodes.items():
            merged[node_id] = max(
                merged.get(node_id, 0.0), affected_node.risk_score
            )
    return merged
