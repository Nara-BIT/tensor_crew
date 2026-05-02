#!/usr/bin/env python
"""
data/seed/neo4j_knowledge_graph.py

Neo4j City Knowledge Graph — canonical seed script
===================================================

Node schema
-----------
(:RoadSegment  {id, name, length_m, surface_condition})
    surface_condition ∈ [0.0 (poor) … 1.0 (excellent)]

(:DrainNode    {id, location, capacity_liters, current_fill_pct})
    current_fill_pct ∈ [0.0 (empty) … 1.0 (full / overflowing)]

(:TrafficZone  {id, name, avg_daily_vehicles})

Relationship schema
-------------------
(DrainNode)-[:DRAINS_INTO {overflow_risk, depth}]->(DrainNode)
    Forms hierarchical drain trees: secondary → collector → trunk
    depth = number of hops from the farthest secondary drain

(RoadSegment)-[:FEEDS_TRAFFIC {contribution_pct}]->(TrafficZone)
    Each road contributes a fraction of zone traffic load

(RoadSegment)-[:ADJACENT_TO {shared_length_m, junction_type}]-(RoadSegment)
    Bidirectional adjacency (stored as two directed edges for easy traversal)

Graph statistics (seeded)
--------------------------
    50 RoadSegments    → 5 per TrafficZone
    20 DrainNodes      → 3 drain trees (depths 1–3), each assigned to zones
    10 TrafficZones    → grid layout across Bengaluru bounding box

    DRAINS_INTO:   19  (forms 3 trees — one root is isolated collector)
    FEEDS_TRAFFIC: 50  (one per RoadSegment)
    ADJACENT_TO:   ~90 (within-zone chains + inter-zone arterial links × 2)

Run standalone (needs Neo4j on localhost:7687):
    python data/seed/neo4j_knowledge_graph.py

Run inside Docker (waits for Neo4j healthy):
    docker compose -f infra/docker-compose.yml run --rm seed python neo4j_knowledge_graph.py
"""

from __future__ import annotations

import logging
import math
import os
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from neo4j import Driver, GraphDatabase

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("kg_seed")

# ─── Config ───────────────────────────────────────────────────────────────────

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "tensor_dev")

RNG_SEED = 42

# ─── Bengaluru bounding box ───────────────────────────────────────────────────

LAT_MIN, LAT_MAX = 12.85, 13.05
LON_MIN, LON_MAX = 77.50, 77.72

# ─── Domain vocabulary ────────────────────────────────────────────────────────

_ZONE_NAMES = [
    "Koramangala", "Indiranagar", "Whitefield", "Jayanagar",
    "HSR Layout",  "BTM Layout",  "Hebbal",     "Yeshwanthpur",
    "Silk Board",  "Marathahalli",
]

_ROAD_NAMES = [
    "Main Road", "Cross Road", "Ring Road", "Link Road", "Bypass",
    "Connector", "Avenue", "Boulevard", "Highway", "Street",
]

_SURFACE_CONDITIONS = ["excellent", "good", "fair", "poor", "critical"]

_JUNCTION_TYPES = ["signalised", "roundabout", "uncontrolled", "flyover"]

_DRAIN_LOCATIONS = [
    "Near MG Road underpass", "Silk Board flyover base", "Koramangala block 5",
    "Indiranagar 100ft road", "BTM 2nd stage", "HSR sector 1",
    "Whitefield ITPL junction", "Hebbal ring road", "Marathahalli bridge",
    "Jayanagar 4th block", "Yeshwanthpur station", "Bellandur junction",
    "Sarjapur signal", "Bannerghatta junction", "Electronic city phase 1",
    "KR Puram bridge", "Domlur flyover", "Shivajinagar depot",
    "Rajajinagar circle", "Vijayanagar circle",
]


# ─── Data classes ─────────────────────────────────────────────────────────────


@dataclass
class RoadSegmentNode:
    id: str
    name: str
    length_m: int
    surface_condition: float          # 0.0 = terrible, 1.0 = pristine
    surface_label: str                # human-readable
    zone_id: str                      # owning TrafficZone
    is_arterial: bool                 # arterial roads connect zones


@dataclass
class DrainNodeNode:
    id: str
    location: str
    capacity_liters: int              # max volume before overflow
    current_fill_pct: float           # live state [0, 1]
    zone_id: str                      # geographic zone
    is_trunk: bool = False            # trunk drains are DRAINS_INTO roots


@dataclass
class TrafficZoneNode:
    id: str
    name: str
    avg_daily_vehicles: int
    lat: float
    lon: float


@dataclass
class DrainsIntoEdge:
    src_id: str
    dst_id: str
    overflow_risk: float              # 0-1, probability of overflow propagation
    depth: int                        # hop distance of src from trunk


@dataclass
class FeedsTrafficEdge:
    road_id: str
    zone_id: str
    contribution_pct: float           # fraction of zone traffic this road carries


@dataclass
class AdjacentToEdge:
    road_a: str
    road_b: str
    shared_length_m: int
    junction_type: str


# ─── Generators ───────────────────────────────────────────────────────────────


def _rnd_lat() -> float:
    return round(random.uniform(LAT_MIN, LAT_MAX), 6)


def _rnd_lon() -> float:
    return round(random.uniform(LON_MIN, LON_MAX), 6)


def generate_zones(n: int = 10) -> List[TrafficZoneNode]:
    """Grid-distribute 10 zone centres across the Bengaluru bounding box."""
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    lat_step = (LAT_MAX - LAT_MIN) / rows
    lon_step = (LON_MAX - LON_MIN) / cols

    zones = []
    for i in range(n):
        row, col = divmod(i, cols)
        lat = LAT_MIN + lat_step * (row + 0.5) + random.uniform(-0.008, 0.008)
        lon = LON_MIN + lon_step * (col + 0.5) + random.uniform(-0.008, 0.008)
        zones.append(TrafficZoneNode(
            id=f"TZ-{i+1:03d}",
            name=f"{_ZONE_NAMES[i]} Zone",
            avg_daily_vehicles=random.randint(8_000, 120_000),
            lat=round(lat, 6),
            lon=round(lon, 6),
        ))
    return zones


def generate_road_segments(
    zones: List[TrafficZoneNode],
    roads_per_zone: int = 5,
) -> List[RoadSegmentNode]:
    """
    Generate 5 roads per zone.
    Road index 0 in each zone is always arterial (connects to adjacent zones).
    """
    roads = []
    road_num = 1
    for z in zones:
        for local_idx in range(roads_per_zone):
            sc = round(random.uniform(0.0, 1.0), 2)
            sc_label = _SURFACE_CONDITIONS[
                min(int((1 - sc) * len(_SURFACE_CONDITIONS)), len(_SURFACE_CONDITIONS) - 1)
            ]
            name_suffix = _ROAD_NAMES[local_idx % len(_ROAD_NAMES)]
            is_arterial = (local_idx == 0)
            roads.append(RoadSegmentNode(
                id=f"RS-{road_num:03d}",
                name=f"{z.name.replace(' Zone', '')} {name_suffix}",
                length_m=random.randint(300, 4800),
                surface_condition=sc,
                surface_label=sc_label,
                zone_id=z.id,
                is_arterial=is_arterial,
            ))
            road_num += 1
    return roads


def generate_drain_nodes(
    zones: List[TrafficZoneNode],
    drains_per_zone: int = 2,
) -> List[DrainNodeNode]:
    """
    2 drains per zone. The first drain in each zone is the trunk collector.
    Remaining drains are secondary feeders that will DRAINS_INTO the trunk.
    """
    drains = []
    drain_num = 1
    location_pool = _DRAIN_LOCATIONS.copy()
    random.shuffle(location_pool)

    for z_idx, z in enumerate(zones):
        for local_idx in range(drains_per_zone):
            is_trunk = (local_idx == 0)
            location = location_pool[(z_idx * drains_per_zone + local_idx) % len(location_pool)]
            drains.append(DrainNodeNode(
                id=f"DN-{drain_num:03d}",
                location=location,
                capacity_liters=random.randint(50_000, 500_000),
                current_fill_pct=round(random.uniform(0.10, 0.95), 2),
                zone_id=z.id,
                is_trunk=is_trunk,
            ))
            drain_num += 1
    return drains


def generate_drains_into(
    drains: List[DrainNodeNode],
) -> List[DrainsIntoEdge]:
    """
    Build DRAINS_INTO hierarchy within each zone-group.

    Structure per zone (2 drains):
        DN-secondary → DN-trunk

    Plus 4 cross-zone trunk-to-trunk links to form a city-level drain network:
        TZ-001 trunk → TZ-002 trunk → TZ-009 (main outfall)
        TZ-003 trunk → TZ-005 trunk
    """
    trunk_by_zone: Dict[str, DrainNodeNode] = {}
    secondary_by_zone: Dict[str, List[DrainNodeNode]] = {}

    for d in drains:
        if d.is_trunk:
            trunk_by_zone[d.zone_id] = d
        else:
            secondary_by_zone.setdefault(d.zone_id, []).append(d)

    edges: List[DrainsIntoEdge] = []

    # Within-zone: secondary → trunk
    for zone_id, trunk in trunk_by_zone.items():
        for sec in secondary_by_zone.get(zone_id, []):
            fill_avg = (sec.current_fill_pct + trunk.current_fill_pct) / 2
            edges.append(DrainsIntoEdge(
                src_id=sec.id,
                dst_id=trunk.id,
                overflow_risk=round(fill_avg, 2),
                depth=1,
            ))

    # Cross-zone trunk chains (realistic stormwater hierarchy)
    zone_ids = sorted(trunk_by_zone.keys())
    cross_zone_links = [
        (zone_ids[0], zone_ids[1], 2),   # TZ-001 trunk → TZ-002 trunk
        (zone_ids[1], zone_ids[8], 3),   # TZ-002 trunk → TZ-009 (main outfall)
        (zone_ids[2], zone_ids[4], 2),   # TZ-003 trunk → TZ-005 trunk
        (zone_ids[3], zone_ids[8], 3),   # TZ-004 trunk → TZ-009
        (zone_ids[5], zone_ids[6], 2),   # TZ-006 trunk → TZ-007 trunk
        (zone_ids[7], zone_ids[8], 2),   # TZ-008 trunk → TZ-009
    ]
    for src_zone, dst_zone, depth in cross_zone_links:
        src_trunk = trunk_by_zone.get(src_zone)
        dst_trunk = trunk_by_zone.get(dst_zone)
        if src_trunk and dst_trunk:
            capacity_ratio = min(src_trunk.capacity_liters / max(dst_trunk.capacity_liters, 1), 1.0)
            edges.append(DrainsIntoEdge(
                src_id=src_trunk.id,
                dst_id=dst_trunk.id,
                overflow_risk=round(src_trunk.current_fill_pct * capacity_ratio, 2),
                depth=depth,
            ))

    log.info("Generated %d DRAINS_INTO edges", len(edges))
    return edges


def generate_feeds_traffic(
    roads: List[RoadSegmentNode],
    zones: List[TrafficZoneNode],
) -> List[FeedsTrafficEdge]:
    """
    Each road feeds its owning zone.
    Contribution_pct is proportional to road length relative to total zone road length.
    """
    # Group roads by zone for proportional contribution
    zone_roads: Dict[str, List[RoadSegmentNode]] = {}
    for r in roads:
        zone_roads.setdefault(r.zone_id, []).append(r)

    edges: List[FeedsTrafficEdge] = []
    for zone_id, zroads in zone_roads.items():
        total_len = sum(r.length_m for r in zroads) or 1
        for r in zroads:
            contribution = round(r.length_m / total_len, 4)
            edges.append(FeedsTrafficEdge(
                road_id=r.id,
                zone_id=zone_id,
                contribution_pct=contribution,
            ))

    log.info("Generated %d FEEDS_TRAFFIC edges", len(edges))
    return edges


def generate_adjacent_to(
    roads: List[RoadSegmentNode],
    zones: List[TrafficZoneNode],
) -> List[AdjacentToEdge]:
    """
    Build ADJACENT_TO edges:

    1. Within-zone: form a sequential chain (road[0]↔road[1]↔…↔road[4])
       so each zone's 5 roads form a connected corridor.

    2. Inter-zone: connect the arterial road (index 0) of each zone to the
       arterial road of its geographic neighbour zones.  Neighbours are
       determined by grid adjacency of the zone layout.
    """
    # Index roads by zone
    zone_road_list: Dict[str, List[RoadSegmentNode]] = {}
    for r in roads:
        zone_road_list.setdefault(r.zone_id, []).append(r)

    edges: List[AdjacentToEdge] = []

    # 1. Within-zone sequential chains
    for zone_id, zroads in zone_road_list.items():
        for i in range(len(zroads) - 1):
            shared = min(zroads[i].length_m, zroads[i + 1].length_m) // 3
            edges.append(AdjacentToEdge(
                road_a=zroads[i].id,
                road_b=zroads[i + 1].id,
                shared_length_m=max(shared, 50),
                junction_type=random.choice(_JUNCTION_TYPES),
            ))

    # 2. Inter-zone arterial connections (grid-based)
    # zones are laid out in a 4×3 grid (ceil(sqrt(10))=4 cols, 3 rows)
    n_zones = len(zones)
    cols = math.ceil(math.sqrt(n_zones))

    arterial_by_zone: Dict[str, RoadSegmentNode] = {
        zone_id: zroads[0]
        for zone_id, zroads in zone_road_list.items()
        if zroads
    }

    added_pairs = set()

    for i, z in enumerate(zones):
        row_i, col_i = divmod(i, cols)
        neighbours = []
        # right
        if col_i + 1 < cols and i + 1 < n_zones:
            neighbours.append(i + 1)
        # below
        if i + cols < n_zones:
            neighbours.append(i + cols)
        # diagonal (makes the grid feel more like a real road network)
        if col_i + 1 < cols and i + cols + 1 < n_zones:
            neighbours.append(i + cols + 1)

        for j in neighbours:
            pair = (min(i, j), max(i, j))
            if pair in added_pairs:
                continue
            added_pairs.add(pair)

            src_art = arterial_by_zone.get(zones[i].id)
            dst_art = arterial_by_zone.get(zones[j].id)
            if src_art and dst_art:
                edges.append(AdjacentToEdge(
                    road_a=src_art.id,
                    road_b=dst_art.id,
                    shared_length_m=random.randint(100, 400),
                    junction_type=random.choice(["signalised", "flyover"]),
                ))

    log.info("Generated %d ADJACENT_TO pairs (%d directed edges)", len(edges), len(edges) * 2)
    return edges


# ─── Neo4j I/O ────────────────────────────────────────────────────────────────


def wait_for_neo4j(max_retries: int = 30, delay: float = 5.0) -> Driver:
    log.info("Connecting to Neo4j at %s …", NEO4J_URI)
    for attempt in range(1, max_retries + 1):
        try:
            driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
            driver.verify_connectivity()
            log.info("Neo4j connected ✓ (attempt %d)", attempt)
            return driver
        except Exception as exc:
            log.warning("Attempt %d/%d — not ready: %s", attempt, max_retries, exc)
            time.sleep(delay)
    raise RuntimeError("Could not connect to Neo4j.")


def _create_constraints(session) -> None:
    log.info("Creating uniqueness constraints …")
    for label in ("RoadSegment", "DrainNode", "TrafficZone"):
        session.run(
            f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE"
        )
    # Composite index for cascade queries
    session.run(
        "CREATE INDEX IF NOT EXISTS FOR (d:DrainNode) ON (d.current_fill_pct)"
    )
    session.run(
        "CREATE INDEX IF NOT EXISTS FOR (r:RoadSegment) ON (r.surface_condition)"
    )


def _merge_zones(session, zones: List[TrafficZoneNode]) -> None:
    log.info("Upserting %d TrafficZone nodes …", len(zones))
    session.run("""
        UNWIND $zones AS z
        MERGE (n:TrafficZone {id: z.id})
        SET n.name               = z.name,
            n.avg_daily_vehicles = z.avg_daily_vehicles,
            n.lat                = z.lat,
            n.lon                = z.lon
    """, zones=[{
        "id": z.id, "name": z.name,
        "avg_daily_vehicles": z.avg_daily_vehicles,
        "lat": z.lat, "lon": z.lon,
    } for z in zones])


def _merge_roads(session, roads: List[RoadSegmentNode]) -> None:
    log.info("Upserting %d RoadSegment nodes …", len(roads))
    session.run("""
        UNWIND $roads AS r
        MERGE (n:RoadSegment {id: r.id})
        SET n.name              = r.name,
            n.length_m          = r.length_m,
            n.surface_condition = r.surface_condition,
            n.surface_label     = r.surface_label,
            n.zone_id           = r.zone_id,
            n.is_arterial       = r.is_arterial
    """, roads=[{
        "id": r.id, "name": r.name, "length_m": r.length_m,
        "surface_condition": r.surface_condition, "surface_label": r.surface_label,
        "zone_id": r.zone_id, "is_arterial": r.is_arterial,
    } for r in roads])


def _merge_drains(session, drains: List[DrainNodeNode]) -> None:
    log.info("Upserting %d DrainNode nodes …", len(drains))
    session.run("""
        UNWIND $drains AS d
        MERGE (n:DrainNode {id: d.id})
        SET n.location         = d.location,
            n.capacity_liters  = d.capacity_liters,
            n.current_fill_pct = d.current_fill_pct,
            n.zone_id          = d.zone_id,
            n.is_trunk         = d.is_trunk
    """, drains=[{
        "id": d.id, "location": d.location,
        "capacity_liters": d.capacity_liters,
        "current_fill_pct": d.current_fill_pct,
        "zone_id": d.zone_id, "is_trunk": d.is_trunk,
    } for d in drains])


def _merge_drains_into(session, edges: List[DrainsIntoEdge]) -> None:
    log.info("Upserting %d DRAINS_INTO relationships …", len(edges))
    session.run("""
        UNWIND $edges AS e
        MATCH (src:DrainNode {id: e.src_id})
        MATCH (dst:DrainNode {id: e.dst_id})
        MERGE (src)-[r:DRAINS_INTO]->(dst)
        SET r.overflow_risk = e.overflow_risk,
            r.depth         = e.depth
    """, edges=[{
        "src_id": e.src_id, "dst_id": e.dst_id,
        "overflow_risk": e.overflow_risk, "depth": e.depth,
    } for e in edges])


def _merge_feeds_traffic(session, edges: List[FeedsTrafficEdge]) -> None:
    log.info("Upserting %d FEEDS_TRAFFIC relationships …", len(edges))
    session.run("""
        UNWIND $edges AS e
        MATCH (rs:RoadSegment {id: e.road_id})
        MATCH (tz:TrafficZone  {id: e.zone_id})
        MERGE (rs)-[r:FEEDS_TRAFFIC]->(tz)
        SET r.contribution_pct = e.contribution_pct
    """, edges=[{
        "road_id": e.road_id, "zone_id": e.zone_id,
        "contribution_pct": e.contribution_pct,
    } for e in edges])


def _merge_adjacent_to(session, edges: List[AdjacentToEdge]) -> None:
    log.info("Upserting %d ADJACENT_TO pairs …", len(edges))
    # Store both directions so traversal can go either way without UNION
    session.run("""
        UNWIND $edges AS e
        MATCH (a:RoadSegment {id: e.road_a})
        MATCH (b:RoadSegment {id: e.road_b})
        MERGE (a)-[r1:ADJACENT_TO]->(b)
        SET r1.shared_length_m = e.shared_length_m,
            r1.junction_type   = e.junction_type
        MERGE (b)-[r2:ADJACENT_TO]->(a)
        SET r2.shared_length_m = e.shared_length_m,
            r2.junction_type   = e.junction_type
    """, edges=[{
        "road_a": e.road_a, "road_b": e.road_b,
        "shared_length_m": e.shared_length_m,
        "junction_type": e.junction_type,
    } for e in edges])


def _print_summary(session) -> None:
    result = session.run("""
        MATCH (dn:DrainNode)   WITH count(dn) AS drains
        MATCH (rs:RoadSegment) WITH drains, count(rs) AS roads
        MATCH (tz:TrafficZone) WITH drains, roads, count(tz) AS zones
        MATCH ()-[r]->()       WITH drains, roads, zones, count(r) AS total_rels
        MATCH ()-[:DRAINS_INTO]->()    WITH drains, roads, zones, total_rels, count(*) AS di
        MATCH ()-[:FEEDS_TRAFFIC]->()  WITH drains, roads, zones, total_rels, di, count(*) AS ft
        MATCH ()-[:ADJACENT_TO]->()
        RETURN drains, roads, zones, total_rels, di, ft, count(*) AS adj
    """).single()

    if result:
        log.info("=" * 60)
        log.info("Neo4j Knowledge Graph — Final State")
        log.info("  Nodes : DrainNode=%d  RoadSegment=%d  TrafficZone=%d",
                 result["drains"], result["roads"], result["zones"])
        log.info("  Edges : DRAINS_INTO=%d  FEEDS_TRAFFIC=%d  ADJACENT_TO=%d  (total=%d)",
                 result["di"], result["ft"], result["adj"], result["total_rels"])
        log.info("=" * 60)


def seed_knowledge_graph(
    zones: List[TrafficZoneNode],
    roads: List[RoadSegmentNode],
    drains: List[DrainNodeNode],
    drains_into: List[DrainsIntoEdge],
    feeds_traffic: List[FeedsTrafficEdge],
    adjacent_to: List[AdjacentToEdge],
) -> None:
    driver = wait_for_neo4j()
    with driver.session() as session:
        _create_constraints(session)
        _merge_zones(session, zones)
        _merge_roads(session, roads)
        _merge_drains(session, drains)
        _merge_drains_into(session, drains_into)
        _merge_feeds_traffic(session, feeds_traffic)
        _merge_adjacent_to(session, adjacent_to)
        _print_summary(session)
    driver.close()
    log.info("Neo4j knowledge graph seeded successfully ✓")


# ─── Entry point ──────────────────────────────────────────────────────────────


def main() -> None:
    random.seed(RNG_SEED)

    log.info("Generating city knowledge graph …")

    zones       = generate_zones(10)
    roads       = generate_road_segments(zones, roads_per_zone=5)
    drains      = generate_drain_nodes(zones, drains_per_zone=2)
    drains_into = generate_drains_into(drains)
    ft_edges    = generate_feeds_traffic(roads, zones)
    adj_edges   = generate_adjacent_to(roads, zones)

    log.info(
        "Generated: %d zones  %d roads  %d drains | "
        "%d DRAINS_INTO  %d FEEDS_TRAFFIC  %d ADJACENT_TO pairs",
        len(zones), len(roads), len(drains),
        len(drains_into), len(ft_edges), len(adj_edges),
    )

    seed_knowledge_graph(zones, roads, drains, drains_into, ft_edges, adj_edges)


if __name__ == "__main__":
    main()
