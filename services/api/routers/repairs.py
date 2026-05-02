from typing import Optional, Any
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from ..auth import current_authority_user, get_async_session
from ..models import Incident, RepairAssignment, User
from ..schemas.repair import RepairAssignmentCreate, RepairAssignmentRead, WorkOrderCard, PaginatedWorkOrders
from ..routers.reroute import get_neo4j_driver

router = APIRouter()

HIGH_RISK_ZONES_QUERY = """
MATCH (tz:TrafficZone)
OPTIONAL MATCH (rs:RoadSegment {zone_id: tz.id})
WITH tz, avg(rs.surface_condition) AS avg_road_condition
OPTIONAL MATCH (dn:DrainNode {zone_id: tz.id})
WITH tz, avg_road_condition, avg(dn.current_fill_pct) AS avg_drain_fill
WITH tz, ((1.0 - coalesce(avg_road_condition, 0.5)) * 0.5 + coalesce(avg_drain_fill, 0.5) * 0.5) AS compound_risk
RETURN tz.id AS zone_id, compound_risk
"""

@router.get("/queue", response_model=PaginatedWorkOrders)
async def get_repair_queue(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: User = Depends(current_authority_user),
    session: AsyncSession = Depends(get_async_session),
    driver=Depends(get_neo4j_driver)
) -> Any:
    """
    Returns open incidents ranked by a composite priority score.
    Score = (severity * 0.4) + (cascade_risk * 0.35) + (time_since_report * 0.25).
    """
    now = datetime.now(timezone.utc)
    
    # 1. Fetch zone risks from Neo4j
    zone_risks = {}
    async with driver.session() as neo4j_session:
        result = await neo4j_session.run(HIGH_RISK_ZONES_QUERY)
        async for record in result:
            zone_risks[record["zone_id"]] = record["compound_risk"]
            
    # 2. Fetch all non-resolved incidents
    query = select(Incident).where(Incident.status != "resolved")
    result = await session.execute(query)
    incidents = result.scalars().all()
    
    # 3. Fetch existing assignments
    incident_ids = [inc.id for inc in incidents]
    assignments = {}
    if incident_ids:
        assign_query = select(RepairAssignment).where(RepairAssignment.incident_id.in_(incident_ids))
        assign_result = await session.execute(assign_query)
        for assign in assign_result.scalars().all():
            assignments[assign.incident_id] = assign
            
    # 4. Compute scores and build WorkOrderCards
    work_orders = []
    for inc in incidents:
        cascade_risk = zone_risks.get(inc.zone_id, 0.0)
        
        inc_created = inc.created_at
        if inc_created.tzinfo is None:
            inc_created = inc_created.replace(tzinfo=timezone.utc)
            
        hours_since = (now - inc_created).total_seconds() / 3600.0
        normalized_time = min(1.0, hours_since / 72.0)
        
        composite_score = (inc.severity * 0.4) + (cascade_risk * 0.35) + (normalized_time * 0.25)
        assign = assignments.get(inc.id)
        
        work_orders.append(WorkOrderCard(
            incident_id=inc.id,
            incident_type=inc.type,
            severity=inc.severity,
            description=inc.description,
            lat=inc.lat,
            lon=inc.lon,
            photo_url=inc.photo_url,
            zone_id=inc.zone_id,
            status=inc.status,
            created_at=inc.created_at,
            cascade_risk_score=round(cascade_risk, 4),
            time_since_report_hours=round(hours_since, 2),
            composite_score=round(composite_score, 4),
            assignment_id=assign.id if assign else None,
            crew_id=assign.crew_id if assign else None,
            eta=assign.eta if assign else None
        ))
        
    # 5. Sort by composite score descending
    work_orders.sort(key=lambda x: x.composite_score, reverse=True)
    
    # 6. Paginate
    total = len(work_orders)
    start = (page - 1) * size
    end = start + size
    paginated_items = work_orders[start:end]
    
    return PaginatedWorkOrders(
        items=paginated_items,
        total=total,
        page=page,
        size=size
    )

@router.patch("/{incident_id}/assign", response_model=RepairAssignmentRead)
async def assign_repair_crew(
    incident_id: int,
    assignment_in: RepairAssignmentCreate,
    user: User = Depends(current_authority_user),
    session: AsyncSession = Depends(get_async_session)
) -> Any:
    """
    Assigns a repair crew to an incident. Updates incident status to IN_PROGRESS.
    """
    inc_result = await session.execute(select(Incident).where(Incident.id == incident_id))
    incident = inc_result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
        
    crew_result = await session.execute(select(User).where(User.id == assignment_in.crew_id))
    crew = crew_result.scalar_one_or_none()
    if not crew:
        raise HTTPException(status_code=404, detail="Crew user not found")
        
    assign_result = await session.execute(select(RepairAssignment).where(RepairAssignment.incident_id == incident_id))
    assignment = assign_result.scalar_one_or_none()
    
    if assignment:
        assignment.crew_id = assignment_in.crew_id
        assignment.eta = assignment_in.eta
        assignment.status = "assigned"
    else:
        assignment = RepairAssignment(
            incident_id=incident_id,
            crew_id=assignment_in.crew_id,
            eta=assignment_in.eta,
            status="assigned"
        )
        session.add(assignment)
        
    if incident.status == "open":
        incident.status = "in_progress"
        
    await session.commit()
    await session.refresh(assignment)
    
    return assignment
