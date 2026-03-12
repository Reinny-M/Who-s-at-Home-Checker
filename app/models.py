from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from .database import Base

class Person(Base):
    __tablename__ = "people"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    is_home = Column(Boolean, default=False)
    last_seen = Column(DateTime, default=datetime.utcnow)
    
    devices = relationship("Device", back_populates="owner")
    logs = relationship("PresenceLog", back_populates="person")

class Device(Base):
    __tablename__ = "devices"

    # Refactor: IP is now the unique identifier for tracking presence
    # (Users requested removing MAC dependency)
    id = Column(Integer, primary_key=True, index=True)
    ip_address = Column(String, unique=True, index=True, nullable=False)
    mac_address = Column(String, nullable=True) # Optional/Info only
    hostname = Column(String, nullable=True)
    label = Column(String, nullable=True)
    last_seen = Column(DateTime, nullable=True) # Check logic handles None
    
    person_id = Column(Integer, ForeignKey("people.id"), nullable=True)
    owner = relationship("Person", back_populates="devices")

class PresenceLog(Base):
    __tablename__ = "presence_logs"

    id = Column(Integer, primary_key=True, index=True)
    person_id = Column(Integer, ForeignKey("people.id"))
    event_type = Column(String) # "ARRIVED", "DEPARTED"
    timestamp = Column(DateTime, default=datetime.utcnow)

    person = relationship("Person", back_populates="logs")

class ScanLog(Base):
    __tablename__ = "scan_logs"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    status = Column(String) # "SUCCESS", "ERROR"
    devices_found = Column(Integer)
    duration_ms = Column(Integer, nullable=True)
    message = Column(String, nullable=True)

class Settings(Base):
    __tablename__ = "settings"
    
    key = Column(String, primary_key=True, index=True)
    value = Column(String, nullable=False)
