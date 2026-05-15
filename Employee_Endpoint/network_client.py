"""Network courier module for the endpoint.

This module is responsible for:
1. Beaconing batched telemetry to the centralized admin server.
2. Receiving and immediately dispatching commands returned by the server
    (e.g., kill a process).

Design decisions:
- A single background daemon thread runs the beacon loop so the main
    service thread is never blocked by network I/O.
- Logs are drained from telemetry_queue and held in a local staging list.
    If the POST fails, every staged log is put() back into the queue so no
    telemetry is silently lost.
- Sleep between beacons uses Gaussian jitter (base=30 s, σ=20% of base)
    to prevent a "thundering herd" if many endpoints restart simultaneously.
"""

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
from typing import TYPE_CHECKING
import requests
from models import AgentRegister, LogCreate

# Import the shared queue and kill-switch from monitoring_core.
# We import lazily inside methods to avoid a circular import at module load
# time (monitoring_core imports nothing from network_client, so this is safe
# to do at the top level here).
import monitoring_core
from models import TelemetryLog

# ---------------------------------------------------------------------------
# Module-level logger
# ---------------------------------------------------------------------------
# Using the standard logging module instead of bare print() so that the
# service_watchdog can attach file handlers and log-level filters.
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Beacon endpoint
# ---------------------------------------------------------------------------
_BEACON_URL = "http://admin-server.local:8000/api/agent/beacon"

# ---------------------------------------------------------------------------
# Jitter constants
# ---------------------------------------------------------------------------
_BEACON_BASE_SECONDS: float = 30.0          # nominal sleep between beacons
_BEACON_JITTER_FRACTION: float = 0.20       # 20 % → σ = 6 s
# Clamp the jittered value so it never goes below this floor (prevents
# accidentally hammering the server with near-zero sleeps on the tail).
_BEACON_MIN_SECONDS: float = 5.0

# ---------------------------------------------------------------------------
# Server Resolution — Configuration
# ---------------------------------------------------------------------------
# Path to config.ini, anchored to this script's directory.
# Critical for Session 0 services where CWD is C:\Windows\System32.
_CONFIG_PATH: str = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "config.ini"
)

_DEFAULT_SERVER_PORT: int = 8000
_UDP_DISCOVERY_PORT: int = 9999
_UDP_LISTEN_TIMEOUT: float = 15.0      # max seconds to wait for a broadcast
_HEALTH_CHECK_TIMEOUT: float = 3.0     # GET /health timeout


# ---------------------------------------------------------------------------
# Server Resolution — Internal Helpers
# ---------------------------------------------------------------------------

# Magic word the admin backend prepends to every UDP broadcast payload.
# Defined in Admin_Backend/main.py: MAGIC_WORD = "C2_SERVER_IP:"
_UDP_MAGIC_WORD: str = "C2_SERVER_IP:"

# Magic word for the new HMAC-authenticated broadcast format.
# Full packet format: C2_AUTH:<hmac_sha256_hex>:<timestamp>|<hostname>|<ip>
_C2_AUTH_MAGIC: str = "C2_AUTH"

# Maximum age (in seconds) a C2_AUTH packet's Unix timestamp may have.
# Packets older than this window are assumed to be replays and are hard-rejected.
_C2_REPLAY_WINDOW_SECONDS: int = 30

# Module-level slot populated by _udp_broadcast_listen() after a successful
# C2_AUTH verification.  resolve_admin_backend() reads this to persist the
# authenticated hostname alongside the resolved IP address.
# Reset to None at the start of every resolve_admin_backend() call.
_c2_verified_hostname: str | None = None


def _read_discovery_key() -> str:
    """Read the HMAC secret from [Security] discovery_key in config.ini.

    Returns:
        The key string, or an empty string if the section/key is missing
        or the file is unreadable.  The caller must treat an empty return
        value as 'cannot verify' and reject the packet.
    """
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
    """Verify an HMAC-signed C2_AUTH broadcast packet and extract its data.

    Expected wire format (colon-delimited):
        C2_AUTH:<hmac_sha256_hex>:<timestamp>|<hostname>|<ip>

    The HMAC is computed by the admin backend over the payload field using
    the shared ``discovery_key`` as the key (SHA-256 digest).

    Security properties:
        - hmac.compare_digest() provides timing-safe comparison, preventing
          timing side-channel attacks that could leak the secret key.
        - The Unix timestamp is checked against the local clock with a
          ±30-second window to make captured packets useless for replays.

    Args:
        raw_payload: The raw UTF-8 string received from the UDP socket.

    Returns:
        A ``(ip, hostname)`` tuple when the packet passes all checks,
        or ``None`` if any check fails (malformed, bad MAC, stale timestamp).
    """
    # ── Structural split ────────────────────────────────────────────────
    # The protocol uses ':' as the field separator.  We expect exactly
    # three fields: magic word, HMAC hex-digest, and the pipe-delimited
    # payload.  Note: the payload itself must NOT contain ':'.
    parts = raw_payload.split(":")
    if len(parts) != 3:
        logger.debug(
            "[Resolver] C2_AUTH: malformed packet — expected 3 ':'-separated parts, got %d.",
            len(parts),
        )
        return None

    magic, received_sig, payload = parts

    # Confirm this is actually a C2_AUTH packet before doing crypto work.
    if magic != _C2_AUTH_MAGIC:
        logger.debug(
            "[Resolver] C2_AUTH: magic word mismatch — got '%s', expected '%s'.",
            magic, _C2_AUTH_MAGIC,
        )
        return None

    # ── HMAC-SHA256 signature verification ──────────────────────────────
    secret_key = _read_discovery_key()
    if not secret_key:
        # We cannot verify without the key — hard reject.
        return None

    # Re-compute the expected MAC over the *exact* payload bytes the
    # backend signed.  Key and message must be bytes, not str.
    expected_sig = hmac.new(
        key=secret_key.encode("utf-8"),
        msg=payload.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()

    # hmac.compare_digest() is constant-time: it takes the same number
    # of clock cycles regardless of where (or whether) the strings differ.
    # This prevents timing attacks that could gradually reveal the key.
    if not hmac.compare_digest(expected_sig, received_sig):
        logger.warning(
            "[Resolver] C2_AUTH: HMAC signature mismatch — packet rejected. "
            "Check that both sides use the same discovery_key."
        )
        return None

    logger.debug("[Resolver] C2_AUTH: HMAC signature verified OK.")

    # ── Payload parsing ──────────────────────────────────────────────────
    # Payload format: <unix_timestamp>|<hostname>|<ip>
    payload_parts = payload.split("|")
    if len(payload_parts) != 3:
        logger.warning(
            "[Resolver] C2_AUTH: payload format error — expected 3 '|'-separated parts, got %d.",
            len(payload_parts),
        )
        return None

    ts_str, hostname, ip = payload_parts

    # ── Replay-attack prevention ─────────────────────────────────────────
    # A replay attack re-sends a legitimately captured packet to impersonate
    # the real server.  By rejecting packets whose embedded Unix timestamp
    # deviates more than _C2_REPLAY_WINDOW_SECONDS from our local clock, we
    # make any captured packet stale within 30 seconds of its creation.
    try:
        packet_ts = float(ts_str)
    except ValueError:
        logger.warning(
            "[Resolver] C2_AUTH: non-numeric timestamp '%s' — packet rejected.", ts_str
        )
        return None

    age_seconds = abs(time.time() - packet_ts)
    if age_seconds > _C2_REPLAY_WINDOW_SECONDS:
        logger.warning(
            "[Resolver] C2_AUTH: timestamp too old (age=%.1fs > %ds) — "
            "possible replay attack. Packet rejected.",
            age_seconds, _C2_REPLAY_WINDOW_SECONDS,
        )
        return None

    logger.info(
        "[Resolver] C2_AUTH: packet accepted — hostname='%s', ip='%s', age=%.1fs.",
        hostname, ip, age_seconds,
    )
    return ip, hostname


def _verify_health(ip: str, port: int = _DEFAULT_SERVER_PORT) -> bool:
    """Pre-flight check: confirm the admin backend is alive at this IP.

    Sends a lightweight GET /health and returns True only if the server
    responds with a non-error status code (< 400) within the timeout.
    Every resolution stage must pass this gate before we trust the IP.

    Args:
        ip:   IPv4 address string (e.g., "192.168.1.100").
        port: TCP port the backend listens on.

    Returns:
        True if the server responded successfully, False otherwise.
    """
    url = f"http://{ip}:{port}/health"
    try:
        resp = requests.get(url, timeout=_HEALTH_CHECK_TIMEOUT)
        return resp.status_code < 400
    except requests.exceptions.RequestException:
        # Covers ConnectionError, Timeout, TooManyRedirects, etc.
        # Silently return False — no console output, no re-raise.
        return False


def _read_cached_ip() -> str | None:
    """Stage 1 — Read 'last_known_ip' from config.ini.

    Why Stage 1:
        Reading a local file is instantaneous (zero network I/O).
        If the server IP hasn't changed since last boot, we resolve
        in under a millisecond.

    Returns:
        The cached IP string, or None if missing / empty / unreadable.
    """
    try:
        cfg = configparser.ConfigParser()
        # .read() silently returns empty config if the file is missing,
        # so no need for an os.path.exists() pre-check.
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        ip = cfg.get("Discovery", "last_known_ip", fallback=None)
        if ip and ip.strip():
            logger.debug("[Resolver] Stage 1: Cached IP '%s' found.", ip.strip())
            return ip.strip()
        logger.debug("[Resolver] Stage 1: 'last_known_ip' is empty or missing.")
    except (configparser.Error, OSError) as exc:
        logger.debug("[Resolver] Stage 1: config.ini read failed — %s", exc)
    return None


def _dns_lookup() -> str | None:
    """Stage 2 — Resolve the hostname via the OS DNS resolver.

    Why Stage 2:
        DNS lookups are fast (~50-100 ms on LAN) and leverage existing
        infrastructure (corporate DNS, mDNS/Bonjour, hosts file).

    How it works:
        Reads 'dns_hostname' from config.ini. socket.gethostbyname walks the OS resolver chain:
        hosts file → DNS cache → recursive DNS → mDNS (if supported).

    Returns:
        The first resolved IPv4 address, or None on failure.
    """
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        hostname = cfg.get("Discovery", "dns_hostname", fallback="admin-server.local").strip()
    except Exception:
        hostname = "admin-server.local"

    logger.info(f"[*] Phase 2: Attempting DNS resolution for {hostname}...")

    try:
        ip = socket.gethostbyname(hostname)
        logger.debug(f"[Resolver] Stage 2: DNS {hostname} -> {ip}")
        return ip
    except socket.gaierror as exc:
        # gaierror = "getaddrinfo error" — hostname could not be resolved.
        logger.debug(f"[Resolver] Stage 2: DNS failed for {hostname} - {exc}")
    except OSError as exc:
        logger.debug(f"[Resolver] Stage 2: Socket error — {exc}.")
    return None


def _udp_broadcast_listen() -> str | None:
    """Stage 3 — Listen for a UDP broadcast from the admin backend.

    Why Stage 3 (last resort):
        Blocks the calling thread for up to _UDP_LISTEN_TIMEOUT seconds.
        Only attempted after faster methods fail.

    Protocol (mirrors Admin_Backend/test.py):
        The backend broadcasts a UTF-8 string containing its IP address
        to 255.255.255.255:9999.  If the payload is malformed, we fall
        back to the sender's source IP from the UDP header.

    Socket lifecycle:
        Created, used, and closed entirely within this function.
        SO_REUSEADDR lets us rebind quickly after a service restart.

    Returns:
        Server IPv4 address string, or None on timeout / error.
    """
    sock: socket.socket | None = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # SO_REUSEADDR prevents EADDRINUSE on rapid restarts.
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # CRITICAL for Session 0: without a timeout the service would
        # hang here forever and fail to respond to SCM stop requests.
        sock.settimeout(_UDP_LISTEN_TIMEOUT)
        sock.bind(("", _UDP_DISCOVERY_PORT))

        # INFO (not debug) so this line always appears in endpoint.log,
        # making it trivial to confirm the listener is actually active.
        logger.info(f"[Resolver] Stage 3: UDP listener active on port {_UDP_DISCOVERY_PORT} (timeout={_UDP_LISTEN_TIMEOUT}s). Waiting for broadcast…")

        # Block until a datagram arrives or the timeout fires.
        data, (sender_ip, _sender_port) = sock.recvfrom(1024)
        raw_payload = data.decode("utf-8", errors="ignore").strip()

        logger.info(f"[Resolver] Stage 3: Datagram received from {sender_ip} — raw payload='{raw_payload}'.")

        # ── C2_AUTH authenticated packet (priority path) ───────────────
        # New format: C2_AUTH:<hmac_sha256_hex>:<timestamp>|<hostname>|<ip>
        # We attempt this branch first.  On success the verified ip and
        # hostname are both extracted; on failure we fall through to the
        # legacy unauthenticated path so older backends still work.
        if raw_payload.startswith(_C2_AUTH_MAGIC + ":"):
            result = _verify_c2_auth_packet(raw_payload)
            if result is not None:
                verified_ip, verified_hostname = result
                # Write the hostname into the module-level slot so that
                # resolve_admin_backend() can persist it to config.ini.
                global _c2_verified_hostname
                _c2_verified_hostname = verified_hostname
                logger.info(f"[Resolver] Stage 3: C2_AUTH verified — ip='{verified_ip}', hostname='{verified_hostname}'.")
                return verified_ip
            # Verification failed (bad MAC, stale timestamp, etc.).
            # Do NOT fall through — a failed C2_AUTH packet must be discarded
            # entirely; accepting its sender_ip would defeat the auth layer.
            logger.warning(
                "[Resolver] Stage 3: C2_AUTH packet failed verification — discarding."
            )
            return None

        # ── Legacy magic-word stripping (C2_SERVER_IP:) ────────────────
        # The admin backend (main.py) sends:  "C2_SERVER_IP:<ip>"
        # We must strip the prefix before attempting IPv4 validation.
        # Without this, the 4-octet check always fails and we silently
        # fall back to sender_ip (which may be correct but is unverified).
        # if raw_payload.startswith(_UDP_MAGIC_WORD):
        #     payload_ip = raw_payload[len(_UDP_MAGIC_WORD):].strip()
        #     logger.info(f"[Resolver] Stage 3: Magic word: '{_UDP_MAGIC_WORD}' stripped — candidate IP='{payload_ip}'.")
        # else:
        #     # No recognised prefix — accept the raw payload as-is and let
        #     # the validator below decide whether it is a valid IPv4 address.
        #     payload_ip = raw_payload
        #     logger.info(f"[Resolver] Stage 3: No Magic word: '{_UDP_MAGIC_WORD}' found — using raw payload as IP candidate.")

        # # ── Lightweight IPv4 validation ────────────────────────────────
        # # Four dot-separated octets each in [0, 255].
        # parts = payload_ip.split(".")
        # if (
        #     len(parts) == 4
        #     and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)
        # ):
        #     logger.info(f"[Resolver] Stage 3: Valid IP '{payload_ip}' extracted from broadcast.")
        #     return payload_ip

        # # Payload failed validation after stripping — fall back to the
        # # UDP header's source IP, which is always the true sender address.
        # logger.warning(f"[Resolver] Stage 3: Payload '{payload_ip}' is not a valid IPv4 address. Falling back to sender IP '{sender_ip}'.")
        return sender_ip


    except socket.timeout:
        logger.debug(
            "[Resolver] Stage 3: No broadcast received within %ds.",
            int(_UDP_LISTEN_TIMEOUT),
        )
    except OSError as exc:
        logger.debug("[Resolver] Stage 3: UDP listener error — %s.", exc)
    finally:
        # MEMORY SAFETY: Always close the socket to free the OS handle.
        if sock:
            sock.close()
    return None


def _persist_resolved(
    ip: str,
    hostname: str | None = None,
    port: int = _DEFAULT_SERVER_PORT,
) -> None:
    """Write the resolved server details back to config.ini.

    Persists all three pieces of state in a single write so the file is
    never left in a partially-updated state:

        [Discovery] last_known_ip  → <ip>
        [Discovery] dns_hostname   → <hostname>   (only when hostname is given)
        [Server]    url            → http://<ip>:<port>

    The ``[Server] url`` update means subsequent boots that skip discovery
    will immediately connect to the right address without re-running the
    resolver pipeline.

    Args:
        ip:       Verified server IPv4 address string.
        hostname: Authenticated hostname from a C2_AUTH packet, or None
                  if the IP was resolved via cache or plain DNS only.
        port:     TCP port the backend listens on.
    """
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")

        if not cfg.has_section("Discovery"):
            cfg.add_section("Discovery")
        cfg.set("Discovery", "last_known_ip", ip)
        if hostname:
            # Only overwrite dns_hostname when we have an authenticated value.
            cfg.set("Discovery", "dns_hostname", hostname)

        if not cfg.has_section("Server"):
            cfg.add_section("Server")
        # Keep [Server] url in sync so Stage 1 on next boot is instant.
        cfg.set("Server", "url", f"http://{ip}:{port}")

        with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
            cfg.write(fh)

        logger.debug(
            "[Resolver] Persisted → last_known_ip='%s', dns_hostname='%s', "
            "Server.url='http://%s:%d'.",
            ip, hostname or "(unchanged)", ip, port,
        )
    except OSError as exc:
        logger.warning("[Resolver] Could not persist resolved server — %s.", exc)


# ---------------------------------------------------------------------------
# Server Resolution — Public API
# ---------------------------------------------------------------------------

def resolve_admin_backend(port: int = _DEFAULT_SERVER_PORT) -> str | None:
    """Multi-stage server resolution with /health pre-flight and optional HMAC auth.

    Resolution cascade (fail-fast):
        Stage 1 → config.ini 'last_known_ip'       (instant, zero network I/O)
        Stage 2 → DNS lookup 'admin-serverr.local'  (~100 ms)
        Stage 3 → UDP broadcast listener on port 9999  (up to 10 s)
                  • If the broadcast is a C2_AUTH packet it is HMAC-verified
                    and the authenticated hostname is persisted to config.ini.
                  • If verification fails the packet is hard-rejected (not
                    silently demoted to an unauthenticated IP).

    Every candidate IP must pass a GET /health check before being accepted.
    On success:
        - ``[Discovery] last_known_ip`` is updated.
        - ``[Discovery] dns_hostname``  is updated (C2_AUTH path only).
        - ``[Server] url``              is updated to ``http://<ip>:<port>``.
        - The base URL is returned so callers can build endpoint URLs.

    Thread safety:
        This function is safe to call from any thread.  All socket
        operations have explicit timeouts to prevent the service from
        hanging and failing to respond to the SCM.

    Args:
        port: TCP port the admin backend listens on (default 8000).

    Returns:
        Base URL string (e.g., ``"http://192.168.1.5:8000"``), or None if
        every stage was exhausted without a verified server.
    """
    # global _c2_verified_hostname
    # Reset the C2_AUTH hostname slot so a verified hostname from a previous
    # call never contaminates this resolution run (e.g., during a reconnect).
    # _c2_verified_hostname = None

    # Ordered pipeline: (human-readable name, resolver callable).
    stages: list[tuple[str, object]] = [
        ("config.ini cache", _read_cached_ip),
        ("DNS lookup",       _dns_lookup),
        ("UDP broadcast",    _udp_broadcast_listen),
    ]

    for stage_name, resolver in stages:
        ip = resolver()
        if ip is None:
            logger.info(
                f"[Resolver] {stage_name} -> no result, advancing."
            )
            continue

        # ── Pre-flight /health check ──────────────────────────────────
        if _verify_health(ip, port):
            logger.info(
                f"[Resolver] Server confirmed at {ip}:{port} (via {stage_name})."
            )
            # Persist last_known_ip, dns_hostname (if C2_AUTH provided one),
            # and update [Server] url — all in one atomic write.
            _persist_resolved(ip, hostname=_c2_verified_hostname, port=port)
            verified_url = f"http://{ip}:{port}"
            logger.info(f"[Resolver] Returning verified URL: {verified_url}")
            return verified_url

        logger.info(
            f"[Resolver] {stage_name} -> IP {ip} found but /health failed, advancing."
        )

    logger.warning("[Resolver] All stages exhausted — server not found.")
    return None


def _jittered_sleep() -> None:
    """Sleep for a Gaussian-distributed duration centred on the base interval.

    Formula:
        μ = _BEACON_BASE_SECONDS
        σ = μ × _BEACON_JITTER_FRACTION   (= 6 s with the defaults above)
        sleep_time = max(_BEACON_MIN_SECONDS, N(μ, σ))

    Gaussian jitter is preferred over uniform jitter because it naturally
    clusters most sleeps near the base value while allowing rare short or
    long gaps — matching real-world network variance more faithfully.
    """
    sigma = _BEACON_BASE_SECONDS * _BEACON_JITTER_FRACTION
    # random.gauss is not thread-safe in Python < 3.11, but the GIL protects
    # its internal state; for a monitoring tool this is acceptable.
    sleep_time = max(_BEACON_MIN_SECONDS, random.gauss(_BEACON_BASE_SECONDS, sigma))
    logger.debug(f"[Courier] Next beacon in {sleep_time:.2f} s")
    time.sleep(sleep_time)

def _dispatch_command(command: dict) -> None:
    """Execute a single command received from the admin server.

    The server returns a list of command objects in the beacon response.
    Each object has at minimum a 'type' key and optional 'payload':

        {"type": "kill", "payload": {"pid": 4042}}
        {"type": "screenshot"}          # future feature

    This function is intentionally kept as a thin dispatcher — the actual
    implementation lives in monitoring_core so the business logic stays
    co-located with the Win32 API code.

    Args:
        command: A single command dict from the server's JSON response.
    """
    cmd_type: str = command.get("type", "").lower()
    payload: dict = command.get("payload", {})

    if cmd_type == "kill":
        pid = payload.get("pid")
        if pid is None:
            logger.warning("[Courier] 'kill' command received with no PID — skipping.")
            return
        try:
            pid_int = int(pid)
        except (TypeError, ValueError):
            logger.warning(f"[Courier] 'kill' command has non-integer PID '{pid}' — skipping.")
            return

        logger.info(f"[Courier] Executing KILL on PID {pid_int}")
        # monitoring_core.kill_process() returns True on success, False on
        # failure (e.g., access denied or PID no longer exists).
        success = monitoring_core.kill_process(pid_int)
        if success:
            logger.info(f"[Courier] PID {pid_int} terminated successfully.")
        else:
            logger.warning(f"[Courier] Failed to terminate PID {pid_int} (access denied or already gone).")

    else:
        # Unknown command types are logged but never raise — the endpoint
        # must not crash because the admin sent an unrecognised command.
        logger.warning(f"[Courier] Unknown command type '{cmd_type}' — ignoring.")


class EndpointCourier:
    """Manages all outbound and inbound network traffic for the endpoint.

    Responsibilities:
        - Initial agent registration with the backend.
        - Running a background beacon loop that:
            1. Drains telemetry_queue into a batch.
            2. POSTs the batch to the server.
            3. Rolls back logs to the queue on failure.
            4. Parses the response for pending admin commands.
            5. Executes commands immediately (e.g., kill a process).
            6. Sleeps for a Gaussian-jittered interval before repeating.

    Usage:
        courier = EndpointCourier()
        courier.start()          # launches background thread
        ...
        courier.stop()           # signals the thread to exit cleanly
    """

    def __init__(self, base_url: str | None = None) -> None:
        """Initialise the courier.

        Args:
            base_url: Explicit base URL override for testing
                      (e.g., "http://127.0.0.1:8000").  If None, the
                      courier defers resolution to the watchdog's
                      discovery loop — call set_base_url() once the
                      server is found.
        """
        # base_url may be None until the watchdog resolves the server.
        # All network methods guard against this with early returns.
        self.base_url: str | None = base_url
        self.beacon_url: str = (
            f"{base_url}/api/agent/beacon" if base_url else ""
        )

        # threading.Event used as a cooperative stop signal.
        # The background thread checks this at the start of every sleep and
        # exits the loop when it is set.
        self._stop_event: threading.Event = threading.Event()

        # The daemon thread — created in start(), not __init__, so the
        # object is safe to construct before the OS scheduler is ready.
        self._thread: threading.Thread | None = None

    def set_base_url(self, base_url: str) -> None:
        """Update the base URL after successful server resolution.

        Called by the watchdog once resolve_admin_backend() returns a
        verified URL.  Derives the beacon endpoint automatically.
        """
        self.base_url = base_url
        # Beacon uses the same /api/agent prefix as all other agent routes.
        self.beacon_url = f"{base_url}/api/agent/beacon"
        logger.info(f"[Courier] Base URL set to {base_url}")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Launch the background beacon thread.

        The thread is marked daemon=True so that if the main process exits
        abruptly (e.g., the Windows Service is killed), Python will not
        block waiting for this thread to finish.
        """
        if self._thread and self._thread.is_alive():
            logger.warning("[Courier] start() called but beacon thread is already running.")
            return

        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._beacon_loop,
            name="EndpointCourierBeacon",
            daemon=True,
        )
        self._thread.start()
        logger.info(f"[Courier] Beacon thread started (TID={self._thread.ident})")

    def stop(self, timeout: float = 10.0) -> None:
        """Signal the beacon thread to stop and wait for it to finish.

        Args:
            timeout: Maximum seconds to wait for the thread to join.
                    Useful in service shutdown hooks where we cannot block
                    indefinitely.
        """
        logger.info("[Courier] Stopping beacon thread…")
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=timeout)
            if self._thread.is_alive():
                logger.warning(f"[Courier] Beacon thread did not exit within {timeout} s.")

    # ------------------------------------------------------------------
    # Registration (called once during service startup)
    # ------------------------------------------------------------------

    def register_agent(self, hostname: str, ip_address: str, os_version: str) -> int | None:
        """Register the endpoint with the backend to receive an agent ID."""
        agent = AgentRegister(hostname=hostname, ip_address=ip_address, os_version=os_version)
        try:
            response = requests.post(f"{self.base_url}/api/agent/register", json=agent.to_dict(), timeout=5)
            response.raise_for_status()
            agent_id = response.json().get("id")
            logger.info(f"[Courier] Registered with backend. agent_id={agent_id}")
            return agent_id
        except requests.exceptions.RequestException as exc:
            err_text = (
                exc.response.text
                if hasattr(exc, "response") and exc.response is not None
                else str(exc)
            )
            logger.error(f"[Courier] register_agent failed: {err_text}")
            return None

    # ------------------------------------------------------------------
    # Background beacon loop (private)
    # ------------------------------------------------------------------

    def _drain_queue(self) -> list[TelemetryLog]:
        """Non-blockingly drain every available item from telemetry_queue.

        Returns:
            A list of TelemetryLog objects (may be empty if the queue is
            empty at the time of the call).

        Note:
            We use get_nowait() in a loop rather than a single get() call
            to avoid blocking the beacon thread when the queue is empty.
            The loop exits as soon as the queue is empty (queue.Empty).
        """
        import queue as _queue  # local alias avoids shadowing the stdlib name

        batch: list[TelemetryLog] = []
        while True:
            try:
                item = monitoring_core.telemetry_queue.get_nowait()
                batch.append(item)
            except _queue.Empty:
                break
        return batch

    def _requeue(self, logs: list[TelemetryLog]) -> None:
        """Push a list of logs back into telemetry_queue after a failed POST.

        If the queue is full (unlikely but possible if the endpoint is
        generating events very fast), excess items are dropped and a warning
        is logged.  It is better to lose old data than to block the thread.
        """
        import queue as _queue

        dropped = 0
        for log in logs:
            try:
                monitoring_core.telemetry_queue.put_nowait(log)
            except _queue.Full:
                dropped += 1

        if dropped:
            logger.warning(f"[Courier] Queue full during rollback — dropped {dropped} log(s).")

    def _beacon_loop(self) -> None:
        """The main body of the background beacon thread.

        Each iteration:
        1. Drain telemetry_queue → staging list.
        2. Serialise the batch and POST to the server.
        3a. On success → parse response for commands → dispatch each.
        3b. On failure → roll back staging list into the queue.
        4. Jittered sleep, then repeat.
        """
        logger.info("[Courier] Beacon loop entered.")

        while not self._stop_event.is_set():

            # ── Step 1: Drain the queue ──────────────────────────────────
            staged: list[TelemetryLog] = self._drain_queue()

            if not staged:
                logger.debug("[Courier] Queue empty — no batch to send this cycle.")
            else:
                logger.info(f"[Courier] Sending batch of {len(staged)} log(s).")

                # ── Step 2: Serialise and POST ───────────────────────────
                # Each TelemetryLog is converted to a plain dict via its
                # to_dict() method (which internally calls dataclasses.asdict).
                batch_payload = [log.to_dict() for log in staged]

                try:
                    response = requests.post(
                        self.beacon_url,
                        json={"logs": batch_payload},
                        # A 10-second timeout is generous enough for large
                        # process snapshots while still bounding the worst case.
                        timeout=10,
                    )
                    response.raise_for_status()

                    # ── Step 3a: Parse commands from response ────────────
                    # Expected response schema:
                    #   {
                    #     "status": "ok",
                    #     "commands": [
                    #       {"type": "kill", "payload": {"pid": 4042}},
                    #       ...
                    #     ]
                    #   }
                    try:
                        resp_data: dict = response.json()
                    except ValueError:
                        # Server returned 200 but non-JSON body — safe to ignore.
                        resp_data = {}

                    commands: list[dict] = resp_data.get("commands", [])
                    if commands:
                        logger.info(f"[Courier] Received {len(commands)} command(s) from server.")
                    for cmd in commands:
                        # Execute each command synchronously inside the beacon
                        # thread.  Commands are expected to be short-lived
                        # (e.g., TerminateProcess takes microseconds).
                        _dispatch_command(cmd)

                    logger.info("[Courier] Batch ACKed by server.")

                except requests.exceptions.ConnectionError:
                    # ── Step 3b: Rollback on network failure ─────────────
                    # ConnectionError covers DNS failure, refused connections,
                    # and general socket errors — i.e., the server is offline.
                    logger.warning(
                        f"[Courier] Server unreachable — rolling back {len(staged)} log(s) to queue."
                    )
                    self._requeue(staged)

                except requests.exceptions.Timeout:
                    logger.warning(
                        f"[Courier] POST timed out — rolling back {len(staged)} log(s) to queue."
                    )
                    self._requeue(staged)

                except requests.exceptions.HTTPError as exc:
                    # 4xx/5xx responses: log the error but do NOT requeue —
                    # if the server explicitly rejected the data (e.g., 400
                    # Bad Request), retrying the same payload will keep failing.
                    logger.error(
                        f"[Courier] Server returned HTTP error: {exc} — batch discarded."
                    )

                except requests.exceptions.RequestException as exc:
                    # Catch-all for any other requests failure.
                    logger.error(
                        f"[Courier] Unexpected network error: {exc} — rolling back."
                    )
                    self._requeue(staged)

            # ── Step 4: Jittered sleep before next cycle ─────────────────
            # _jittered_sleep() calls time.sleep() internally.  We cannot
            # easily interrupt a sleep(), so we use a short-poll workaround:
            # sleep in 1-second increments and break early if stop is signalled.
            sigma = _BEACON_BASE_SECONDS * _BEACON_JITTER_FRACTION
            total_sleep = max(_BEACON_MIN_SECONDS, random.gauss(_BEACON_BASE_SECONDS, sigma))
            logger.debug(f"[Courier] Sleeping for {total_sleep:.2f} s before next beacon.")

            elapsed = 0.0
            while elapsed < total_sleep and not self._stop_event.is_set():
                time.sleep(1.0)
                elapsed += 1.0

        logger.info("[Courier] Beacon loop exited cleanly.")
    def upload_telemetry(self, agent_id: int, event_type: str, data_dict: dict) -> bool:
        """Upload JSON-stringified telemetry matching the LogCreate schema."""
        log = LogCreate(event_type=event_type, event_data=json.dumps(data_dict))
        try:
            response = requests.post(
                f"{self.base_url}/api/agent/upload/logs/{agent_id}",
                json=log.to_dict(),
                timeout=5,
            )
            response.raise_for_status()
            return True
        except requests.exceptions.RequestException as e:
            err_msg = e.response.text if hasattr(e, 'response') and e.response else str(e)
            # Use logger, not print() — print() spawns a console window in Session 0.
            logger.error(f"[Courier] upload_telemetry failed: {err_msg}")
            return False

    def poll_beacon(self, agent_id: int) -> list[str]:
        """Poll the backend for pending commands."""
        try:
            response = requests.post(
                f"{self.base_url}/api/agent/beacon/{agent_id}",
                timeout=5,
            )
            response.raise_for_status()
            # The backend returns a list of CommandResponse objects: [{"id": 1, "command_string": "kill 4042"}]
            commands = response.json()
            return [cmd.get("command_string") for cmd in commands if "command_string" in cmd]
        except requests.exceptions.RequestException as e:
            err_msg = e.response.text if hasattr(e, 'response') and e.response else str(e)
            # Use logger, not print() — print() spawns a console window in Session 0.
            logger.error(f"[Courier] poll_beacon failed: {err_msg}")
            return []
