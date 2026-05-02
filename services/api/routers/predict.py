import json
from datetime import datetime, timedelta
from typing import AsyncGenerator
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ..auth import current_active_user
from ..schemas.predict import CascadeRequest, WeatherEvent, ManualTrigger
from services.ml.cascade_model.engine import run_cascade
from services.ml.cascade_model.schemas import TriggerEvent, EventType, SeverityLevel
from services.ml.lstm_forecast.inference import predict
from services.ml.lstm_forecast.schemas import TimeStep

router = APIRouter()

def _generate_mock_sequence() -> list[TimeStep]:
    """Generates a default 4-step sequence if none provided."""
    now = datetime.utcnow()
    return [
        TimeStep(
            timestamp=now - timedelta(hours=i), 
            rainfall_mm=10.0, 
            traffic_density=0.5, 
            incident_count=1
        )
        for i in range(4, 0, -1)
    ]

async def _stream_cascade_predictions(request: CascadeRequest) -> AsyncGenerator[str, None]:
    """Async generator that yields NDJSON chunks for streamable consumption."""
    yield json.dumps({"step": "init", "status": "Parsing trigger event"}) + "\n"
    
    if isinstance(request.event, WeatherEvent):
        trigger = TriggerEvent(
            event_id=f"evt-{int(datetime.utcnow().timestamp())}",
            event_type=EventType.RAINFALL,
            node_id=request.event.zone_id,
            initial_risk_score=min(1.0, request.event.rainfall_mm / 100.0),
            severity=SeverityLevel.HIGH if request.event.rainfall_mm > 50 else SeverityLevel.MEDIUM
        )
    else:
        # It's already a ManualTrigger
        trigger = TriggerEvent(
            event_id=request.event.event_id,
            event_type=request.event.event_type,
            node_id=request.event.node_id,
            initial_risk_score=request.event.initial_risk_score,
            severity=request.event.severity
        )
        
    yield json.dumps({"step": "cascade", "status": "running", "trigger": trigger.model_dump()}) + "\n"
    
    try:
        # Offloaded to a thread-pool internally by the ML engine
        cascade_result = await run_cascade(trigger)
    except Exception as e:
        yield json.dumps({"step": "error", "message": f"Cascade engine failed: {str(e)}"}) + "\n"
        return
        
    affected_nodes = cascade_result.affected_nodes
    
    # Filter for TrafficZones based on our ID convention "TZ-xxx"
    zones = {
        node_id: node_data.risk_score 
        for node_id, node_data in affected_nodes.items() 
        if node_id.startswith("TZ-")
    }
            
    yield json.dumps({"step": "cascade", "status": "completed", "affected_zones_count": len(zones)}) + "\n"
    
    sequence = request.historical_sequence or _generate_mock_sequence()
    final_results = []
    
    for zone_id, cascade_risk in zones.items():
        yield json.dumps({"step": "lstm", "status": f"Forecasting ML impact for {zone_id}"}) + "\n"
        try:
            forecast = await predict(zone_id, sequence)
            # Combine graph-theory cascade risk with LSTM 1h prediction
            lstm_1h_risk = forecast.predictions["1h"].severity_score
            combined_risk = (cascade_risk * 0.6) + (lstm_1h_risk * 0.4)
            
            final_results.append({
                "zone_id": zone_id,
                "cascade_risk": cascade_risk,
                "lstm_1h_risk": lstm_1h_risk,
                "combined_risk": round(combined_risk, 4),
                "time_to_failure_hours": 1 if combined_risk > 0.8 else 3 if combined_risk > 0.5 else 6
            })
        except Exception as e:
            yield json.dumps({"step": "warning", "message": f"LSTM failed for {zone_id} (using fallback): {str(e)}"}) + "\n"
            final_results.append({
                "zone_id": zone_id,
                "cascade_risk": cascade_risk,
                "lstm_1h_risk": 0.0,
                "combined_risk": cascade_risk,
                "time_to_failure_hours": 3
            })
            
    # Rank by highest combined risk
    final_results.sort(key=lambda x: x["combined_risk"], reverse=True)
    
    yield json.dumps({"step": "final", "ranked_zones": final_results}) + "\n"

@router.post("/cascade")
async def run_cascade_endpoint(
    request: CascadeRequest,
    user=Depends(current_active_user)
):
    """
    Triggers the cascade engine and streams back the propagation BFS layers, 
    followed by LSTM ML forecasts via NDJSON (Newline Delimited JSON).
    """
    return StreamingResponse(_stream_cascade_predictions(request), media_type="application/x-ndjson")
