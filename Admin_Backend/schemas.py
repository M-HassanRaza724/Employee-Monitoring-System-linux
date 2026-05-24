from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from enums import LogEventType, CommandStatus, RemoteCommandStatus, NotificationType
from typing import Any

class HardwareHashes(BaseModel):
    hash_mb: str
    hash_cpu: str
    hash_ssd: str

class AgentRegister(BaseModel):
    hostname: str
    ip_address: str
    os_version: str
    timestamp: float
    hardware_hashes: HardwareHashes
    tpm_public_key: str
    signature: str

class AgentResponse(BaseModel):
    id: str  
    hostname: str
    ip_address: Optional[str] = None
    last_seen: Optional[datetime] = None

    class Config:
        from_attributes = True

class LogCreate(BaseModel):
    event_type: str
    event_data: Any  
    timestamp: Optional[float] = None
    agent_id: Optional[str] = None
    
    class Config:
        extra = 'ignore'
    
class LogResponse(BaseModel):
    id: int
    event_type: str
    event_data: str
    timestamp: datetime

    class Config:
        from_attributes = True

# Used when the React dashboard submits a new command
class CommandCreate(BaseModel):
    agent_id: str
    command_string: str
    status: CommandStatus = CommandStatus.PENDING

# Used to structure the command data
class CommandResponse(BaseModel):
    id: int
    command_string: str
    
    class Config:
        from_attributes = True
        
        
class RemoteCommandIssue(BaseModel):
    """Admin issues a new remote command to an agent."""
    agent_id: str
    command_string: str
    issued_by: str  # Admin's email or username


class RemoteCommandResponse(BaseModel):
    """Returned when listing pending commands or viewing history."""
    id: int
    agent_id: str
    command_string: str
    status: str
    output: str = ""
    error: str = ""
    exit_code: Optional[int] = None
    execution_time_ms: Optional[int] = None
    cwd: Optional[str] = None
    blocked: bool = False
    blocked_reason: Optional[str] = None
    issued_by: str
    issued_at: datetime
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class RemoteCommandResult(BaseModel):
    """Endpoint submits the execution result."""
    output: str = ""
    error: str = ""
    exit_code: int
    execution_time_ms: int = 0
    cwd: str = ""
    blocked: bool = False
    blocked_reason: Optional[str] = None


class RemoteCommandList(BaseModel):
    """Wrapper for list responses."""
    commands: List[RemoteCommandResponse]
    total: int


class NotificationResponse(BaseModel):
    id: int
    message: str
    type: str
    timestamp: datetime
    isRead: bool

    class Config:
        from_attributes = True


class NotificationCreate(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    type: NotificationType
    
    
class GlobalStatsResponse(BaseModel):
    total_employees: int
    online_count: int
    offline_count: int
    total_flagged_processes: int

class EmployeeStatResponse(BaseModel):
    agent_id: str
    hostname: str
    ip_address: str
    flagged_processes_count: int
    is_online: bool
    
class KillProcessRequest(BaseModel):
    agent_id: str

class ProcessBlocklistCreate(BaseModel):
    process_name: str

class ProcessBlocklistResponse(BaseModel):
    id: int
    process_name: str
    added_by: str
    created_at: datetime

    class Config:
        from_attributes = True