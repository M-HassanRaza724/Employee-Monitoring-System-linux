import time
from dataclasses import dataclass, asdict

@dataclass
class TelemetryLog:
    """
    Represents a single telemetry event collected from the endpoint.
    This model is kept lightweight and uses only standard library components
    to avoid external dependencies on the endpoint.
    """
    agent_id: str
    event_type: str
    payload: dict
    timestamp: float

    def to_dict(self) -> dict:
        """
        Converts the dataclass instance to a dictionary, making it ready
        for JSON serialization in POST requests to the Admin Backend.
        
        Returns:
            dict: The dictionary representation of the telemetry log.
        """
        return asdict(self)

@dataclass
class AgentRegister:
    hostname: str
    ip_address: str
    os_version: str

    def to_dict(self) -> dict:
        return asdict(self)

@dataclass
class LogCreate:
    event_type: str
    event_data: str

    def to_dict(self) -> dict:
        return asdict(self)
