"""Windows Service watchdog for the employee endpoint engine.

This module is the Session 0 service host for the endpoint. It registers as a 
persistent SYSTEM-level Windows Service using pywin32, running the exact same 
synchronized state machine, offline local WAL storage queue, TPM registration, 
and mathematical jittered execution as console_runner.py.
"""

from __future__ import annotations

import os
import sys
import time
import json
import random
import socket
import logging
import platform
import winreg
import threading
from typing import Optional

import servicemanager
import win32event
import win32service
import win32serviceutil

# Ensure parent/sibling path resolution inside Windows Service Session 0 context
def _ensure_module_path() -> None:
    module_dir = os.path.dirname(os.path.abspath(__file__))
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)

_ensure_module_path()

# Ensure the log directory exists before setting up the FileHandler!
log_dir = r"C:\ProgramData\EnterpriseMonitorAgent"
os.makedirs(log_dir, exist_ok=True)

# Setup File & Event Logging for SYSTEM context
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - [%(name)s] - %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(log_dir, "endpoint_service.log"), encoding="utf-8"),
    ]
)
logger = logging.getLogger("WatchdogService")

# Import custom modules
import monitoring_core
import local_storage
from network_client import EndpointCourier, resolve_admin_backend, StaleIdentityError
from crypto_vault import HardwareFingerprinter, TPMController
from remote_shell import RemoteShell

SERVICE_NAME = "EmployeeEndpointWatchdog"
SERVICE_DISPLAY_NAME = "Employee Endpoint Watchdog"
SERVICE_DESCRIPTION = (
    "Starts and supervises the endpoint monitoring core as an authorized Windows service."
)

CONFIG_DIR = r"C:\ProgramData\EnterpriseMonitorAgent"
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# Mathematical Jitter Configuration
JITTER_INTERVAL_SECONDS = 10.0
JITTER_FACTOR = 0.20


# ── Configuration Management ──────────────────────────────────────────────────

def load_cached_config() -> dict:
    """Loads configuration (agent_id, jwt_token) from HKLM or fallback config.json file."""
    config = {"agent_id": None, "jwt_token": None}
    
    # 1. Try reading from HKLM (preferred machine-wide location for SYSTEM services)
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EnterpriseMonitorAgent") as key:
            config["agent_id"] = winreg.QueryValueEx(key, "AgentID")[0]
            config["jwt_token"] = winreg.QueryValueEx(key, "jwt_token")[0]
            logger.info("[Config] Successfully read agent registration from HKLM.")
            return config
    except Exception as exc:
        logger.debug("[Config] HKLM read skipped: %s. Trying fallback file.", exc)
        
    # 2. Try reading from config.json fallback
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                config["agent_id"] = data.get("agent_id")
                config["jwt_token"] = data.get("jwt_token")
                logger.info("[Config] Successfully read agent registration from fallback config.json.")
                return config
    except Exception as exc:
        logger.warning("[Config] Fallback config file read failed: %s", exc)
        
    return config


def save_cached_config(agent_id: str, jwt_token: str) -> None:
    """Saves configuration (agent_id, jwt_token) to HKLM and fallback config.json file."""
    # 1. Try writing to HKLM
    try:
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EnterpriseMonitorAgent", 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, "AgentID", 0, winreg.REG_SZ, agent_id)
            winreg.SetValueEx(key, "jwt_token", 0, winreg.REG_SZ, jwt_token)
            logger.info("[Config] Successfully saved agent registration config to HKLM.")
    except Exception as exc:
        logger.warning("[Config] Failed to save config to HKLM: %s", exc)

    # 2. Save to fallback config.json
    try:
        if not os.path.exists(CONFIG_DIR):
            os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"agent_id": agent_id, "jwt_token": jwt_token}, f, indent=4)
        logger.info("[Config] Successfully saved agent registration config to fallback config.json.")
    except Exception as exc:
        logger.error("[Config] Failed to save config to fallback config.json: %s", exc)


def get_jittered_sleep(interval: float = JITTER_INTERVAL_SECONDS, jitter: float = JITTER_FACTOR) -> float:
    """Calculates mathematically randomized sleep interval with jitter."""
    adjustment = interval * random.uniform(0, jitter)
    if random.choice([True, False]):
        return interval + adjustment
    else:
        return interval - adjustment


# ── The Service Orchestrator Class ────────────────────────────────────────────

class EndpointWatchdogService(win32serviceutil.ServiceFramework):
    """Windows service wrapper for the endpoint monitoring loop."""

    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = SERVICE_DISPLAY_NAME
    _svc_description_ = SERVICE_DESCRIPTION

    def __init__(self, args):
        super().__init__(args)
        self.stop_event = win32event.CreateEvent(None, 0, 0, None)
        self.logger = logger
        self.courier = None
        self.agent_id = None
        self.jwt_token = None
        self.fingerprinter = HardwareFingerprinter()
        self.tpm = TPMController()
        self.shell = RemoteShell()
        self.base_url = None
        self.last_known_hostname = socket.gethostname()
        self.clipboard_stop_event = threading.Event()
        self.clipboard_thread = None

    def SvcStop(self):
        """Shutdown invoked by Service Control Manager."""
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        servicemanager.LogInfoMsg("Stop request received by watchdog service. Signaling events...")
        
        # Signal stop events for both loop and clipboard monitor
        win32event.SetEvent(self.stop_event)
        self.clipboard_stop_event.set()
        
        if self.clipboard_thread and self.clipboard_thread.is_alive():
            self.clipboard_thread.join(timeout=2.0)
            
        self.logger.info("[Service] Watchdog service stopped successfully.")

    def SvcDoRun(self):
        """Service loop entry point."""
        servicemanager.LogInfoMsg("Watchdog service starting.")
        self.logger.info("[Service] SvcDoRun started.")

        # --- Step 1: Initialize local thread-safe WAL database queue ---
        local_storage.initialize_local_db()

        # --- Step 2: Spin up the Clipboard Monitor Thread ---
        # Runs inside Session 0 context, polling sequences safely
        def clipboard_callback(text: str) -> None:
            self.logger.warning("[CLIPBOARD INTERCEPT] Captured text: '%s'", text[:50] + ("..." if len(text) > 50 else ""))
            local_storage.enqueue_telemetry_log({
                "event_type": "Clipboard",
                "payload": {"clipboard_text": text},
                "timestamp": time.time()
            })

        def clipboard_polling_loop():
            while not self.clipboard_stop_event.is_set():
                res = monitoring_core.get_clipboard_from_ui()
                if res and res.get("changed"):
                    clipboard_callback(res.get("text", ""))
                self.clipboard_stop_event.wait(1.0)

        self.clipboard_thread = threading.Thread(
            target=clipboard_polling_loop,
            name="ServiceClipboardMonitor",
            daemon=True
        )
        self.clipboard_thread.start()
        self.logger.info("[Service] Clipboard background monitor started thread.")

        # --- Step 3: Server Discovery ---
        # Blocks here until server resolves or service is stopped
        if not self._discover_server():
            self.logger.info("[Service] Stopped during discovery phase.")
            return

        # Initialize dumb courier with resolved URL
        self.courier = EndpointCourier(self.base_url)

        # --- Step 4: The Main Service Loop ---
        self.main()

    def _discover_server(self) -> bool:
        """Cascade server discovery loop. Returns True if resolved, False if stopped."""
        _RETRY_INTERVAL = 30
        
        while True:
            # Check if stop event is signaled
            if win32event.WaitForSingleObject(self.stop_event, 0) == win32event.WAIT_OBJECT_0:
                return False

            self.logger.info("[Service] Running multi-stage server discovery...")
            resolved_url = resolve_admin_backend()

            if resolved_url:
				# Store URL and complete successfully
                self.base_url = resolved_url
                self.logger.info("[Service] Server discovered successfully: %s", resolved_url)
                servicemanager.LogInfoMsg(f"Admin backend resolved at {resolved_url}.")
                return True

            self.logger.warning("[Service] Server discovery failed. Retrying in %ds...", _RETRY_INTERVAL)
            
            # Sleep in short increments to allow rapid SvcStop response
            elapsed = 0
            while elapsed < _RETRY_INTERVAL:
                if win32event.WaitForSingleObject(self.stop_event, 1000) == win32event.WAIT_OBJECT_0:
                    return False
                elapsed += 1

    def _register_agent(self) -> bool:
        """Initiates Zero-Trust TPM registration and saves identity config."""
        self.logger.info("[Service] Initiating Zero-Trust TPM registration...")
        hostname = socket.gethostname()
        try:
            ip_address = socket.gethostbyname(hostname)
        except Exception:
            ip_address = "127.0.0.1"
        os_version = platform.platform()

        while True:
            # Check if stop event is signaled before executing another registration retry
            if win32event.WaitForSingleObject(self.stop_event, 0) == win32event.WAIT_OBJECT_0:
                return False

            try:
                hw_hashes = self.fingerprinter.get_hashes()
                pub_key = self.tpm.generate_keys()
                timestamp = time.time()

                registration_payload = {
                    "hostname": hostname,
                    "ip_address": ip_address,
                    "os_version": os_version,
                    "timestamp": timestamp,
                    "hardware_hashes": {
                        "hash_mb": hw_hashes.get("hash_mb", "UNKNOWN"),
                        "hash_cpu": hw_hashes.get("hash_cpu", "UNKNOWN"),
                        "hash_ssd": hw_hashes.get("hash_ssd", "UNKNOWN")
                    },
                    "tpm_public_key": pub_key
                }

                # Cryptographically sign the payload
                serialized_payload = json.dumps(registration_payload, sort_keys=True)
                signature = self.tpm.sign_payload(serialized_payload)
                registration_payload["signature"] = signature

                received_id = self.courier.register_agent(registration_payload)

                if received_id:
                    self.agent_id = received_id
                    self.jwt_token = received_id
                    save_cached_config(self.agent_id, self.jwt_token)
                    self.logger.info("[Service] Registration successful. ID: %s", self.agent_id)
                    return True
                else:
                    self.logger.warning("[Service] Registration failed. Backend offline? Retrying in 10s...")
                    # Responsive wait
                    elapsed = 0
                    while elapsed < 10:
                        if win32event.WaitForSingleObject(self.stop_event, 1000) == win32event.WAIT_OBJECT_0:
                            return False
                        elapsed += 1
            except Exception as e:
                self.logger.error("[Service] Error during registration handshake: %s. Retrying in 10s...", e)
                # Responsive wait
                elapsed = 0
                while elapsed < 10:
                    if win32event.WaitForSingleObject(self.stop_event, 1000) == win32event.WAIT_OBJECT_0:
                        return False
                    elapsed += 1

    def _run_monitoring_iteration(self) -> None:
        """Run telemetry capture, log sync, and remote command polling."""
        try:
            # A. Registration Handshake
            if not self.agent_id or not self.jwt_token:
                config = load_cached_config()
                self.agent_id = config.get("agent_id")
                self.jwt_token = config.get("jwt_token")

            if not self.agent_id or not self.jwt_token:
                if not self._register_agent():
                    return

            try:
                cycle_start = time.time()
                self.logger.info("[Service] Starting monitoring iteration pass.")

                # B. Telemetry Gathering & WAL Queuing
                processes = monitoring_core.get_running_processes()
                notifier_running = any(p.get("name", "").lower() == "notifier_ui.exe" for p in processes)

                local_storage.enqueue_telemetry_log({
                    "event_type": "Process_Snapshot",
                    "payload": {"processes": processes},
                    "timestamp": cycle_start
                })

                if not notifier_running:
                    self.logger.warning("[Service] UI Tamper detected: notifierUI.exe is not running.")
                    local_storage.enqueue_telemetry_log({
                        "event_type": "System_Error",
                        "payload": {
                            "message": "Notifier UI process was missing and has been restarted (UI Tampering)."
                        },
                        "timestamp": int(time.time())
                    })
                    
                    # Fix pathing for PyInstaller and Inno Setup structure
                    def get_app_dir() -> str:
                        if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
                            return os.path.dirname(sys.executable)
                        return os.path.dirname(os.path.abspath(__file__))

                    app_dir = get_app_dir()
                    # When deployed by Inno Setup, the UI is in "UI_Module". During dev, it's "notifier_ui.dist".
                    ui_folder = "UI_Module" if os.path.exists(os.path.join(app_dir, "UI_Module")) else "notifier_ui.dist"
                    
                    exe_path = os.path.join(app_dir, ui_folder, "notifier_ui.exe")
                    py_path = os.path.join(app_dir, "notifier_ui.py")
                    
                    self.logger.info("[Service] Attempting to auto-restart UI in the active user session...")
                    if os.path.exists(exe_path):
                        success = monitoring_core.launch_in_active_session(exe_path)
                    else:
                        # Fallback for development/testing
                        success = monitoring_core.launch_in_active_session(sys.executable, f'"{py_path}"')
                        
                    if success:
                        self.logger.info("[Service] UI process successfully re-launched.")
                        time.sleep(2)  # Give the UI 2 seconds to boot the RPC server
                        try:
                            from multiprocessing.connection import Client
                            with Client(('localhost', 40404), authkey=b'omniguard_secret') as conn:
                                conn.send('toast_tamper')
                        except Exception as e:
                            self.logger.error(f"[Service] Failed to trigger tamper toast: {e}")
                    else:
                        self.logger.error("[Service] Failed to re-launch UI process in the active session.")

                drives = monitoring_core.detect_current_drives()
                peripherals = monitoring_core.detect_peripheral_drives(drives)
                local_storage.enqueue_telemetry_log({
                    "event_type": "USB_Event",
                    "payload": {
                        "all_drives": drives,
                        "peripherals": peripherals
                    },
                    "timestamp": cycle_start
                })

                active_window = monitoring_core.get_active_window()
                local_storage.enqueue_telemetry_log({
                    "event_type": "Active_Window",
                    "payload": {"active_window": active_window},
                    "timestamp": cycle_start
                })

                history_data = monitoring_core.extract_browser_history(hours_back=240)
                if history_data.get("status") == "success":
                    import json, hashlib
                    history_json = json.dumps(history_data.get("history", []), sort_keys=True)
                    history_hash = hashlib.md5(history_json.encode()).hexdigest()
                    
                    if history_hash != getattr(self, "last_history_hash", None):
                        self.last_history_hash = history_hash
                        local_storage.enqueue_telemetry_log({
                            "event_type": "Browser_History",
                            "payload": history_data,
                            "timestamp": cycle_start
                        })
                else:
                    logger.error(f"Browser History Extraction Failed: {history_data.get('error_message')}")

                current_hostname = socket.gethostname()
                if current_hostname != self.last_known_hostname:
                    local_storage.enqueue_telemetry_log({
                        "event_type": "System_Error",
                        "payload": {"message": f"Hostname changed from {self.last_known_hostname} to {current_hostname}"},
                        "timestamp": cycle_start
                    })
                    self.last_known_hostname = current_hostname

                # Continuous screenshots disabled. Screenshots are now on-demand via commands.

                # D. Transmit Offline Telemetry Log Queue
                pending_logs = local_storage.fetch_pending_logs(batch_size=50)
                if pending_logs:
                    successfully_sent = []
                    for log in pending_logs:
                        success = self.courier.upload_log(
                            agent_id=self.agent_id,
                            event_type=log["event_type"],
                            event_data=log["event_data"],
                            token=self.jwt_token
                        )
                        if success:
                            successfully_sent.append(log["id"])
                    
                    if successfully_sent:
                        local_storage.purge_transmitted_logs(successfully_sent)

                # E. BEACON POLLING & REMOTE COMMAND EXECUTION
                commands = self.courier.send_beacon(self.agent_id, self.jwt_token)

                if commands:
                    for cmd in commands:
                        cmd_id = cmd.get("id")
                        cmd_string = cmd.get("command_string", "").strip()

                        # win32 process termination kill switch
                        if cmd_string.lower().startswith("kill "):
                            try:
                                pid_to_kill = int(cmd_string.split(" ", 1)[1].strip())
                                kill_result = monitoring_core.kill_process(pid_to_kill)
                                if isinstance(kill_result, tuple):
                                    success, msg = kill_result
                                else:
                                    success = bool(kill_result)
                                    msg = ""
                                
                                # (Removed submit_command_result because kill commands don't have a result endpoint and share IDs with RemoteCommands)
                                self.logger.info("[+] Executed kill command: success=%s", success)
                            except Exception as err:
                                self.logger.error("[-] Failed to parse or execute kill command: %s", err)
                        elif cmd_string.lower() == "screenshot":
                            self.logger.info("[*] Executing on-demand screenshot command...")
                            screenshot_data = monitoring_core.capture_screenshot()
                            
                            if screenshot_data.get("status") == "success":
                                file_path = screenshot_data.get("file_path")
                                if file_path and os.path.exists(file_path):
                                    upload_success = self.courier.upload_screenshot(self.agent_id, file_path, self.jwt_token)
                                    try:
                                        os.remove(file_path)
                                    except Exception as err:
                                        self.logger.error("[!] Failed to delete local screenshot file: %s", err)
                                    
                                else:
                                    self.logger.error("[!] Screenshot captured but file not found.")
                            else:
                                self.logger.error("[!] Screenshot capture failed: %s", screenshot_data.get('error_message'))
                            
                            self.logger.info("[+] Executed screenshot command.")

                        else:
                            self.logger.warning("[!] Unknown beacon command type: %s", cmd_string)

                # --- F. TERMINAL COMMANDS POLLING ---
                remote_cmds = self.courier.get_pending_commands(self.agent_id, self.jwt_token)
                if remote_cmds:
                    self.logger.warning("[!] Received %d remote terminal command(s)!", len(remote_cmds))
                    for rcmd in remote_cmds:
                        rcmd_id = rcmd.get("id")
                        cmd_string = rcmd.get("command_string", "").strip()
                        self.logger.warning("[*] Executing terminal command [%d]: '%s'", rcmd_id, cmd_string)
                        result_dict = self.shell.execute(cmd_string)
                        self.courier.submit_command_result(rcmd_id, result_dict, self.jwt_token)
                        self.logger.info("[+] Executed terminal command and submitted result.")

            except StaleIdentityError as exc:
                self.logger.warning(
                    "[Service] CRITICAL: Current agent identity is stale or untrusted by host server (HTTP 404): %s",
                    exc
                )
                # Clear active runtime memory
                self.agent_id = None
                self.jwt_token = None
                
                # Safely clear the cached identity configuration key
                save_cached_config("", "")
                
                self.logger.info("[Service] Starting self-re-registration subroutine...")
                self._register_agent()
                self.logger.info("[Service] Re-registration completed. Resuming iteration loops smoothly.")

        except Exception as exc:
            self.logger.exception("[Service] Critical failure in loop iteration: %s", exc)
            servicemanager.LogErrorMsg(f"Monitoring iteration failed: {exc}")

    def main(self) -> None:
        """Main service loop checking stop event utilizing math jitter sleep."""
        servicemanager.LogInfoMsg("Watchdog service loop entered.")
        self.logger.info("[Service] Watchdog service loop entered.")

        while True:
            # 1. Run iterative monitoring pass
            self._run_monitoring_iteration()

            # 2. Get mathematically jittered sleep duration (8.0s - 12.0s)
            sleep_time = get_jittered_sleep(JITTER_INTERVAL_SECONDS, JITTER_FACTOR)
            
            # 3. Perform a responsive win32 sleep wait (SCM stop interrupts immediately)
            wait_result = win32event.WaitForSingleObject(self.stop_event, int(sleep_time * 1000))
            if wait_result == win32event.WAIT_OBJECT_0:
                break

        servicemanager.LogInfoMsg("Watchdog service loop exiting cleanly.")
        self.logger.info("[Service] Service loop stopped.")


def main() -> None:
    """Entry point."""
    if len(sys.argv) == 1:
        # When started by Windows Service Control Manager, sys.argv is empty.
        # win32serviceutil.HandleCommandLine does NOT work inside compiled executables.
        # We MUST manually initialize and dispatch the service!
        try:
            servicemanager.Initialize()
            servicemanager.PrepareToHostSingle(EndpointWatchdogService)
            servicemanager.StartServiceCtrlDispatcher()
        except Exception as e:
            logger.error("Failed to start service dispatcher: %s", e)
    else:
        # If run with arguments (like 'install', 'debug', 'start'), use standard HandleCommandLine
        win32serviceutil.HandleCommandLine(EndpointWatchdogService)


if __name__ == "__main__":
    main()
