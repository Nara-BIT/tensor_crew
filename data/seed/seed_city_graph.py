#!/usr/bin/env python
"""
data/seed/seed_city_graph.py

Master Seed Script — populates the city graph into both PostgreSQL and Neo4j.
Alinged with the Neo4j Knowledge Graph schema priority.

PostgreSQL: Relational storage for raw entity attributes.
Neo4j: Knowledge graph for multi-hop cascade propagation.

Node Types:
  - RoadSegment (id, name, length_m, surface_condition)
  - DrainNode (id, location, capacity_liters, current_fill_pct)
  - TrafficZone (id, name, avg_daily_vehicles)

Relationships:
  - DRAINS_INTO (DrainNode -> DrainNode)
  - FEEDS_TRAFFIC (RoadSegment -> TrafficZone)
  - ADJACENT_TO (RoadSegment <-> RoadSegment)
"""

import os
import random
import time
import logging
import psycopg2
from psycopg2.extras import execute_values
from neo4j import GraphDatabase

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("master_seed")

# Environment variables
PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "tensor")
PG_PASSWORD = os.getenv("PG_PASSWORD", "tensor_dev")
PG_DB = os.getenv("PG_DB", "tensor_crew")

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "tensor_dev")

def get_pg_conn():
    for i in range(10):
        try:
            return psycopg2.connect(
                host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASSWORD, dbname=PG_DB
            )
        except Exception as e:
            logger.info(f"Waiting for PostgreSQL... {e}")
            time.sleep(5)
    raise Exception("Could not connect to PostgreSQL")

def get_neo4j_driver():
    for i in range(10):
        try:
            driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
            driver.verify_connectivity()
            return driver
        except Exception as e:
            logger.info(f"Waiting for Neo4j... {e}")
            time.sleep(5)
    raise Exception("Could not connect to Neo4j")

def seed():
    random.seed(42)
    pg_conn = get_pg_conn()
    neo4j_driver = get_neo4j_driver()

    # --- Generate Data ---
    zones = []
    for i in range(1, 11):
        zones.append({
            "id": f"TZ-{i:03d}",
            "name": f"Zone {i}",
            "avg_daily_vehicles": random.randint(10000, 50000)
        })

    roads = []
    for i in range(1, 51):
        zone = zones[(i-1) % 10]
        roads.append({
            "id": f"RS-{i:03d}",
            "name": f"Road {i}",
            "length_m": random.randint(500, 3000),
            "surface_condition": round(random.uniform(0.1, 1.0), 2),
            "zone_id": zone["id"]
        })

    drains = []
    locations = ["North", "South", "East", "West", "Central", "Northeast", "Northwest", "Southeast", "Southwest"]
    for i in range(1, 21):
        drains.append({
            "id": f"DN-{i:03d}",
            "location": f"{random.choice(locations)} Quadrant {i}",
            "capacity_liters": random.randint(100000, 500000),
            "current_fill_pct": round(random.uniform(0.0, 0.8), 2)
        })

    # --- Relationships ---
    # Drain -> Drain (DRAINS_INTO)
    drains_into = []
    for i in range(len(drains) - 1):
        if random.random() > 0.3:
            drains_into.append((drains[i]["id"], drains[i+1]["id"]))

    # Road -> Zone (FEEDS_TRAFFIC)
    feeds_traffic = []
    for r in roads:
        feeds_traffic.append((r["id"], r["zone_id"]))

    # Road <-> Road (ADJACENT_TO)
    adjacent_to = []
    for i in range(len(roads)):
        # connect to next road in zone
        next_idx = (i + 1)
        if next_idx < len(roads) and roads[next_idx]["zone_id"] == roads[i]["zone_id"]:
            adjacent_to.append((roads[i]["id"], roads[next_idx]["id"]))
        
        # sparse cross-zone connections
        if random.random() > 0.95:
            other_idx = random.randint(0, len(roads)-1)
            if other_idx != i:
                adjacent_to.append((roads[i]["id"], roads[other_idx]["id"]))

    # --- PostgreSQL Seed ---
    logger.info("Seeding PostgreSQL...")
    with pg_conn.cursor() as cur:
        # Schema
        cur.execute("DROP TABLE IF EXISTS infrastructure_edges CASCADE;")
        cur.execute("DROP TABLE IF EXISTS road_segments CASCADE;")
        cur.execute("DROP TABLE IF EXISTS drain_nodes CASCADE;")
        cur.execute("DROP TABLE IF EXISTS traffic_zones CASCADE;")

        cur.execute("""
            CREATE TABLE traffic_zones (
                id VARCHAR(20) PRIMARY KEY,
                name TEXT NOT NULL,
                avg_daily_vehicles INTEGER
            );
        """)
        cur.execute("""
            CREATE TABLE road_segments (
                id VARCHAR(20) PRIMARY KEY,
                name TEXT NOT NULL,
                length_m INTEGER,
                surface_condition REAL,
                zone_id VARCHAR(20) REFERENCES traffic_zones(id)
            );
        """)
        cur.execute("""
            CREATE TABLE drain_nodes (
                id VARCHAR(20) PRIMARY KEY,
                location TEXT,
                capacity_liters INTEGER,
                current_fill_pct REAL
            );
        """)

        execute_values(cur, "INSERT INTO traffic_zones (id, name, avg_daily_vehicles) VALUES %s", 
                       [(z["id"], z["name"], z["avg_daily_vehicles"]) for z in zones])
        execute_values(cur, "INSERT INTO road_segments (id, name, length_m, surface_condition, zone_id) VALUES %s", 
                       [(r["id"], r["name"], r["length_m"], r["surface_condition"], r["zone_id"]) for r in roads])
        execute_values(cur, "INSERT INTO drain_nodes (id, location, capacity_liters, current_fill_pct) VALUES %s", 
                       [(d["id"], d["location"], d["capacity_liters"], d["current_fill_pct"]) for d in drains])
        pg_conn.commit()

    # --- Neo4j Seed ---
    logger.info("Seeding Neo4j...")
    with neo4j_driver.session() as session:
        session.run("MATCH (n) DETACH DELETE n")
        session.run("CREATE CONSTRAINT FOR (z:TrafficZone) REQUIRE z.id IS UNIQUE IF NOT EXISTS")
        session.run("CREATE CONSTRAINT FOR (r:RoadSegment) REQUIRE r.id IS UNIQUE IF NOT EXISTS")
        session.run("CREATE CONSTRAINT FOR (d:DrainNode) REQUIRE d.id IS UNIQUE IF NOT EXISTS")

        # Nodes
        session.run("UNWIND $zones AS z CREATE (:TrafficZone {id: z.id, name: z.name, avg_daily_vehicles: z.avg_daily_vehicles})", zones=zones)
        session.run("UNWIND $roads AS r CREATE (:RoadSegment {id: r.id, name: r.name, length_m: r.length_m, surface_condition: r.surface_condition})", roads=roads)
        session.run("UNWIND $drains AS d CREATE (:DrainNode {id: d.id, location: d.location, capacity_liters: d.capacity_liters, current_fill_pct: d.current_fill_pct})", drains=drains)

        # Edges
        session.run("""
            UNWIND $drains_into AS pair
            MATCH (a:DrainNode {id: pair[0]}), (b:DrainNode {id: pair[1]})
            CREATE (a)-[:DRAINS_INTO]->(b)
        """, drains_into=drains_into)

        session.run("""
            UNWIND $feeds_traffic AS pair
            MATCH (r:RoadSegment {id: pair[0]}), (z:TrafficZone {id: pair[1]})
            CREATE (r)-[:FEEDS_TRAFFIC]->(z)
        """, feeds_traffic=feeds_traffic)

        session.run("""
            UNWIND $adjacent_to AS pair
            MATCH (a:RoadSegment {id: pair[0]}), (b:RoadSegment {id: pair[1]})
            CREATE (a)-[:ADJACENT_TO]->(b)
            CREATE (b)-[:ADJACENT_TO]->(a)
        """, adjacent_to=adjacent_to)

    logger.info("Seeding complete!")
    pg_conn.close()
    neo4j_driver.close()

if __name__ == "__main__":
    seed()
