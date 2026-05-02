from pydantic import BaseModel, Field
from typing import List

class RerouteRequest(BaseModel):
    src_road_id: str = Field(..., description="Starting road segment ID")
    dst_road_id: str = Field(..., description="Destination road segment ID")
    blocked_road_ids: List[str] = Field(default_factory=list, description="List of high-risk road IDs to avoid")

class RerouteSuggestion(BaseModel):
    path_ids: List[str] = Field(..., description="Ordered list of RoadSegment IDs making up the route")
    path_names: List[str] = Field(..., description="Human-readable road names for UI display")
    total_length_m: int = Field(..., description="Total length of the alternative route in meters")
    estimated_delay_delta_minutes: float = Field(..., description="Estimated extra time taken compared to the original shortest path")
    hops: int = Field(..., description="Number of segments in the route")
