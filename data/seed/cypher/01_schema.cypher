-- ============================================================
-- tensor_crew / Neo4j Knowledge Graph
-- cypher/01_schema.cypher
--
-- Run once after a fresh Neo4j instance to set up constraints,
-- indexes, and full-text search.  All MERGE operations in the
-- seed script depend on these constraints existing first.
-- ============================================================

// ─── Uniqueness constraints (one per node label) ──────────────────────────────
CREATE CONSTRAINT IF NOT EXISTS FOR (n:RoadSegment) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT IF NOT EXISTS FOR (n:DrainNode)   REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT IF NOT EXISTS FOR (n:TrafficZone) REQUIRE n.id IS UNIQUE;

// ─── Property existence constraints ──────────────────────────────────────────
// Ensure required attributes are always present
CREATE CONSTRAINT IF NOT EXISTS FOR (n:RoadSegment)
    REQUIRE n.name              IS NOT NULL;
CREATE CONSTRAINT IF NOT EXISTS FOR (n:RoadSegment)
    REQUIRE n.surface_condition IS NOT NULL;
CREATE CONSTRAINT IF NOT EXISTS FOR (n:DrainNode)
    REQUIRE n.capacity_liters   IS NOT NULL;
CREATE CONSTRAINT IF NOT EXISTS FOR (n:DrainNode)
    REQUIRE n.current_fill_pct  IS NOT NULL;

// ─── Indexes for cascade engine hot paths ────────────────────────────────────
// fill_pct index: fast lookup of overflowing drains
CREATE INDEX IF NOT EXISTS FOR (d:DrainNode)   ON (d.current_fill_pct);

// surface_condition index: fast repair priority queue
CREATE INDEX IF NOT EXISTS FOR (r:RoadSegment) ON (r.surface_condition);

// zone_id index: fast zone-level aggregations
CREATE INDEX IF NOT EXISTS FOR (d:DrainNode)   ON (d.zone_id);
CREATE INDEX IF NOT EXISTS FOR (r:RoadSegment) ON (r.zone_id);

// avg_daily_vehicles: fast zone risk scoring
CREATE INDEX IF NOT EXISTS FOR (t:TrafficZone) ON (t.avg_daily_vehicles);

// ─── Full-text search (Neo4j 5 syntax) ───────────────────────────────────────
// Enables CALL db.index.fulltext.queryNodes("cityNodeSearch", "Koramangala")
CREATE FULLTEXT INDEX cityNodeSearch IF NOT EXISTS
    FOR (n:RoadSegment|DrainNode|TrafficZone)
    ON EACH [n.name, n.location];

// ─── Show all constraints and indexes ────────────────────────────────────────
SHOW CONSTRAINTS;
SHOW INDEXES;
