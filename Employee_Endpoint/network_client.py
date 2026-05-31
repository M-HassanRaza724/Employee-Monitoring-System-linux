"""Dumb Courier transport layer for the Endpoint.

This module is completely stateless and handles only low-level network I/O status,
HTTP requests, and raw server communication. It carries zero state, does not compute
cryptographic signatures or hashes, and is entirely free of telemetry schema definitions.
"""

from __future__ import annotations
import os
import sys
import time
import socket
import hmac
import hashlib
import logging
import configparser
import requests

logger = logging.getLogger(__name__)


class StaleIdentityError(Exception):
    """Custom exception raised when the backend rejects the agent identity with an HTTP 404."""
    pass

def get_app_dir() -> str:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        # PyInstaller bundled executable directory
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

_CONFIG_PATH: str = os.path.join(get_app_dir(), "_secure_data", "config.ini")

_DEFAULT_SERVER_PORT: int = 8000
_UDP_DISCOVERY_PORT: int = 9999
_UDP_LISTEN_TIMEOUT: float = 15.0
_HEALTH_CHECK_TIMEOUT: float = 3.0

_C2_AUTH_MAGIC: str = "C2_AUTH"
_C2_REPLAY_WINDOW_SECONDS: int = 30
_c2_verified_hostname: str | None = None


# ── Server Discovery Mechanism (Transport Layer) ───────────────────────────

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
    """Cascade resolver: Hashing config.ini Cache -> DNS -> UDP Broadcaster."""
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


# ── The Dumb Courier Class ─────────────────────────────────────────────────

class EndpointCourier:
    """The stateless, synchronous courier for POST/GET payload operations."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url: str | None = base_url

    def set_base_url(self, base_url: str) -> None:
        self.base_url = base_url

    def register_agent(self, registration_payload: dict) -> str | None:
        """Register the endpoint with the backend to receive the secure string ID."""
        url = f"{self.base_url}/api/agent/register"
        logger.info("[Courier] Registering agent at URL: %s", url)
        try:
            response = requests.post(url, json=registration_payload, timeout=10)
            logger.info("[Courier] Registration Response Status: %d", response.status_code)
            response.raise_for_status()
            jwt_token = response.json().get("id")
            return jwt_token
        except requests.exceptions.RequestException as exc:
            logger.error("[Courier] register_agent failed: %s", exc)
            return None

    def upload_log(self, agent_id: str, event_type: str, event_data: str, token: str) -> bool:
        """Synchronously upload a pre-formed single telemetry event log."""
        url = f"{self.base_url}/api/agent/upload/logs/{agent_id}"
        payload = {
            "event_type": event_type,
            "event_data": event_data
        }
        headers = {"Authorization": f"Bearer {token}"}
        logger.info("[Courier] Uploading log (Type: %s) to: %s", event_type, url)
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=10)
            logger.info("[Courier] Upload Log Response Status: %d", response.status_code)
            if response.status_code == 404:
                raise StaleIdentityError("Stale or untrusted agent identity (HTTP 404)")
            return response.status_code in (200, 201)
        except requests.exceptions.RequestException as exc:
            logger.error("[Courier] upload_log failed: %s", exc)
            return False

    def upload_screenshot(self, agent_id: str, file_path: str, token: str) -> bool:
        """Synchronously upload a screen capture tmp file via multipart/form-data."""
        url = f"{self.base_url}/api/agent/upload/screenshot/{agent_id}"
        filename = os.path.basename(file_path)
        headers = {"Authorization": f"Bearer {token}"}
        logger.info("[Courier] Uploading screenshot file: %s to %s", filename, url)
        try:
            with open(file_path, "rb") as fh:
                files = {"file": (filename, fh, "image/jpeg")}
                response = requests.post(url, files=files, headers=headers, timeout=20)
            logger.info("[Courier] Screenshot Upload Response Status: %d", response.status_code)
            if response.status_code == 404:
                raise StaleIdentityError("Stale or untrusted agent identity (HTTP 404)")
            return response.status_code in (200, 201)
        except requests.exceptions.RequestException as exc:
            logger.error("[Courier] upload_screenshot failed: %s", exc)
            return False

    def get_pending_commands(self, agent_id: str, token: str) -> list[dict]:
        """GET all pending remote control commands from backend queue."""
        url = f"{self.base_url}/api/remote-commands/pending"
        params = {"agent_id": agent_id}
        headers = {"Authorization": f"Bearer {token}"}
        logger.info("[Courier] Polling pending commands from: %s", url)
        try:
            response = requests.get(url, params=params, headers=headers, timeout=10)
            logger.info("[Courier] Poll Commands Response Status: %d", response.status_code)
            if response.status_code == 404:
                raise StaleIdentityError("Stale or untrusted agent identity (HTTP 404)")
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as exc:
            logger.error("[Courier] get_pending_commands failed: %s", exc)
            return []

    def submit_command_result(self, command_id: int, result: dict, token: str) -> bool:
        """PATCH a command's structured execution result back to control endpoint."""
        url = f"{self.base_url}/api/remote-commands/{command_id}/result"
        headers = {"Authorization": f"Bearer {token}"}
        logger.info("[Courier] Patching command %d result to: %s", command_id, url)
        try:
            response = requests.patch(url, json=result, headers=headers, timeout=10)
            logger.info("[Courier] Submit Result Response Status: %d", response.status_code)
            if response.status_code == 404:
                raise StaleIdentityError("Stale or untrusted agent identity (HTTP 404)")
            return response.status_code in (200, 201)
        except requests.exceptions.RequestException as exc:
            logger.error("[Courier] submit_command_result failed: %s", exc)
            return False

    def send_beacon(self, agent_id: str, token: str) -> list[dict]:
        """POST heartbeat to update last_seen and get standard commands."""
        url = f"{self.base_url}/api/agent/beacon/{agent_id}"
        headers = {"Authorization": f"Bearer {token}"}
        logger.info("[Courier] Sending active beacon heartbeat to: %s", url)
        try:
            response = requests.post(url, headers=headers, timeout=10)
            logger.info("[Courier] Heartbeat Response Status: %d", response.status_code)
            if response.status_code == 404:
                raise StaleIdentityError("Stale or untrusted agent identity (HTTP 404)")
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as exc:
            logger.error("[Courier] send_beacon heartbeat failed: %s", exc)
            return []

    def send_command_result(self, token: str, signature: str, result_payload: dict) -> bool:
        """Send the result of an executed command back to the admin backend."""
        headers = {
            "Authorization": f"Bearer {token}",
            "X-TPM-Signature": signature
        }
        try:
            response = requests.post(
                f"{self.base_url}/api/agent/command/result",
                json=result_payload,
                headers=headers,
                timeout=10,
            )
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as exc:
            logger.error(f"[Courier] Failed to send command result: {exc}")
            return False
