import json
import asyncio
from typing import List
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from neo4j import AsyncGraphDatabase

from ..schemas.reroute import RerouteRequest, RerouteSuggestion
from ..config import settings
from ..auth import current_authority_user

router = APIRouter()

# Global Neo4j driver cache for the router
_driver = None

async def get_neo4j_driver():
    global _driver
    if _driver is None:
        _driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri, 
            auth=(settings.neo4j_user, settings.neo4j_password)
        )
    return _driver

# Cypher Query: Shortest path avoiding a set of blocked roads
REROUTE_QUERY = """
WITH $blocked_road_ids AS blocked
MATCH (src:RoadSegment {id: $src_road_id})
MATCH (dst:RoadSegment {id: $dst_road_id})
MATCH path = shortestPath((src)-[:ADJACENT_TO*]->(dst))
WHERE NONE(n IN nodes(path) WHERE n.id IN blocked AND n.id <> $src_road_id AND n.id <> $dst_road_id)
RETURN [n IN nodes(path) | n.id] AS path_ids,
       [n IN nodes(path) | n.name] AS path_names,
       reduce(total = 0, n IN nodes(path) | total + n.length_m) AS total_length_m,
       length(path) AS hops
"""

# Cypher Query: Standard shortest path to calculate delay delta
NORMAL_PATH_QUERY = """
MATCH (src:RoadSegment {id: $src_road_id})
MATCH (dst:RoadSegment {id: $dst_road_id})
MATCH path = shortestPath((src)-[:ADJACENT_TO*]->(dst))
RETURN reduce(total = 0, n IN nodes(path) | total + n.length_m) AS total_length_m
"""

@router.post("/", response_model=List[RerouteSuggestion])
async def compute_reroute(
    request: RerouteRequest,
    user=Depends(current_authority_user),
    driver=Depends(get_neo4j_driver)
):
    """
    Given a source, destination, and a list of high-risk blocked road IDs from the cascade engine,
    computes an alternative shortest path using Neo4j Dijkstra graph traversal.
    """
    async with driver.session() as session:
        # Assuming avg city speed is ~40 km/h -> ~666.6 meters/minute
        avg_speed_m_per_min = 666.6
        
        # 1. Fetch original path length (to calculate delay delta)
        orig_result = await session.run(
            NORMAL_PATH_QUERY, 
            src_road_id=request.src_road_id, 
            dst_road_id=request.dst_road_id
        )
        orig_record = await orig_result.single()
        orig_length = orig_record["total_length_m"] if orig_record else 0
        
        # 2. Fetch new path avoiding flagged nodes
        new_result = await session.run(
            REROUTE_QUERY, 
            src_road_id=request.src_road_id, 
            dst_road_id=request.dst_road_id, 
            blocked_road_ids=request.blocked_road_ids
        )
        
        suggestions = []
        async for record in new_result:
            new_length = record["total_length_m"]
            
            # Simple delay estimation based on distance difference
            delay_delta = (new_length - orig_length) / avg_speed_m_per_min if orig_length > 0 else 0.0
            
            suggestions.append(RerouteSuggestion(
                path_ids=record["path_ids"],
                path_names=record["path_names"],
                total_length_m=new_length,
                estimated_delay_delta_minutes=round(delay_delta, 2),
                hops=record["hops"]
            ))
            
        return suggestions

# ---------------------------------------------------------------------------
# WebSocket Manager for Live Updates
# ---------------------------------------------------------------------------

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: dict):
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                pass

manager = ConnectionManager()

@router.websocket("/live")
async def websocket_reroute_updates(websocket: WebSocket):
    """
    WebSocket endpoint that pushes real-time updates when risk scores change.
    The frontend dashboard subscribes to this to auto-reroute emergency vehicles.
    """
    await manager.connect(websocket)
    try:
        # In a production system, this loop would listen to a Kafka topic or Redis PubSub
        # to push actual anomaly events from the ML engine.
        while True:
            # Wait for client to send their current route or zone subscription
            data = await websocket.receive_text()
            payload = json.loads(data)
            
            # Acknowledge subscription
            await websocket.send_json({"event": "subscribed", "data": payload})
            
            # Simulate a push update (for hackathon interactivity)
            await asyncio.sleep(5)
            await websocket.send_json({
                "event": "risk_update",
                "road_id": "RS-015",
                "new_risk_score": 0.89,
                "status": "CRITICAL_BLOCKAGE"
            })
            
    except WebSocketDisconnect:
        manager.disconnect(websocket)
