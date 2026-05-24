from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Boolean,Enum as SQLEnum
from sqlalchemy.sql import func
from database import Base
from enums import LogEventType, CommandStatus, RemoteCommandStatus, NotificationType
import uuid


class Agent(Base):
    __tablename__ = "agents"

    # Generate a unique String ID automatically (Acts as the session token)
    id = Column(String, primary_key=True, index=True, default=lambda: str(uuid.uuid4()))
    
    hostname = Column(String, index=True)
    ip_address = Column(String)
    os_version = Column(String)
    
    # The 3-Part Hardware Hash Identity
    hash_mb = Column(String, index=True, nullable=False)
    hash_cpu = Column(String, index=True, nullable=False)
    hash_ssd = Column(String, index=True, nullable=False)
    
    # Cryptographic Trust
    tpm_public_key = Column(String, nullable=False)
    
    last_seen = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

class Log(Base):
    __tablename__ = "logs"
    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(String, ForeignKey("agents.id")) 
    event_type = Column(SQLEnum(LogEventType)) 
    event_data = Column(String)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

class Command(Base):
    __tablename__ = "commands"
    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(String, ForeignKey("agents.id")) 
    command_string = Column(String)
    status = Column(String, default="Pending")
    
class RemoteCommand(Base):
    """
    Stores admin-issued remote shell commands and their results.
    
    This is separate from the existing 'Command' model because:
    1. Remote shell commands carry much more data (output, error, cwd, etc.)
    2. They have a different lifecycle (pending → executing → completed/blocked/failed)
    3. We need full audit trail of who ran what and what happened
    
    Lifecycle:
        pending   → Admin just issued it, waiting for endpoint to pick it up
        executing → Endpoint has picked it up and is running it
        completed → Endpoint executed successfully and sent back output
        blocked   → Endpoint rejected it (command not in allowlist)
        failed    → Endpoint tried but something went wrong (timeout, error)
    """
    __tablename__ = "remote_commands"

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(String, ForeignKey("agents.id"), nullable=False)
    
    # ── The command itself ──
    command_string = Column(String, nullable=False)  # e.g., "dir C:\\Users"
    
    # ── Status lifecycle ──
    status = Column(String, default="pending")  
    # Values: pending, executing, completed, blocked, failed
    
    # ── Execution results (populated by endpoint on completion) ──
    output = Column(String, default="")        # stdout (truncated to 10KB)
    error = Column(String, default="")         # stderr
    exit_code = Column(Integer, nullable=True) # 0 = success, -1 = blocked, etc.
    execution_time_ms = Column(Integer, nullable=True)
    cwd = Column(String, nullable=True)        # Working directory where it ran
    blocked = Column(Integer, default=0)       # SQLite has no Boolean, use 0/1
    blocked_reason = Column(String, nullable=True)
    
    # ── Audit trail ──
    issued_by = Column(String, nullable=False)  # Admin username/email
    issued_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)


class Notification(Base):
    """Admin dashboard notifications shown in the React UI."""
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    message = Column(String, nullable=False)
    type = Column(String, nullable=False)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    is_read = Column(Boolean, default=False, nullable=False)

    @property
    def isRead(self):
        return bool(self.is_read)

    @isRead.setter
    def isRead(self, value):
        self.is_read = bool(value)

class ProcessBlocklist(Base):
    """Dynamic blocklist for processes."""
    __tablename__ = "process_blocklist"

    id = Column(Integer, primary_key=True, index=True)
    process_name = Column(String, index=True, nullable=False)
    added_by = Column(String, nullable=False, default="Admin")
    created_at = Column(DateTime(timezone=True), server_default=func.now())