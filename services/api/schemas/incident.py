from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field

class IncidentBase(BaseModel):
    type: str = Field(..., description="Type of incident: pothole, waterlogging, accident")
    severity: float = Field(0.0, description="Severity score from 0.0 to 1.0")
    description: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    photo_url: Optional[str] = None
    zone_id: Optional[str] = None

class IncidentCreate(IncidentBase):
    pass

class IncidentUpdateStatus(BaseModel):
    status: str = Field(..., description="Status: open, in_progress, resolved")

class IncidentRead(IncidentBase):
    id: int
    status: str
    reported_by_id: Optional[int]
    created_at: datetime
    resolved_at: Optional[datetime]

    class Config:
        from_attributes = True

class PaginatedIncidents(BaseModel):
    items: List[IncidentRead]
    total: int
    page: int
    size: int
