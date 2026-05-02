from pydantic import BaseModel, Field
from typing import Optional, List
from enum import Enum

class IncidentType(str, Enum):
    POTHOLE = "pothole"
    WATERLOGGING = "waterlogging"
    ACCIDENT = "accident"
    SENSOR_ALERT = "sensor_alert"

class WeatherCondition(str, Enum):
    CLEAR = "clear"
    RAIN = "rain"
    HEAVY_RAIN = "heavy_rain"
    SNOW = "snow"

class SeverityLabel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class SeverityFeatureRequest(BaseModel):
    incident_type: IncidentType
    photo_embedding: Optional[List[float]] = Field(None, description="Optional CLIP vector (e.g., 512-d)")
    location_risk_score: float = Field(0.0, ge=0.0, le=1.0)
    time_of_day: int = Field(..., ge=0, le=23, description="Hour of the day 0-23")
    weather_condition: WeatherCondition

class SeverityPrediction(BaseModel):
    label: SeverityLabel
    confidence: float = Field(..., ge=0.0, le=1.0)
