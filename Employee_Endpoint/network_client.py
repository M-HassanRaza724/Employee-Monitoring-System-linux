"""Network courier module for the endpoint."""

from __future__ import annotations
import configparser
import hashlib
import hmac
import json
import logging
import os
import random
import socket
import threading
import time
import queue
from typing import TYPE_CHECKING
import requests

from models import TelemetryLog, LogCreate

logger = logging.getLogger(__name__)

_BEACON_URL = "http://admin-server.local:8000/api/agent/beacon"

_BEACON_BASE_SECONDS: float = 30.0
_BEACON_JITTER_FRACTION: float = 0.20
_BEACON_MIN_SECONDS: float = 5.0

_CONFIG_PATH: str = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "config.ini"
)

_DEFAULT_SERVER_PORT: int = 8000
_UDP_DISCOVERY_PORT: int = 9999
_UDP_LISTEN_TIMEOUT: float = 15.0
_HEALTH_CHECK_TIMEOUT: float = 3.0

_UDP_MAGIC_WORD: str = "C2_SERVER_IP:"
_C2_AUTH_MAGIC: str = "C2_AUTH"
_C2_REPLAY_WINDOW_SECONDS: int = 30
_c2_verified_hostname: str | None = None

def _read_discovery_key() -> str:
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        key = cfg.get("Security", "discovery_key", fallback="").strip()
        if key:
            return key
        logger.warning(
            "[Resolver] C2_AUTH: [Security] discovery_key is empty — "
            "set a real secret in config.ini before deployment."
        )
    except (configparser.Error, OSError) as exc:
        logger.warning("[Resolver] C2_AUTH: Could not read discovery_key — %s.", exc)
    return ""

def _verify_c2_auth_packet(raw_payload: str) -> tuple[str, str] | None:
    parts = raw_payload.split(":")
    if len(parts) != 3:
        return None

    magic, received_sig, payload = parts
    if magic != _C2_AUTH_MAGIC:
        return None

    secret_key = _read_discovery_key()
    if not secret_key:
        return None

    expected_sig = hmac.new(
        key=secret_key.encode("utf-8"),
        msg=payload.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_sig, received_sig):
        return None

    payload_parts = payload.split("|")
    if len(payload_parts) != 3:
        return None

    ts_str, hostname, ip = payload_parts
    try:
        packet_ts = float(ts_str)
    except ValueError:
        return None

    age_seconds = abs(time.time() - packet_ts)
    if age_seconds > _C2_REPLAY_WINDOW_SECONDS:
        return None

    return ip, hostname

def _verify_health(ip: str, port: int = _DEFAULT_SERVER_PORT) -> bool:
    url = f"http://{ip}:{port}/health"
    try:
        resp = requests.get(url, timeout=_HEALTH_CHECK_TIMEOUT)
        return resp.status_code < 400
    except requests.exceptions.RequestException:
        return False

def _read_cached_ip() -> str | None:
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        ip = cfg.get("Discovery", "last_known_ip", fallback=None)
        if ip and ip.strip():
            return ip.strip()
    except (configparser.Error, OSError):
        pass
    return None

def _dns_lookup() -> str | None:
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        hostname = cfg.get("Discovery", "dns_hostname", fallback="admin-server.local").strip()
    except Exception:
        hostname = "admin-server.local"
    try:
        ip = socket.gethostbyname(hostname)
        return ip
    except socket.gaierror:
        pass
    except OSError:
        pass
    return None

def _udp_broadcast_listen() -> str | None:
    sock: socket.socket | None = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(_UDP_LISTEN_TIMEOUT)
        sock.bind(("", _UDP_DISCOVERY_PORT))

        data, (sender_ip, _sender_port) = sock.recvfrom(1024)
        raw_payload = data.decode("utf-8", errors="ignore").strip()

        if raw_payload.startswith(_C2_AUTH_MAGIC + ":"):
            result = _verify_c2_auth_packet(raw_payload)
            if result is not None:
                verified_ip, verified_hostname = result
                global _c2_verified_hostname
                _c2_verified_hostname = verified_hostname
                return verified_ip
            return None
        return sender_ip

    except socket.timeout:
        pass
    except OSError:
        pass
    finally:
        if sock:
            sock.close()
    return None

def _persist_resolved(
    ip: str,
    hostname: str | None = None,
    port: int = _DEFAULT_SERVER_PORT,
) -> None:
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")

        if not cfg.has_section("Discovery"):
            cfg.add_section("Discovery")
        cfg.set("Discovery", "last_known_ip", ip)
        if hostname:
            cfg.set("Discovery", "dns_hostname", hostname)

        if not cfg.has_section("Server"):
            cfg.add_section("Server")
        cfg.set("Server", "url", f"http://{ip}:{port}")

        with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
            cfg.write(fh)
    except OSError:
        pass

def resolve_admin_backend(port: int = _DEFAULT_SERVER_PORT) -> str | None:
    stages: list[tuple[str, object]] = [
        ("config.ini cache", _read_cached_ip),
        ("DNS lookup",       _dns_lookup),
        ("UDP broadcast",    _udp_broadcast_listen),
    ]

    for stage_name, resolver in stages:
        ip = resolver()
        if ip is None:
            continue
        if _verify_health(ip, port):
            _persist_resolved(ip, hostname=_c2_verified_hostname, port=port)
            return f"http://{ip}:{port}"
    return None


class EndpointCourier:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url: str | None = base_url
        self.beacon_url: str = (
            f"{base_url}/api/agent/beacon" if base_url else ""
        )
        self._stop_event: threading.Event = threading.Event()
        self._thread: threading.Thread | None = None
        self.outbound_queue = queue.Queue()

    def set_base_url(self, base_url: str) -> None:
        self.base_url = base_url
        self.beacon_url = f"{base_url}/api/agent/beacon"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._beacon_loop,
            name="EndpointCourierBeacon",
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=timeout)

    def register_agent(self, hostname: str, ip_address: str, os_version: str, hw_hashes: dict, pub_key: str) -> str | None:
        """Register the endpoint with the backend to receive a JWT token."""
        agent_data = {
            "hostname": hostname,
            "ip_address": ip_address,
            "os_version": os_version,
            "hw_hashes": hw_hashes,
            "pub_key": pub_key
        }
        try:
            response = requests.post(f"{self.base_url}/api/agent/register", json=agent_data, timeout=5)
            response.raise_for_status()
            jwt_token = response.json().get("token")
            return jwt_token
        except requests.exceptions.RequestException as exc:
            logger.error(f"[Courier] register_agent failed: {exc}")
            return None

    def enqueue_log(self, token: str, signature: str, telemetry_obj: TelemetryLog):
        try:
            self.outbound_queue.put_nowait((token, signature, telemetry_obj))
        except queue.Full:
            pass

    def _beacon_loop(self) -> None:
        while not self._stop_event.is_set():
            staged: list[tuple[str, str, TelemetryLog]] = []
            while True:
                try:
                    item = self.outbound_queue.get_nowait()
                    staged.append(item)
                except queue.Empty:
                    break

            if staged:
                for token, signature, telemetry_obj in staged:
                    payload = telemetry_obj.to_dict()
                    headers = {
                        "Authorization": f"Bearer {token}",
                        "X-TPM-Signature": signature
                    }
                    try:
                        response = requests.post(
                            self.beacon_url,
                            json=payload,
                            headers=headers,
                            timeout=10,
                        )
                        response.raise_for_status()
                    except requests.exceptions.RequestException as exc:
                        logger.error(f"[Courier] Network error sending log: {exc}")
                        try:
                            self.outbound_queue.put_nowait((token, signature, telemetry_obj))
                        except queue.Full:
                            pass

            sigma = _BEACON_BASE_SECONDS * _BEACON_JITTER_FRACTION
            total_sleep = max(_BEACON_MIN_SECONDS, random.gauss(_BEACON_BASE_SECONDS, sigma))

            elapsed = 0.0
            while elapsed < total_sleep and not self._stop_event.is_set():
                time.sleep(1.0)
                elapsed += 1.0

    def upload_telemetry(self, token: str, signature: str, telemetry_obj: TelemetryLog) -> bool:
        # Legacy method adapting to new structure
        payload = telemetry_obj.to_dict()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-TPM-Signature": signature
        }
        try:
            response = requests.post(
                f"{self.base_url}/api/agent/upload/logs",
                json=payload,
                headers=headers,
                timeout=5,
            )
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            return False

    def poll_beacon(self, token: str) -> list[str]:
        """Poll the backend for pending commands."""
        headers = {"Authorization": f"Bearer {token}"}
        try:
            response = requests.post(
                f"{self.base_url}/api/agent/beacon/poll",
                headers=headers,
                timeout=5,
            )
            response.raise_for_status()
            commands = response.json().get("commands", [])
            return [cmd.get("command_string") for cmd in commands if "command_string" in cmd]
        except requests.exceptions.RequestException as e:
            return []
