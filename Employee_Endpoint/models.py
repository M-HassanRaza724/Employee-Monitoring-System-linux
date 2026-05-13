from dataclasses import dataclass, asdict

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
