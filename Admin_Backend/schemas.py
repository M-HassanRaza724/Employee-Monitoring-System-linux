from pydantic import BaseModel
from typing import Optional
from datetime import datetime

# Used when the agent first runs on a new laptop
class AgentRegister(BaseModel):
    hostname: str
    ip_address: str
    os_version: str

# Used by the server to reply to the agent
class AgentResponse(BaseModel):
    id: int
    hostname: str

    class Config:
        from_attributes = True

# Used when the agent sends log data
class LogCreate(BaseModel):
    event_type: str
    event_data: str
    
class LogResponse(BaseModel):
    id: int
    event_type: str
    event_data: str
    timestamp: datetime

    class Config:
        from_attributes = True

# Used when the React dashboard submits a new command
class CommandCreate(BaseModel):
    agent_id: int
    command_string: str

# Used to structure the command data
class CommandResponse(BaseModel):
    id: int
    command_string: str
    
    class Config:
        from_attributes = True