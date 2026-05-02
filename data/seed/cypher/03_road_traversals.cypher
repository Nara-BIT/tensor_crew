-- ============================================================
-- tensor_crew / Neo4j Knowledge Graph
-- cypher/03_road_traversals.cypher
--
-- Road segment network queries: adjacency traversal, rerouting,
-- surface condition ranking, and zone network mapping.
-- ============================================================

// ── Q1: N-hop road neighbourhood (cascade spread radius) ──────────────────────
// Find all roads within 2 ADJACENT_TO hops of a blocked road.
// This is the spread radius for an accident or pothole.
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
ORDER BY hop_distance ASC, neighbour.surface_condition ASC;


// ── Q2: All roads and adjacency within a zone ─────────────────────────────────
// Returns road + adjacency subgraph for one zone — feeds the map dashboard.
MATCH (rs:RoadSegment {zone_id: $zone_id})
OPTIONAL MATCH (rs)-[adj:ADJACENT_TO]->(nbr:RoadSegment {zone_id: $zone_id})
RETURN rs.id                AS road_id,
       rs.name              AS road_name,
       rs.surface_condition AS surface_condition,
       rs.length_m          AS length_m,
       nbr.id               AS adjacent_road_id,
       adj.junction_type    AS junction_type,
       adj.shared_length_m  AS shared_length_m;


// ── Q3: Repair priority queue (worst roads first) ─────────────────────────────
// Composite score = (1 - surface_condition) × contribution × (adv / 100k)
// Higher score = fix me first.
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
LIMIT 20;


// ── Q4: Shortest bypass path between two roads ────────────────────────────────
// Used by the rerouting engine when a road is blocked.
// Returns the shortest ADJACENT_TO path as an ordered list of road IDs.
MATCH path = shortestPath(
    (src:RoadSegment {id: $src_road_id})
    -[:ADJACENT_TO*]->
    (dst:RoadSegment {id: $dst_road_id})
)
RETURN [n IN nodes(path) | n.id]   AS road_id_path,
       [n IN nodes(path) | n.name] AS road_name_path,
       length(path)                AS hops,
       reduce(total = 0, n IN nodes(path) | total + n.length_m) AS total_length_m;


// ── Q5: Roads below surface quality threshold ─────────────────────────────────
// Report: all roads in critical or poor condition across the city.
MATCH (rs:RoadSegment)
WHERE rs.surface_condition <= 0.35
RETURN rs.id                AS node_id,
       rs.name              AS name,
       rs.surface_condition AS surface_condition,
       rs.surface_label     AS surface_label,
       rs.length_m          AS length_m,
       rs.zone_id           AS zone_id
ORDER BY rs.surface_condition ASC
LIMIT 50;


// ── Q6: Roads with highest adjacency degree (cascade hotspots) ────────────────
// Roads connected to the most other roads propagate disruptions the fastest.
MATCH (rs:RoadSegment)-[:ADJACENT_TO]->(nbr:RoadSegment)
RETURN rs.id                AS node_id,
       rs.name              AS name,
       rs.surface_condition AS surface_condition,
       rs.zone_id           AS zone_id,
       count(nbr)           AS adjacency_degree
ORDER BY adjacency_degree DESC
LIMIT 10;


// ── Q7: Visualise road network for a zone ─────────────────────────────────────
// Neo4j Browser: paste and run to see the road adjacency graph for one zone.
MATCH (a:RoadSegment {zone_id: 'TZ-001'})-[r:ADJACENT_TO]->(b:RoadSegment)
RETURN a, r, b;


// ── Q8: All inter-zone arterial connections ───────────────────────────────────
// Arterial roads that bridge between zones — critical backbone of the city.
MATCH (a:RoadSegment {is_arterial: true})-[adj:ADJACENT_TO]->(b:RoadSegment)
WHERE a.zone_id <> b.zone_id
RETURN a.id       AS src_road,
       a.name     AS src_name,
       a.zone_id  AS src_zone,
       b.id       AS dst_road,
       b.name     AS dst_name,
       b.zone_id  AS dst_zone,
       adj.junction_type AS junction_type;
