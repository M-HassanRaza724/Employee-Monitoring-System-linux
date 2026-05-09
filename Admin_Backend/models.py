from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.sql import func
from database import Base

class Agent(Base):
    __tablename__ = "agents"

    id = Column(Integer, primary_key=True, index=True)
    hostname = Column(String, index=True)
    ip_address = Column(String)
    os_version = Column(String)
    # The beacon will update this timestamp so we know who is online
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class Log(Base):
    __tablename__ = "logs"

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(Integer, ForeignKey("agents.id"))
    event_type = Column(String) # e.g., "Keystroke", "Process", "USB"
    event_data = Column(String) # The actual logged text
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

class Command(Base):
    __tablename__ = "commands"

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(Integer, ForeignKey("agents.id"))
    command_string = Column(String) # e.g., "KILL_PROCESS:notepad.exe"
    status = Column(String, default="Pending") # Pending, Executed, Failed