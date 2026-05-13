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
import random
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
_BEACON_URL = "http://admin-server.local:8000/api/v1/beacon"

# ---------------------------------------------------------------------------
# Jitter constants
# ---------------------------------------------------------------------------
_BEACON_BASE_SECONDS: float = 30.0          # nominal sleep between beacons
_BEACON_JITTER_FRACTION: float = 0.20       # 20 % → σ = 6 s
# Clamp the jittered value so it never goes below this floor (prevents
# accidentally hammering the server with near-zero sleeps on the tail).
_BEACON_MIN_SECONDS: float = 5.0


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

    def __init__(self, beacon_url: str = _BEACON_URL) -> None:
        """Initialise the courier.

        Args:
            beacon_url: Full URL of the admin server's beacon endpoint.
                        Override for local testing (e.g., http://127.0.0.1:8000/...).
        """
        self.beacon_url: str = beacon_url

        # threading.Event used as a cooperative stop signal.
        # The background thread checks this at the start of every sleep and
        # exits the loop when it is set.
        self._stop_event: threading.Event = threading.Event()

        # The daemon thread — created in start(), not __init__, so the
        # object is safe to construct before the OS scheduler is ready.
        self._thread: threading.Thread | None = None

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
            response = requests.post(f"{self.base_url}/register", json=agent.to_dict(), timeout=5)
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
            response = requests.post(f"{self.base_url}/upload/logs/{agent_id}", json=log.to_dict(), timeout=5)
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
