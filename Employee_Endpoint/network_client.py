"""Network courier module for the endpoint.

This module is responsible for beaconing telemetry back to the centralized
admin server. It intentionally wraps HTTP exceptions so that if the backend
is offline, the endpoint service does not crash and fail.
"""

import json
import requests

class EndpointCourier:
    def __init__(self, base_url: str = "http://127.0.0.1:8000/api/agent"):
        self.base_url = base_url

    def register_agent(self, hostname: str, ip_address: str, os_version: str) -> int | None:
        """Register the endpoint with the backend to receive an agent ID."""
        payload = {
            "hostname": hostname,
            "ip_address": ip_address,
            "os_version": os_version
        }
        try:
            response = requests.post(f"{self.base_url}/register", json=payload, timeout=5)
            response.raise_for_status()
            return response.json().get("id")
        except requests.exceptions.RequestException as e:
            err_msg = e.response.text if hasattr(e, 'response') and e.response else str(e)
            print(f"[!] Network Error during register_agent: {err_msg}")
            return None

    def upload_telemetry(self, agent_id: int, event_type: str, data_dict: dict) -> bool:
        """Upload JSON-stringified telemetry matching the LogCreate schema."""
        payload = {
            "event_type": event_type,
            "event_data": json.dumps(data_dict)
        }
        try:
            response = requests.post(f"{self.base_url}/upload/logs/{agent_id}", json=payload, timeout=5)
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            err_msg = e.response.text if hasattr(e, 'response') and e.response else str(e)
            print(f"[!] Network Error during upload_telemetry: {err_msg}")
            return False

    def poll_beacon(self, agent_id: int) -> list[str]:
        """Poll the backend for pending commands."""
        try:
            response = requests.post(f"{self.base_url}/beacon/{agent_id}", timeout=5)
            response.raise_for_status()
            # The backend returns a list of CommandResponse objects: [{"id": 1, "command_string": "kill 4042"}]
            commands = response.json()
            return [cmd.get("command_string") for cmd in commands if "command_string" in cmd]
        except requests.exceptions.RequestException as e:
            err_msg = e.response.text if hasattr(e, 'response') and e.response else str(e)
            print(f"[!] Network Error during poll_beacon: {err_msg}")
            return []
