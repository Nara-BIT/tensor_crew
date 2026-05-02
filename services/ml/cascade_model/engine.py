"""
services/ml/cascade_model/engine.py

Public entry-point for the cascade propagation engine.

This module is the ONLY surface that FastAPI routers and other services
should import.  It owns the graph lifecycle:

    1.  On first call (or explicit refresh) it builds the city graph.
    2.  Holds the graph in process memory (avoiding repeated DB round-trips).
    3.  Exposes ``run_cascade(event, config)`` — the single public function
        described in the task spec.

Usage
-----
    from services.ml.cascade_model.engine import run_cascade, refresh_graph
    from services.ml.cascade_model.schemas import TriggerEvent, GraphConfig

    # Minimal call (uses seed graph + default config)
    result = await run_cascade(event)

    # With custom graph config
    result = await run_cascade(event, config=GraphConfig(decay_factor=0.4, max_hops=5))

    # Reload the graph after a DB update
    await refresh_graph(nodes=fresh_nodes, edges=fresh_edges)

Thread-safety
-------------
``_GRAPH`` is replaced atomically (Python's GIL ensures reference swaps
are atomic).  For production-scale usage behind Gunicorn / Uvicorn
workers, consider Redis-backed graph persistence via ``graph_builder`` +
a shared cache layer.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import networkx as nx

from .graph_builder import (
    EdgeRecord,
    NodeRecord,
    build_from_records,
    build_from_seed,
    graph_summary,
)
from .propagation import propagate, overlay_cascades
from .schemas import CascadeResult, GraphConfig, TriggerEvent

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level graph state
# ---------------------------------------------------------------------------

_GRAPH: Optional[nx.DiGraph] = None


def _get_graph() -> nx.DiGraph:
    """Return the cached graph, auto-loading from seed if not yet initialised."""
    global _GRAPH
    if _GRAPH is None:
        logger.info("City graph not yet loaded — bootstrapping from seed data.")
        _GRAPH = build_from_seed()
        logger.info("Graph summary: %s", graph_summary(_GRAPH))
    return _GRAPH


# ---------------------------------------------------------------------------
# Public refresh API
# ---------------------------------------------------------------------------


def refresh_graph(
    nodes: Sequence[NodeRecord],
    edges: Sequence[EdgeRecord],
) -> Dict:
    """
    Replace the in-memory city graph with freshly fetched DB records.

    Call this from a background task whenever the DB topology changes
    (new road segments, drained nodes, etc.).

    Parameters
    ----------
    nodes, edges:
        Raw record sequences as returned by the DB layer.  See
        ``graph_builder.NodeRecord`` / ``EdgeRecord`` for required keys.

    Returns
    -------
    dict
        Graph summary for health-check / logging.
    """
    global _GRAPH
    _GRAPH = build_from_records(nodes, edges)
    summary = graph_summary(_GRAPH)
    logger.info("City graph refreshed: %s", summary)
    return summary


def load_graph_from_seed(seed_path: Optional[Path] = None) -> Dict:
    """
    (Re)load the city graph from the JSON seed file.

    Primarily used for local development and integration tests.
    """
    global _GRAPH
    _GRAPH = build_from_seed(seed_path)
    summary = graph_summary(_GRAPH)
    logger.info("City graph loaded from seed: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# Core public function: run_cascade
# ---------------------------------------------------------------------------


async def run_cascade(
    event: TriggerEvent,
    config: Optional[GraphConfig] = None,
) -> CascadeResult:
    """
    Execute a cascade propagation from a trigger event.

    This is the primary function exposed to FastAPI routers and any other
    service that needs to simulate disruption propagation.

    The heavy BFS work is off-loaded to a thread pool via
    ``asyncio.to_thread`` so this coroutine never blocks the event loop.

    Parameters
    ----------
    event:
        The triggering disruption.  ``event.node_id`` must be present in
        the loaded city graph.
    config:
        Optional propagation tuning.  Uses ``GraphConfig`` defaults if
        omitted.

    Returns
    -------
    CascadeResult
        Full propagation result: affected nodes, risk scores, BFS layers,
        peak-risk node.

    Raises
    ------
    KeyError
        If the origin node is not in the graph.
    RuntimeError
        If the graph fails to initialise (e.g. missing seed file).
    """
    graph = _get_graph()
    result: CascadeResult = await asyncio.to_thread(propagate, graph, event, config)
    return result


async def run_multi_cascade(
    events: List[TriggerEvent],
    config: Optional[GraphConfig] = None,
) -> Dict[str, float]:
    """
    Run cascades for multiple simultaneous events and return the merged
    max-risk overlay map.

    Useful for compound-disaster simulation (e.g. heavy rain + two accidents
    at the same time).

    Parameters
    ----------
    events:
        List of trigger events to simulate concurrently.
    config:
        Shared propagation config applied to all events.

    Returns
    -------
    Dict[str, float]
        ``{node_id: max_risk_score}`` across all events.
    """
    tasks = [run_cascade(event, config) for event in events]
    results: List[CascadeResult] = await asyncio.gather(*tasks)
    return overlay_cascades(results)


# ---------------------------------------------------------------------------
# Synchronous convenience wrapper (for scripts / notebooks)
# ---------------------------------------------------------------------------


def run_cascade_sync(
    event: TriggerEvent,
    config: Optional[GraphConfig] = None,
) -> CascadeResult:
    """
    Synchronous wrapper around ``run_cascade``.

    Use this in Jupyter notebooks, CLI scripts, or unit tests where an
    async event loop is not available.
    """
    return asyncio.run(run_cascade(event, config))
