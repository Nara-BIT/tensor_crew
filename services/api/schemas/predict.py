from typing import Optional, List, Union
from pydantic import BaseModel, Field
from services.ml.cascade_model.schemas import EventType, SeverityLevel
from services.ml.lstm_forecast.schemas import TimeStep

class WeatherEvent(BaseModel):
    rainfall_mm: float = Field(..., description="Rainfall intensity in mm")
    zone_id: str = Field(..., description="Origin TrafficZone or DrainNode ID")

class ManualTrigger(BaseModel):
    event_id: str
    event_type: EventType
    node_id: str
    initial_risk_score: float
    severity: SeverityLevel

class CascadeRequest(BaseModel):
    event: Union[WeatherEvent, ManualTrigger]
    historical_sequence: Optional[List[TimeStep]] = Field(None, description="Historical data for LSTM. If omitted, mock data is used.")
