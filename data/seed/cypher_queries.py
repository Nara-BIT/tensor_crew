"""
data/seed/cypher_queries.py

Neo4j Cypher Query Library for the Cascade Engine
==================================================

This module provides:
  1. ``QUERIES``          — named Cypher strings, importable as constants.
  2. ``Neo4jCascadeClient`` — thin async-friendly wrapper that executes
                             the queries and returns typed Python results.

Usage (in services/ml/cascade_model or FastAPI routers):
---------------------------------------------------------
    from data.seed.cypher_queries import Neo4jCascadeClient, QUERIES

    client = Neo4jCascadeClient.from_env()

    # Get the full drain failure chain from a flooded drain
    chain = await client.drain_failure_chain("DN-003", max_depth=5)

    # Get all zones disrupted by a set of failed roads
    zones = await client.zones_affected_by_roads(["RS-011", "RS-012"])

    # Get the N-hop road neighbourhood for rerouting
    neighbours = await client.road_neighbourhood("RS-021", hops=2)

Query categories
----------------
  DRAIN_*       — DrainNode traversals (DRAINS_INTO chains)
  ROAD_*        — RoadSegment traversals (ADJACENT_TO network)
  ZONE_*        — TrafficZone impact queries (FEEDS_TRAFFIC)
  CASCADE_*     — Multi-hop cross-entity cascade queries
  ANALYTICS_*   — Graph analytics (centrality, risk ranking)
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from neo4j import AsyncDriver, AsyncGraphDatabase, GraphDatabase

log = logging.getLogger(__name__)

# ─── Named Cypher Query Constants ─────────────────────────────────────────────
# Each constant is a ready-to-run parameterised Cypher string.
# Parameters are indicated with $param_name notation.


class QUERIES:
    """Namespace of all Cypher queries used by the cascade engine."""

    # ── Drain chain traversals ─────────────────────────────────────────────

    DRAIN_FAILURE_CHAIN = """
        // All DrainNodes reachable downstream from a flooded origin
        // Returns nodes ordered by hop distance so the cascade engine
        // can apply depth-based attenuation scores.
        MATCH path = (origin:DrainNode {id: $drain_id})
                     -[:DRAINS_INTO*1..$max_depth]->
                     (downstream:DrainNode)
        RETURN DISTINCT
               downstream.id               AS node_id,
               downstream.location         AS location,
               downstream.capacity_liters  AS capacity_liters,
               downstream.current_fill_pct AS current_fill_pct,
               downstream.is_trunk         AS is_trunk,
               length(path)                AS hop_distance
        ORDER BY hop_distance ASC
    """

    DRAIN_UPSTREAM_FEEDERS = """
        // All DrainNodes that feed into a given drain (reverse traversal).
        // Used to identify sources when a trunk drain reports high fill_pct.
        MATCH path = (feeder:DrainNode)
                     -[:DRAINS_INTO*1..$max_depth]->
                     (trunk:DrainNode {id: $drain_id})
        RETURN DISTINCT
               feeder.id               AS node_id,
               feeder.location         AS location,
               feeder.current_fill_pct AS current_fill_pct,
               length(path)            AS hop_distance
        ORDER BY hop_distance ASC
    """

    DRAIN_OVERFLOWING = """
        // All DrainNodes currently above a fill threshold (e.g. 0.8 = 80%).
        // Used by the IoT ingest layer to seed cascade events automatically.
        MATCH (d:DrainNode)
        WHERE d.current_fill_pct >= $threshold
        RETURN d.id               AS node_id,
               d.location         AS location,
               d.capacity_liters  AS capacity_liters,
               d.current_fill_pct AS current_fill_pct,
               d.is_trunk         AS is_trunk,
               d.zone_id          AS zone_id
        ORDER BY d.current_fill_pct DESC
    """

    DRAIN_ZONE_RISK = """
        // Aggregate drain fill across a zone — produces a zone-level flood risk score.
        MATCH (d:DrainNode {zone_id: $zone_id})
        RETURN $zone_id                        AS zone_id,
               avg(d.current_fill_pct)         AS avg_fill_pct,
               max(d.current_fill_pct)         AS max_fill_pct,
               sum(d.capacity_liters)          AS total_capacity,
               count(d)                        AS drain_count,
               count(CASE WHEN d.current_fill_pct >= 0.85 THEN 1 END) AS critical_count
    """

    # ── Road segment traversals ────────────────────────────────────────────

    ROAD_NEIGHBOURHOOD = """
        // All RoadSegments within N hops of a seed road (cascade spread).
        // ADJACENT_TO is stored bidirectionally so both directions are covered.
        MATCH path = (origin:RoadSegment {id: $road_id})
                     -[:ADJACENT_TO*1..$hops]->
                     (neighbour:RoadSegment)
        RETURN DISTINCT
               neighbour.id                AS node_id,
               neighbour.name              AS name,
               neighbour.length_m          AS length_m,
               neighbour.surface_condition AS surface_condition,
               neighbour.surface_label     AS surface_label,
               neighbour.zone_id           AS zone_id,
               min(length(path))           AS hop_distance
        ORDER BY hop_distance ASC, neighbour.surface_condition ASC
    """

    ROAD_ZONE_NETWORK = """
        // All roads belonging to a zone plus their adjacency network.
        // Returns full subgraph as node+edge pairs for the dashboard.
        MATCH (rs:RoadSegment {zone_id: $zone_id})
        OPTIONAL MATCH (rs)-[adj:ADJACENT_TO]->(nbr:RoadSegment {zone_id: $zone_id})
        RETURN rs.id                AS road_id,
               rs.name              AS road_name,
               rs.surface_condition AS surface_condition,
               rs.length_m          AS length_m,
               nbr.id               AS adjacent_road_id,
               adj.junction_type    AS junction_type,
               adj.shared_length_m  AS shared_length_m
    """

    ROAD_POOR_SURFACE = """
        // Roads with surface_condition below threshold — repair priority queue.
        MATCH (rs:RoadSegment)
        WHERE rs.surface_condition <= $max_condition
        RETURN rs.id                AS node_id,
               rs.name              AS name,
               rs.surface_condition AS surface_condition,
               rs.surface_label     AS surface_label,
               rs.length_m          AS length_m,
               rs.zone_id           AS zone_id
        ORDER BY rs.surface_condition ASC
        LIMIT $limit
    """

    ROAD_SHORTEST_BYPASS = """
        // Shortest ADJACENT_TO path between two road segments.
        // Used by the rerouting engine when a road is blocked.
        MATCH path = shortestPath(
            (src:RoadSegment {id: $src_road_id})
            -[:ADJACENT_TO*]->
            (dst:RoadSegment {id: $dst_road_id})
        )
        RETURN [n IN nodes(path) | n.id]   AS road_id_path,
               [n IN nodes(path) | n.name] AS road_name_path,
               length(path)                AS hops,
               reduce(total = 0, n IN nodes(path) | total + n.length_m) AS total_length_m
    """

    # ── Traffic zone impact ────────────────────────────────────────────────

    ZONE_AFFECTED_BY_ROADS = """
        // Which TrafficZones are impacted when a set of roads is disrupted?
        // Returns zones with their total disrupted contribution fraction.
        UNWIND $road_ids AS rid
        MATCH (rs:RoadSegment {id: rid})-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone)
        RETURN tz.id                         AS zone_id,
               tz.name                       AS zone_name,
               tz.avg_daily_vehicles         AS avg_daily_vehicles,
               sum(ft.contribution_pct)      AS disrupted_contribution,
               collect(rs.id)               AS disrupted_road_ids
        ORDER BY disrupted_contribution DESC
    """

    ZONE_ROAD_IMPACT_SCORE = """
        // Compute a zone-level disruption score given a list of blocked roads.
        // Score = sum(contribution_pct × (1 - surface_condition)) for each road.
        UNWIND $road_ids AS rid
        MATCH (rs:RoadSegment {id: rid})-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone)
        WITH tz,
             sum(ft.contribution_pct * (1 - coalesce(rs.surface_condition, 0.5))) AS raw_score,
             tz.avg_daily_vehicles AS adv
        RETURN tz.id                                AS zone_id,
               tz.name                              AS zone_name,
               round(raw_score, 4)                  AS disruption_score,
               round(raw_score * adv / 1000.0, 1)  AS estimated_delayed_vehicles
        ORDER BY disruption_score DESC
    """

    ZONE_ALL_ROADS = """
        // All roads feeding a given zone — used for route enumeration.
        MATCH (rs:RoadSegment)-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone {id: $zone_id})
        RETURN rs.id                AS road_id,
               rs.name              AS road_name,
               rs.surface_condition AS surface_condition,
               rs.length_m          AS length_m,
               ft.contribution_pct  AS contribution_pct
        ORDER BY ft.contribution_pct DESC
    """

    # ── Full cascade traversals ────────────────────────────────────────────

    CASCADE_FROM_DRAIN = """
        // Full cascade: flooded drain → downstream drains → affected zones.
        // Step 1: collect all downstream drain nodes.
        MATCH drain_path = (origin:DrainNode {id: $drain_id})
                           -[:DRAINS_INTO*1..$max_depth]->
                           (downstream:DrainNode)

        // Step 2: find all roads in the same zones as these drains.
        WITH collect(DISTINCT downstream) + [origin] AS all_drains
        UNWIND all_drains AS dn
        MATCH (rs:RoadSegment {zone_id: dn.zone_id})
              -[ft:FEEDS_TRAFFIC]->
              (tz:TrafficZone)

        // Step 3: return zone impact, ranked by disrupted contribution.
        RETURN tz.id                            AS zone_id,
               tz.name                          AS zone_name,
               tz.avg_daily_vehicles            AS avg_daily_vehicles,
               count(DISTINCT rs)               AS affected_roads,
               sum(ft.contribution_pct)         AS total_contribution,
               collect(DISTINCT rs.id)          AS affected_road_ids,
               collect(DISTINCT dn.id)          AS triggering_drain_ids
        ORDER BY total_contribution DESC
    """

    CASCADE_ROAD_RIPPLE = """
        // Road failure cascade: blocked road → adjacent roads → impacted zones.
        // Returns all affected entities with hop distance for risk scoring.
        MATCH adj_path = (blocked:RoadSegment {id: $road_id})
                         -[:ADJACENT_TO*1..$hops]->
                         (nearby:RoadSegment)
        WITH blocked, collect(DISTINCT nearby) + [blocked] AS all_roads
        UNWIND all_roads AS rs
        MATCH (rs)-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone)
        RETURN tz.id                        AS zone_id,
               tz.name                      AS zone_name,
               collect(DISTINCT rs.id)      AS affected_road_ids,
               sum(ft.contribution_pct)     AS total_contribution,
               tz.avg_daily_vehicles        AS avg_daily_vehicles
        ORDER BY total_contribution DESC
    """

    CASCADE_COMPOUND_EVENT = """
        // Compound disaster: given N drain failures AND M road failures,
        // return all impacted zones with combined risk score.
        // Called by run_multi_cascade() in the cascade engine.
        UNWIND $drain_ids AS did
        MATCH (dn:DrainNode {id: did})
        MATCH (drain_road:RoadSegment {zone_id: dn.zone_id})
              -[ft1:FEEDS_TRAFFIC]->(tz1:TrafficZone)

        WITH collect({zone_id: tz1.id, zone_name: tz1.name,
                      adv: tz1.avg_daily_vehicles,
                      contrib: ft1.contribution_pct}) AS drain_impacts

        UNWIND $road_ids AS rid
        MATCH (blocked:RoadSegment {id: rid})-[ft2:FEEDS_TRAFFIC]->(tz2:TrafficZone)

        WITH drain_impacts,
             collect({zone_id: tz2.id, zone_name: tz2.name,
                      adv: tz2.avg_daily_vehicles,
                      contrib: ft2.contribution_pct}) AS road_impacts

        WITH drain_impacts + road_impacts AS all_impacts
        UNWIND all_impacts AS impact
        RETURN impact.zone_id                   AS zone_id,
               impact.zone_name                 AS zone_name,
               max(impact.adv)                  AS avg_daily_vehicles,
               sum(impact.contrib)              AS combined_contribution
        ORDER BY combined_contribution DESC
    """

    # ── Analytics / prioritisation ────────────────────────────────────────

    ANALYTICS_DRAIN_CENTRALITY = """
        // Drain nodes with the highest in-degree (most drains feed into them).
        // These are the most critical failure points in the drain network.
        MATCH (d:DrainNode)<-[:DRAINS_INTO]-(feeder:DrainNode)
        RETURN d.id               AS node_id,
               d.location         AS location,
               d.is_trunk         AS is_trunk,
               count(feeder)      AS in_degree,
               d.current_fill_pct AS current_fill_pct,
               d.capacity_liters  AS capacity_liters
        ORDER BY in_degree DESC, d.current_fill_pct DESC
        LIMIT $limit
    """

    ANALYTICS_ROAD_BETWEENNESS_PROXY = """
        // Approximate road betweenness: roads adjacent to the most OTHER roads.
        // High adjacency degree → high cascade propagation potential.
        MATCH (rs:RoadSegment)-[:ADJACENT_TO]->(nbr:RoadSegment)
        RETURN rs.id                AS node_id,
               rs.name              AS name,
               rs.surface_condition AS surface_condition,
               rs.zone_id           AS zone_id,
               count(nbr)           AS adjacency_degree
        ORDER BY adjacency_degree DESC
        LIMIT $limit
    """

    ANALYTICS_REPAIR_PRIORITY = """
        // Infrastructure repair priority queue:
        //   score = (1 - surface_condition) × contribution_pct × (adv / 100000)
        // Higher score = fix first.
        MATCH (rs:RoadSegment)-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone)
        WITH rs, tz, ft,
             (1.0 - coalesce(rs.surface_condition, 0.5))
             * ft.contribution_pct
             * (toFloat(tz.avg_daily_vehicles) / 100000.0) AS priority_score
        RETURN rs.id                AS road_id,
               rs.name              AS road_name,
               rs.surface_condition AS surface_condition,
               rs.surface_label     AS surface_label,
               rs.length_m          AS length_m,
               tz.id                AS zone_id,
               tz.name              AS zone_name,
               round(priority_score, 6) AS priority_score
        ORDER BY priority_score DESC
        LIMIT $limit
    """

    ANALYTICS_HIGH_RISK_ZONES = """
        // Zones at compound risk: poor roads + near-full drains.
        MATCH (tz:TrafficZone)
        OPTIONAL MATCH (rs:RoadSegment {zone_id: tz.id})
        WITH tz,
             avg(rs.surface_condition)  AS avg_road_condition,
             count(rs)                  AS road_count
        OPTIONAL MATCH (dn:DrainNode {zone_id: tz.id})
        WITH tz, avg_road_condition, road_count,
             avg(dn.current_fill_pct) AS avg_drain_fill,
             count(dn)               AS drain_count
        WITH tz,
             avg_road_condition, road_count,
             avg_drain_fill, drain_count,
             // compound risk: poor roads + full drains = high risk
             ((1.0 - coalesce(avg_road_condition, 0.5)) * 0.5
              + coalesce(avg_drain_fill, 0.5) * 0.5) AS compound_risk
        RETURN tz.id                              AS zone_id,
               tz.name                            AS zone_name,
               tz.avg_daily_vehicles              AS avg_daily_vehicles,
               round(coalesce(avg_road_condition, 0.5), 3) AS avg_road_condition,
               round(coalesce(avg_drain_fill, 0.5), 3)     AS avg_drain_fill,
               round(compound_risk, 4)            AS compound_risk_score
        ORDER BY compound_risk_score DESC
    """

    ANALYTICS_GRAPH_SUMMARY = """
        MATCH (dn:DrainNode)   WITH count(dn) AS drains
        MATCH (rs:RoadSegment) WITH drains, count(rs) AS roads
        MATCH (tz:TrafficZone) WITH drains, roads, count(tz) AS zones
        MATCH ()-[:DRAINS_INTO]->()   WITH drains, roads, zones, count(*) AS di
        MATCH ()-[:FEEDS_TRAFFIC]->() WITH drains, roads, zones, di, count(*) AS ft
        MATCH ()-[:ADJACENT_TO]->()
        RETURN drains, roads, zones, di   AS drains_into_count,
               ft AS feeds_traffic_count, count(*) AS adjacent_to_count
    """


# ─── Neo4j Client ─────────────────────────────────────────────────────────────


class Neo4jCascadeClient:
    """
    Async Neo4j client pre-loaded with all cascade engine queries.

    Designed to be instantiated once at FastAPI startup and shared via
    dependency injection.  Uses the official neo4j AsyncDriver internally.

    Example::

        client = await Neo4jCascadeClient.create(
            uri="bolt://localhost:7687",
            user="neo4j",
            password="tensor_dev",
        )
        chain = await client.drain_failure_chain("DN-003")
        await client.close()
    """

    def __init__(self, driver: AsyncDriver) -> None:
        self._driver = driver

    # ── Factory ──────────────────────────────────────────────────────────

    @classmethod
    async def create(
        cls,
        uri: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
    ) -> "Neo4jCascadeClient":
        uri = uri or os.getenv("NEO4J_URI", "bolt://localhost:7687")
        user = user or os.getenv("NEO4J_USER", "neo4j")
        password = password or os.getenv("NEO4J_PASSWORD", "tensor_dev")
        driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
        await driver.verify_connectivity()
        log.info("Neo4jCascadeClient connected to %s", uri)
        return cls(driver)

    @classmethod
    def from_env(cls) -> "Neo4jCascadeClient":
        """Synchronous factory for notebooks / scripts."""
        uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
        user = os.getenv("NEO4J_USER", "neo4j")
        password = os.getenv("NEO4J_PASSWORD", "tensor_dev")
        sync_driver = GraphDatabase.driver(uri, auth=(user, password))
        sync_driver.verify_connectivity()
        # Wrap in async driver for unified interface
        async_driver = AsyncGraphDatabase.driver(uri, auth=(user, password))
        return cls(async_driver)

    async def close(self) -> None:
        await self._driver.close()

    # ── Internal helper ───────────────────────────────────────────────────

    async def _run(
        self, query: str, **params: Any
    ) -> List[Dict[str, Any]]:
        async with self._driver.session() as session:
            result = await session.run(query, **params)
            return [dict(record) async for record in result]

    # ── Drain queries ─────────────────────────────────────────────────────

    async def drain_failure_chain(
        self, drain_id: str, max_depth: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Return all DrainNodes reachable downstream from ``drain_id``.

        Returns list of dicts with keys:
            node_id, location, capacity_liters, current_fill_pct,
            is_trunk, hop_distance
        """
        return await self._run(
            QUERIES.DRAIN_FAILURE_CHAIN,
            drain_id=drain_id,
            max_depth=max_depth,
        )

    async def drain_upstream_feeders(
        self, drain_id: str, max_depth: int = 5
    ) -> List[Dict[str, Any]]:
        """Return all DrainNodes upstream of (feeding into) ``drain_id``."""
        return await self._run(
            QUERIES.DRAIN_UPSTREAM_FEEDERS,
            drain_id=drain_id,
            max_depth=max_depth,
        )

    async def overflowing_drains(
        self, threshold: float = 0.80
    ) -> List[Dict[str, Any]]:
        """Return all DrainNodes with fill_pct ≥ threshold."""
        return await self._run(QUERIES.DRAIN_OVERFLOWING, threshold=threshold)

    async def drain_zone_risk(self, zone_id: str) -> Optional[Dict[str, Any]]:
        """Aggregate drain stats for a zone into a flood-risk summary."""
        results = await self._run(QUERIES.DRAIN_ZONE_RISK, zone_id=zone_id)
        return results[0] if results else None

    # ── Road queries ──────────────────────────────────────────────────────

    async def road_neighbourhood(
        self, road_id: str, hops: int = 2
    ) -> List[Dict[str, Any]]:
        """
        All RoadSegments within ``hops`` ADJACENT_TO steps of ``road_id``.

        Returns list sorted by hop_distance ASC, surface_condition ASC
        (worst roads first at each hop level — for repair prioritisation).
        """
        return await self._run(
            QUERIES.ROAD_NEIGHBOURHOOD, road_id=road_id, hops=hops
        )

    async def roads_in_zone(self, zone_id: str) -> List[Dict[str, Any]]:
        """Return all roads and their adjacency within a zone."""
        return await self._run(QUERIES.ROAD_ZONE_NETWORK, zone_id=zone_id)

    async def poor_surface_roads(
        self, max_condition: float = 0.35, limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Return roads below surface quality threshold, ordered worst-first."""
        return await self._run(
            QUERIES.ROAD_POOR_SURFACE,
            max_condition=max_condition,
            limit=limit,
        )

    async def shortest_bypass(
        self, src_road_id: str, dst_road_id: str
    ) -> Optional[Dict[str, Any]]:
        """
        Shortest ADJACENT_TO path between two roads.
        Returns None if no path exists.
        """
        results = await self._run(
            QUERIES.ROAD_SHORTEST_BYPASS,
            src_road_id=src_road_id,
            dst_road_id=dst_road_id,
        )
        return results[0] if results else None

    # ── Zone queries ──────────────────────────────────────────────────────

    async def zones_affected_by_roads(
        self, road_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """Return TrafficZones impacted by a set of blocked roads."""
        return await self._run(
            QUERIES.ZONE_AFFECTED_BY_ROADS, road_ids=road_ids
        )

    async def zone_impact_score(
        self, road_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Return zone disruption scores and estimated delayed-vehicle counts
        for a set of blocked roads.
        """
        return await self._run(
            QUERIES.ZONE_ROAD_IMPACT_SCORE, road_ids=road_ids
        )

    async def zone_roads(self, zone_id: str) -> List[Dict[str, Any]]:
        """All roads feeding into a zone with their contribution fractions."""
        return await self._run(QUERIES.ZONE_ALL_ROADS, zone_id=zone_id)

    # ── Cascade queries ───────────────────────────────────────────────────

    async def cascade_from_drain(
        self, drain_id: str, max_depth: int = 4
    ) -> List[Dict[str, Any]]:
        """
        Full cascade simulation starting from a single drain overflow.

        Returns list of zone-level impact dicts with keys:
            zone_id, zone_name, avg_daily_vehicles, affected_roads,
            total_contribution, affected_road_ids, triggering_drain_ids
        """
        return await self._run(
            QUERIES.CASCADE_FROM_DRAIN,
            drain_id=drain_id,
            max_depth=max_depth,
        )

    async def cascade_road_ripple(
        self, road_id: str, hops: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Cascade from a blocked road: spread to adjacent roads → zones.
        Used when an accident or pothole blocks a road segment.
        """
        return await self._run(
            QUERIES.CASCADE_ROAD_RIPPLE, road_id=road_id, hops=hops
        )

    async def cascade_compound_event(
        self, drain_ids: List[str], road_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Compound disaster cascade (multiple drains + multiple roads failing).
        Returns zone-level combined impact.
        """
        return await self._run(
            QUERIES.CASCADE_COMPOUND_EVENT,
            drain_ids=drain_ids,
            road_ids=road_ids,
        )

    # ── Analytics ─────────────────────────────────────────────────────────

    async def drain_centrality(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Drain nodes ranked by in-degree (most fed-into = most critical)."""
        return await self._run(QUERIES.ANALYTICS_DRAIN_CENTRALITY, limit=limit)

    async def road_betweenness_proxy(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Roads with highest adjacency degree — cascade propagation hotspots."""
        return await self._run(
            QUERIES.ANALYTICS_ROAD_BETWEENNESS_PROXY, limit=limit
        )

    async def repair_priority_queue(self, limit: int = 20) -> List[Dict[str, Any]]:
        """
        Infrastructure repair priority queue sorted by composite score:
            score = (1 - surface_condition) × contribution_pct × (adv / 100k)
        """
        return await self._run(
            QUERIES.ANALYTICS_REPAIR_PRIORITY, limit=limit
        )

    async def high_risk_zones(self) -> List[Dict[str, Any]]:
        """
        All zones ranked by compound_risk_score
        (combines poor road surface + high drain fill).
        """
        return await self._run(QUERIES.ANALYTICS_HIGH_RISK_ZONES)

    async def graph_summary(self) -> Dict[str, Any]:
        """Node and edge counts across the entire knowledge graph."""
        results = await self._run(QUERIES.ANALYTICS_GRAPH_SUMMARY)
        return results[0] if results else {}
