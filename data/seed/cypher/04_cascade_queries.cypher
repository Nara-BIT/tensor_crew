-- ============================================================
-- tensor_crew / Neo4j Knowledge Graph
-- cypher/04_cascade_queries.cypher
--
-- Multi-hop, cross-entity cascade simulation queries.
-- These power the cascade engine's graph-backed propagation
-- and supplement the NetworkX BFS for Neo4j-resident state.
-- ============================================================

// ── Q1: Full cascade from a single drain overflow ─────────────────────────────
// Step 1: collect all downstream drains (up to $max_depth hops)
// Step 2: find all roads in those drain zones
// Step 3: return impacted traffic zones ranked by contribution
//
// This is the primary cascade entry-point for rain/flood events.
MATCH drain_path = (origin:DrainNode {id: $drain_id})
                   -[:DRAINS_INTO*1..$max_depth]->
                   (downstream:DrainNode)
WITH collect(DISTINCT downstream) + [origin] AS all_drains
UNWIND all_drains AS dn
MATCH (rs:RoadSegment {zone_id: dn.zone_id})
      -[ft:FEEDS_TRAFFIC]->
      (tz:TrafficZone)
RETURN tz.id                            AS zone_id,
       tz.name                          AS zone_name,
       tz.avg_daily_vehicles            AS avg_daily_vehicles,
       count(DISTINCT rs)               AS affected_roads,
       round(sum(ft.contribution_pct), 4) AS total_contribution,
       collect(DISTINCT rs.id)          AS affected_road_ids,
       collect(DISTINCT dn.id)          AS triggering_drain_ids
ORDER BY total_contribution DESC;


// ── Q2: Road blockage ripple → adjacent roads → zones ─────────────────────────
// Used when an accident or infrastructure failure blocks a road.
// Finds adjacent roads within $hops steps, then maps them to zones.
MATCH adj_path = (blocked:RoadSegment {id: $road_id})
                 -[:ADJACENT_TO*1..$hops]->
                 (nearby:RoadSegment)
WITH blocked, collect(DISTINCT nearby) + [blocked] AS all_roads
UNWIND all_roads AS rs
MATCH (rs)-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone)
RETURN tz.id                              AS zone_id,
       tz.name                            AS zone_name,
       collect(DISTINCT rs.id)            AS affected_road_ids,
       round(sum(ft.contribution_pct), 4) AS total_contribution,
       tz.avg_daily_vehicles              AS avg_daily_vehicles
ORDER BY total_contribution DESC;


// ── Q3: Compound disaster cascade (drains + roads simultaneously) ─────────────
// Handles scenarios like: heavy rainfall floods N drains AND an accident
// blocks M roads at the same time.
// Returns combined zone impact.
UNWIND $drain_ids AS did
MATCH (dn:DrainNode {id: did})
MATCH (drain_road:RoadSegment {zone_id: dn.zone_id})
      -[ft1:FEEDS_TRAFFIC]->(tz1:TrafficZone)
WITH collect({
    zone_id:   tz1.id,
    zone_name: tz1.name,
    adv:       tz1.avg_daily_vehicles,
    contrib:   ft1.contribution_pct
}) AS drain_impacts

UNWIND $road_ids AS rid
MATCH (blocked:RoadSegment {id: rid})-[ft2:FEEDS_TRAFFIC]->(tz2:TrafficZone)
WITH drain_impacts, collect({
    zone_id:   tz2.id,
    zone_name: tz2.name,
    adv:       tz2.avg_daily_vehicles,
    contrib:   ft2.contribution_pct
}) AS road_impacts

WITH drain_impacts + road_impacts AS all_impacts
UNWIND all_impacts AS impact
RETURN impact.zone_id                     AS zone_id,
       impact.zone_name                   AS zone_name,
       max(impact.adv)                    AS avg_daily_vehicles,
       round(sum(impact.contrib), 4)      AS combined_contribution
ORDER BY combined_contribution DESC;


// ── Q4: Zone disruption score (weighted by road surface degradation) ──────────
// For each zone, compute disruption = sum(contribution × road_degradation)
// where road_degradation = 1 - surface_condition
UNWIND $road_ids AS rid
MATCH (rs:RoadSegment {id: rid})-[ft:FEEDS_TRAFFIC]->(tz:TrafficZone)
WITH tz,
     sum(ft.contribution_pct * (1 - coalesce(rs.surface_condition, 0.5))) AS raw_score,
     tz.avg_daily_vehicles AS adv
RETURN tz.id                                AS zone_id,
       tz.name                              AS zone_name,
       round(raw_score, 4)                  AS disruption_score,
       round(raw_score * adv / 1000.0, 1)  AS estimated_delayed_vehicles
ORDER BY disruption_score DESC;


// ── Q5: Emergency SOS corridor finder ─────────────────────────────────────────
// Given a set of blocked roads, find the best remaining route (highest
// surface_condition) between two zones using only unblocked arterials.
WITH $blocked_road_ids AS blocked
MATCH (src_zone:TrafficZone {id: $src_zone_id})<-[:FEEDS_TRAFFIC]-(start:RoadSegment)
WHERE NOT start.id IN blocked AND start.is_arterial = true
MATCH (dst_zone:TrafficZone {id: $dst_zone_id})<-[:FEEDS_TRAFFIC]-(goal:RoadSegment)
WHERE NOT goal.id IN blocked AND goal.is_arterial = true
MATCH path = shortestPath((start)-[:ADJACENT_TO*]->(goal))
WHERE NONE(n IN nodes(path) WHERE n.id IN blocked)
RETURN [n IN nodes(path) | n.id]                  AS road_path,
       [n IN nodes(path) | n.name]                AS road_names,
       length(path)                                AS hops,
       reduce(s=0, n IN nodes(path) | s + n.length_m) AS total_length_m,
       reduce(s=0.0, n IN nodes(path) | s + n.surface_condition) / length(path)
           AS avg_surface_condition
ORDER BY avg_surface_condition DESC
LIMIT 3;


// ── Q6: Cascade risk score per zone (for heatmap rendering) ──────────────────
// Returns a per-zone risk score combining drain fill AND road degradation.
// This is the "city heatmap" query — called every 30s by the dashboard.
MATCH (tz:TrafficZone)
OPTIONAL MATCH (rs:RoadSegment {zone_id: tz.id})-[ft:FEEDS_TRAFFIC]->(tz)
WITH tz,
     avg(coalesce(rs.surface_condition, 0.5))       AS avg_road_condition,
     avg(ft.contribution_pct * (1 - coalesce(rs.surface_condition, 0.5))) AS road_risk
OPTIONAL MATCH (dn:DrainNode {zone_id: tz.id})
WITH tz, avg_road_condition, road_risk,
     avg(coalesce(dn.current_fill_pct, 0.0))        AS avg_drain_fill
WITH tz,
     // compound_risk: 50% drain state + 50% road degradation
     (coalesce(avg_drain_fill, 0.0) * 0.5 + coalesce(road_risk, 0.0) * 0.5) AS compound_risk
RETURN tz.id                        AS zone_id,
       tz.name                      AS zone_name,
       tz.avg_daily_vehicles        AS avg_daily_vehicles,
       tz.lat                       AS lat,
       tz.lon                       AS lon,
       round(compound_risk, 4)      AS compound_risk_score
ORDER BY compound_risk_score DESC;
