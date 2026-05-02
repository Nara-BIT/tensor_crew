-- ============================================================
-- tensor_crew / Neo4j Knowledge Graph
-- cypher/02_drain_traversals.cypher
--
-- Drain network traversal queries used by the cascade engine.
-- All queries are parameterised; replace $param with literal
-- values when testing in the Neo4j browser.
-- ============================================================

// ── Q1: Full drain failure chain from a flooded origin ────────────────────────
// Finds every DrainNode that will overflow downstream when DN-003 floods.
// Replace $drain_id = 'DN-003', $max_depth = 5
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
ORDER BY hop_distance ASC;


// ── Q2: Reverse — who feeds into a given drain? ───────────────────────────────
// Used when a trunk drain is near capacity and we need to find source drains
// to issue pre-emptive alerts.
MATCH path = (feeder:DrainNode)
             -[:DRAINS_INTO*1..$max_depth]->
             (trunk:DrainNode {id: $drain_id})
RETURN DISTINCT
       feeder.id               AS node_id,
       feeder.location         AS location,
       feeder.current_fill_pct AS current_fill_pct,
       length(path)            AS hop_distance
ORDER BY hop_distance ASC;


// ── Q3: All drains currently above a fill threshold ───────────────────────────
// Example: find every drain over 80% full → candidate cascade seeds.
MATCH (d:DrainNode)
WHERE d.current_fill_pct >= 0.80
RETURN d.id               AS node_id,
       d.location         AS location,
       d.capacity_liters  AS capacity_liters,
       d.current_fill_pct AS current_fill_pct,
       d.is_trunk         AS is_trunk,
       d.zone_id          AS zone_id
ORDER BY d.current_fill_pct DESC;


// ── Q4: Zone-level flood risk aggregate ───────────────────────────────────────
// Produces a single risk summary for a zone based on its drain states.
MATCH (d:DrainNode {zone_id: $zone_id})
RETURN $zone_id                        AS zone_id,
       avg(d.current_fill_pct)         AS avg_fill_pct,
       max(d.current_fill_pct)         AS max_fill_pct,
       sum(d.capacity_liters)          AS total_capacity,
       count(d)                        AS drain_count,
       count(CASE WHEN d.current_fill_pct >= 0.85 THEN 1 END) AS critical_count;


// ── Q5: Critical trunk drains (highest in-degree) ─────────────────────────────
// Drains with the most secondary drains feeding into them are the highest-risk
// failure points — one blockage here cascades across the whole subtree.
MATCH (d:DrainNode)<-[:DRAINS_INTO]-(feeder:DrainNode)
RETURN d.id               AS node_id,
       d.location         AS location,
       d.is_trunk         AS is_trunk,
       count(feeder)      AS in_degree,
       d.current_fill_pct AS current_fill_pct,
       d.capacity_liters  AS capacity_liters
ORDER BY in_degree DESC, d.current_fill_pct DESC
LIMIT 10;


// ── Q6: Visualise the entire DRAINS_INTO graph ────────────────────────────────
// For Neo4j Browser: run this to see the full drain hierarchy as a graph.
MATCH (a:DrainNode)-[r:DRAINS_INTO]->(b:DrainNode)
RETURN a, r, b;
