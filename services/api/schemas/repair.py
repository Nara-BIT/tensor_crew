from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

class RepairAssignmentCreate(BaseModel):
    crew_id: int
    eta: datetime

class RepairAssignmentRead(BaseModel):
    id: int
    incident_id: int
    crew_id: int
    status: str
    assigned_at: datetime
    eta: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class WorkOrderCard(BaseModel):
    incident_id: int
    incident_type: str
    severity: float
    description: Optional[str]
    lat: Optional[float]
    lon: Optional[float]
    photo_url: Optional[str]
    zone_id: Optional[str]
    status: str
    created_at: datetime
    
    cascade_risk_score: float = 0.0
    time_since_report_hours: float
    composite_score: float
    
    assignment_id: Optional[int] = None
    crew_id: Optional[int] = None
    eta: Optional[datetime] = None

class PaginatedWorkOrders(BaseModel):
    items: List[WorkOrderCard]
    total: int
    page: int
    size: int
