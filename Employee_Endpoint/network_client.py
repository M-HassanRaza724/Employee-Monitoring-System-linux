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
_BEACON_URL = "http://admin-serverr.local:8000/api/agent/beacon"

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
_DNS_HOSTNAME: str = "admin-serverr.local"
_UDP_DISCOVERY_PORT: int = 9999
_UDP_LISTEN_TIMEOUT: float = 12.0      # max seconds to wait for a broadcast
_HEALTH_CHECK_TIMEOUT: float = 3.0     # GET /health timeout


# ---------------------------------------------------------------------------
# Server Resolution — Internal Helpers
# ---------------------------------------------------------------------------

# Magic word the admin backend prepends to every UDP broadcast payload.
# Defined in Admin_Backend/main.py: MAGIC_WORD = "C2_SERVER_IP:"
_UDP_MAGIC_WORD: str = "C2_SERVER_IP:"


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
    """Stage 2 — Resolve 'admin-serverr.local' via the OS DNS resolver.

    Why Stage 2:
        DNS lookups are fast (~50-100 ms on LAN) and leverage existing
        infrastructure (corporate DNS, mDNS/Bonjour, hosts file).

    How it works:
        socket.getaddrinfo() walks the OS resolver chain:
        hosts file → DNS cache → recursive DNS → mDNS (if supported).
        AF_INET restricts results to IPv4 only.

    Returns:
        The first resolved IPv4 address, or None on failure.
    """
    try:
        # AF_INET = IPv4 only (avoids IPv6 surprises on dual-stack hosts).
        # SOCK_STREAM = TCP hint — avoids duplicate entries in the result.
        results = socket.getaddrinfo(
            _DNS_HOSTNAME,
            _DEFAULT_SERVER_PORT,
            family=socket.AF_INET,
            type=socket.SOCK_STREAM,
        )
        if results:
            # Each result is (family, type, proto, canonname, sockaddr).
            # For AF_INET, sockaddr = (ip_string, port).
            ip = results[0][4][0]
            logger.debug("[Resolver] Stage 2: DNS '%s' → %s.", _DNS_HOSTNAME, ip)
            return ip
    except socket.gaierror as exc:
        # gaierror = "getaddrinfo error" — hostname could not be resolved.
        logger.debug("[Resolver] Stage 2: DNS failed for '%s' — %s.", _DNS_HOSTNAME, exc)
    except OSError as exc:
        logger.debug("[Resolver] Stage 2: Socket error — %s.", exc)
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
        logger.info(
            "[Resolver] Stage 3: UDP listener active on port %d (timeout=%ds). Waiting for broadcast…",
            _UDP_DISCOVERY_PORT, int(_UDP_LISTEN_TIMEOUT),
        )

        # Block until a datagram arrives or the timeout fires.
        data, (sender_ip, _sender_port) = sock.recvfrom(1024)
        raw_payload = data.decode("utf-8", errors="ignore").strip()

        logger.info(
            "[Resolver] Stage 3: Datagram received from %s — raw payload='%s'.",
            sender_ip, raw_payload,
        )

        # ── Magic-word stripping ───────────────────────────────────────
        # The admin backend (main.py) sends:  "C2_SERVER_IP:<ip>"
        # We must strip the prefix before attempting IPv4 validation.
        # Without this, the 4-octet check always fails and we silently
        # fall back to sender_ip (which may be correct but is unverified).
        if raw_payload.startswith(_UDP_MAGIC_WORD):
            payload_ip = raw_payload[len(_UDP_MAGIC_WORD):].strip()
            logger.debug(
                "[Resolver] Stage 3: Magic word stripped — candidate IP='%s'.",
                payload_ip,
            )
        else:
            # No magic word — accept the raw payload as-is and let the
            # validator below decide whether it is a valid IPv4 address.
            payload_ip = raw_payload
            logger.debug(
                "[Resolver] Stage 3: No magic word found — using raw payload as IP candidate."
            )

        # ── Lightweight IPv4 validation ────────────────────────────────
        # Four dot-separated octets each in [0, 255].
        parts = payload_ip.split(".")
        if (
            len(parts) == 4
            and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)
        ):
            logger.info(
                "[Resolver] Stage 3: Valid IP '%s' extracted from broadcast.",
                payload_ip,
            )
            return payload_ip

        # Payload failed validation after stripping — fall back to the
        # UDP header's source IP, which is always the true sender address.
        logger.warning(
            "[Resolver] Stage 3: Payload '%s' is not a valid IPv4 address. "
            "Falling back to sender IP %s.",
            payload_ip, sender_ip,
        )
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


def _persist_ip(ip: str) -> None:
    """Write the resolved IP back to config.ini for Stage 1 on next boot.

    Preserves all existing keys.  If the file is missing, it is created
    with a minimal [Discovery] section.  Failure is non-fatal — the
    resolver will simply fall through to DNS/UDP next time.
    """
    try:
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        if not cfg.has_section("Discovery"):
            cfg.add_section("Discovery")
        cfg.set("Discovery", "last_known_ip", ip)
        with open(_CONFIG_PATH, "w", encoding="utf-8") as fh:
            cfg.write(fh)
        logger.debug("[Resolver] Persisted last_known_ip='%s'.", ip)
    except OSError as exc:
        logger.warning("[Resolver] Could not persist IP — %s.", exc)


# ---------------------------------------------------------------------------
# Server Resolution — Public API
# ---------------------------------------------------------------------------

def resolve_admin_backend(port: int = _DEFAULT_SERVER_PORT) -> str | None:
    """Multi-stage server resolution with /health pre-flight verification.

    Resolution cascade (fail-fast):
        Stage 1 → config.ini 'last_known_ip'  (instant, zero network I/O)
        Stage 2 → DNS lookup 'admin-serverr.local'  (~100 ms)
        Stage 3 → UDP broadcast listener on port 9999  (up to 10 s)

    Every candidate IP must pass a GET /health check before being accepted.
    On success the IP is persisted to config.ini so Stage 1 succeeds on
    subsequent boots, and the base URL is returned.

    Thread safety:
        This function is safe to call from any thread.  All socket
        operations have explicit timeouts to prevent the service from
        hanging and failing to respond to the SCM.

    Args:
        port: TCP port the admin backend listens on (default 8000).

    Returns:
        Base URL string (e.g., "http://192.168.1.5:8000"), or None if
        every stage was exhausted without a verified server.
    """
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
                "[Resolver] %s → no result, advancing.", stage_name
            )
            continue

        # ── Pre-flight /health check ──────────────────────────────────
        if _verify_health(ip, port):
            logger.info(
                "[Resolver] Server confirmed at %s:%d (via %s).",
                ip, port, stage_name,
            )
            _persist_ip(ip)
            return f"http://{ip}:{port}"

        logger.info(
            "[Resolver] %s → IP %s found but /health failed, advancing.",
            stage_name, ip,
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
    logger.debug("[Courier] Next beacon in %.2f s", sleep_time)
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
            logger.warning("[Courier] 'kill' command has non-integer PID '%s' — skipping.", pid)
            return

        logger.info("[Courier] Executing KILL on PID %d", pid_int)
        # monitoring_core.kill_process() returns True on success, False on
        # failure (e.g., access denied or PID no longer exists).
        success = monitoring_core.kill_process(pid_int)
        if success:
            logger.info("[Courier] PID %d terminated successfully.", pid_int)
        else:
            logger.warning("[Courier] Failed to terminate PID %d (access denied or already gone).", pid_int)

    else:
        # Unknown command types are logged but never raise — the endpoint
        # must not crash because the admin sent an unrecognised command.
        logger.warning("[Courier] Unknown command type '%s' — ignoring.", cmd_type)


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
        logger.info("[Courier] Base URL set to '%s'.", base_url)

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
        logger.info("[Courier] Beacon thread started (TID=%d).", self._thread.ident)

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
                logger.warning("[Courier] Beacon thread did not exit within %.1f s.", timeout)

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
            logger.info("[Courier] Registered with backend. agent_id=%s", agent_id)
            return agent_id
        except requests.exceptions.RequestException as exc:
            err_text = (
                exc.response.text
                if hasattr(exc, "response") and exc.response is not None
                else str(exc)
            )
            logger.error("[Courier] register_agent failed: %s", err_text)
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
            logger.warning(
                "[Courier] Queue full during rollback — dropped %d log(s).", dropped
            )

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
                logger.info("[Courier] Sending batch of %d log(s).", len(staged))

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
                        logger.info(
                            "[Courier] Received %d command(s) from server.", len(commands)
                        )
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
                        "[Courier] Server unreachable — rolling back %d log(s) to queue.",
                        len(staged),
                    )
                    self._requeue(staged)

                except requests.exceptions.Timeout:
                    logger.warning(
                        "[Courier] POST timed out — rolling back %d log(s) to queue.",
                        len(staged),
                    )
                    self._requeue(staged)

                except requests.exceptions.HTTPError as exc:
                    # 4xx/5xx responses: log the error but do NOT requeue —
                    # if the server explicitly rejected the data (e.g., 400
                    # Bad Request), retrying the same payload will keep failing.
                    logger.error(
                        "[Courier] Server returned HTTP error: %s — batch discarded.", exc
                    )

                except requests.exceptions.RequestException as exc:
                    # Catch-all for any other requests failure.
                    logger.error(
                        "[Courier] Unexpected network error: %s — rolling back.", exc
                    )
                    self._requeue(staged)

            # ── Step 4: Jittered sleep before next cycle ─────────────────
            # _jittered_sleep() calls time.sleep() internally.  We cannot
            # easily interrupt a sleep(), so we use a short-poll workaround:
            # sleep in 1-second increments and break early if stop is signalled.
            sigma = _BEACON_BASE_SECONDS * _BEACON_JITTER_FRACTION
            total_sleep = max(_BEACON_MIN_SECONDS, random.gauss(_BEACON_BASE_SECONDS, sigma))
            logger.debug("[Courier] Sleeping for %.2f s before next beacon.", total_sleep)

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
            logger.error("[Courier] upload_telemetry failed: %s", err_msg)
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
            logger.error("[Courier] poll_beacon failed: %s", err_msg)
            return []
