from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime, Text, Boolean
from sqlalchemy.orm import relationship
from fastapi_users.db import SQLAlchemyBaseUserTable
from .database import Base

class User(SQLAlchemyBaseUserTable[int], Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    # email, hashed_password, is_active, is_superuser, is_verified are provided by SQLAlchemyBaseUserTable
    role = Column(String(20), nullable=False, default="CITIZEN") # 'CITIZEN', 'AUTHORITY', 'REPAIR_CREW'
    full_name = Column(String(100))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)

class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True, index=True)
    type = Column(String(40), nullable=False) # pothole, waterlogging, accident
    severity = Column(Float, nullable=False, default=0.0)
    description = Column(Text)
    lat = Column(Float)
    lon = Column(Float)
    photo_url = Column(String(255))
    zone_id = Column(String(20), ForeignKey("traffic_zones.id"))
    status = Column(String(20), default='open') # open, in_progress, resolved
    reported_by_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    resolved_at = Column(DateTime(timezone=True))

    reporter = relationship("User")

class RepairAssignment(Base):
    __tablename__ = "repair_assignments"
    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    crew_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String(20), default='assigned') # assigned, en_route, working, completed
    assigned_at = Column(DateTime(timezone=True), default=datetime.utcnow)
    eta = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))

    incident = relationship("Incident")
    crew = relationship("User")

class SensorReading(Base):
    __tablename__ = "sensor_readings"
    id = Column(Integer, primary_key=True, index=True)
    sensor_id = Column(String(40), index=True, nullable=False)
    type = Column(String(20), nullable=False) # water_level, traffic_flow
    value = Column(Float, nullable=False)
    lat = Column(Float)
    lon = Column(Float)
    timestamp = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)

class WeatherEvent(Base):
    __tablename__ = "weather_events"
    id = Column(Integer, primary_key=True, index=True)
    zone_id = Column(String(20), index=True, nullable=False) # e.g. "CITY_WIDE" or "TZ-001"
    rainfall_mm = Column(Float, nullable=False)
    weather_condition = Column(String(50)) # clear, rain, snow, etc.
    timestamp = Column(DateTime(timezone=True), default=datetime.utcnow, index=True)

# ─── Infrastructure nodes (seeded externally, defined here for Alembic awareness)
class TrafficZone(Base):
    __tablename__ = "traffic_zones"
    id = Column(String(20), primary_key=True)
    name = Column(Text, nullable=False)
    avg_daily_vehicles = Column(Integer)

class RoadSegment(Base):
    __tablename__ = "road_segments"
    id = Column(String(20), primary_key=True)
    name = Column(Text, nullable=False)
    length_m = Column(Integer)
    surface_condition = Column(Float)
    zone_id = Column(String(20), ForeignKey("traffic_zones.id"))

class DrainNode(Base):
    __tablename__ = "drain_nodes"
    id = Column(String(20), primary_key=True)
    location = Column(Text)
    capacity_liters = Column(Integer)
    current_fill_pct = Column(Float)
