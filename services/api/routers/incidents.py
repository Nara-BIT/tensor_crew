from typing import Optional, Any
from datetime import datetime
from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from ..database import AsyncSessionLocal
from ..models import Incident, User
from ..auth import current_active_user, current_authority_user, get_async_session
from ..schemas.incident import IncidentCreate, IncidentRead, IncidentUpdateStatus, PaginatedIncidents

router = APIRouter()

@router.post("", response_model=IncidentRead, status_code=status.HTTP_201_CREATED)
async def create_incident(
    incident_in: IncidentCreate,
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    """Citizen (or any active user) submits a new incident report."""
    new_incident = Incident(
        **incident_in.model_dump(),
        reported_by_id=user.id,
        status="open",
        created_at=datetime.utcnow()
    )
    session.add(new_incident)
    await session.commit()
    await session.refresh(new_incident)
    return new_incident


@router.get("", response_model=PaginatedIncidents)
async def get_incidents(
    zone_id: Optional[str] = Query(None, description="Filter by TrafficZone ID"),
    severity_min: Optional[float] = Query(None, description="Minimum severity score"),
    status_filter: Optional[str] = Query(None, alias="status", description="Filter by status (open, in_progress, resolved)"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: User = Depends(current_active_user),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    """Get a paginated list of incidents, filterable by zone, severity, and status."""
    query = select(Incident)

    if zone_id:
        query = query.where(Incident.zone_id == zone_id)
    if severity_min is not None:
        query = query.where(Incident.severity >= severity_min)
    if status_filter:
        query = query.where(Incident.status == status_filter)

    # Restrict CITIZEN to only view their own reported incidents
    if user.role == "CITIZEN":
        query = query.where(Incident.reported_by_id == user.id)

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = await session.scalar(count_query) or 0

    # Paginate
    query = query.order_by(Incident.created_at.desc()).offset((page - 1) * size).limit(size)
    result = await session.execute(query)
    items = result.scalars().all()

    return PaginatedIncidents(
        items=items,
        total=total,
        page=page,
        size=size
    )


@router.patch("/{incident_id}/status", response_model=IncidentRead)
async def update_incident_status(
    incident_id: int,
    status_update: IncidentUpdateStatus,
    user: User = Depends(current_authority_user),
    session: AsyncSession = Depends(get_async_session),
) -> Any:
    """Authority updates the status of an incident."""
    result = await session.execute(select(Incident).where(Incident.id == incident_id))
    incident = result.scalar_one_or_none()

    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    incident.status = status_update.status
    if incident.status == "resolved" and not incident.resolved_at:
        incident.resolved_at = datetime.utcnow()
    
    await session.commit()
    await session.refresh(incident)
    return incident
