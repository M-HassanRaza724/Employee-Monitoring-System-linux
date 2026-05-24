"""Console Runner for the Endpoint Engine.

This script bypasses the Windows Service Control Manager entirely, allowing
us to test the C2 logic pipeline and ALL monitoring_core sensors directly 
in the terminal with thread-safe offline SQLite WAL persistence, TPM payload signing,
dumb courier synchronous communication, and math-jittered execution loops.
"""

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

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - [%(threadName)s] - %(message)s',
    handlers=[
        logging.FileHandler("endpoint_console_test.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("ConsoleRunner")

# Ensure the sibling imports can be resolved
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Sibling Imports
import monitoring_core
import local_storage
from network_client import EndpointCourier, resolve_admin_backend, StaleIdentityError
from crypto_vault import HardwareFingerprinter, TPMController
from remote_shell import RemoteShell

# Path Configurations
CONFIG_DIR = r"C:\ProgramData\EnterpriseMonitorAgent"
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# Mathematical Jitter Configuration
JITTER_INTERVAL_SECONDS = 10.0
JITTER_FACTOR = 0.20


# ── Configuration Management ──────────────────────────────────────────────────

def load_cached_config() -> dict:
    """Loads configuration (agent_id, jwt_token) from HKLM or fallback config.json file."""
    config = {"agent_id": None, "jwt_token": None}
    
    # 1. Try reading from HKLM (SYSTEM level or Admin mode runs)
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EnterpriseMonitorAgent") as key:
            config["agent_id"] = winreg.QueryValueEx(key, "AgentID")[0]
            config["jwt_token"] = winreg.QueryValueEx(key, "jwt_token")[0]
            logger.info("[Config] Successfully read agent registration from HKLM.")
            return config
    except Exception as exc:
        logger.debug("[Config] HKLM read skipped (Permission or key missing): %s. Checking fallback file.", exc)
        
    # 2. Try reading from config.json fallback (standard User/Interactive mode runs)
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
        logger.warning("[Config] Failed to save config to HKLM (Permission restriction?): %s", exc)

    # 2. Save to fallback config.json
    try:
        if not os.path.exists(CONFIG_DIR):
            os.makedirs(CONFIG_DIR, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"agent_id": agent_id, "jwt_token": jwt_token}, f, indent=4)
        logger.info("[Config] Successfully saved agent registration config to fallback config.json.")
    except Exception as exc:
        logger.error("[Config] Failed to save config to fallback config.json: %s", exc)


def register_agent(courier, fingerprinter, tpm, hostname, ip_address, os_version) -> tuple[str, str]:
    """Negotiates a new identity via Zero-Trust TPM registration."""
    logger.info("[*] Initiating Zero-Trust TPM registration...")
    while True:
        try:
            hw_hashes = fingerprinter.get_hashes()
            pub_key = tpm.generate_keys()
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
            
            # Cryptographically sign the registration payload using TPM controller
            serialized_payload = json.dumps(registration_payload, sort_keys=True)
            signature = tpm.sign_payload(serialized_payload)
            registration_payload["signature"] = signature

            logger.info("[*] Sending signed registration payload to backend...")
            received_id = courier.register_agent(registration_payload)

            if received_id:
                agent_id = received_id
                jwt_token = received_id # Standardized to identical string token
                save_cached_config(agent_id, jwt_token)
                logger.info("[+] SUCCESS! Registered with Agent ID: %s", agent_id)
                return agent_id, jwt_token
            else:
                logger.warning("[-] Registration failed (Courier failed or server rejected). Retrying in 10s...")
                time.sleep(10)
        except Exception as e:
            logger.error("[-] Error during registration handshake: %s. Retrying in 10s...", e)
            time.sleep(10)


# ── Callbacks & Utilities ─────────────────────────────────────────────────────

def clipboard_callback(text: str) -> None:
    """Callback fired by background monitoring thread when clipboard text changes."""
    logger.warning("[CLIPBOARD INTERCEPT] Captured text: '%s'", text[:100] + ("..." if len(text) > 100 else ""))
    
    # Enqueue in offline transaction log queue
    log_item = {
        "event_type": "Clipboard",
        "payload": {"clipboard_text": text},
        "timestamp": time.time()
    }
    local_storage.enqueue_telemetry_log(log_item)


def get_jittered_sleep(interval: float = JITTER_INTERVAL_SECONDS, jitter: float = JITTER_FACTOR) -> float:
    """Calculates mathematically randomized sleep interval with jitter."""
    adjustment = interval * random.uniform(0, jitter)
    if random.choice([True, False]):
        return interval + adjustment
    else:
        return interval - adjustment


# ── Main Suite Runner ─────────────────────────────────────────────────────────

def main():
    logger.info("==================================================")
    logger.info(" INITIATING FULL COURIER-ORCHESTRATOR TEST SUITE ")
    logger.info("==================================================")

    clipboard_stop_event = None
    clipboard_thread = None

    try:
        # --- Step 1: Initialize local thread-safe WAL database queue ---
        logger.info("[*] Initializing offline transaction storage layer...")
        local_storage.initialize_local_db()

        # --- Step 2: Spin up the Clipboard Monitor Thread ---
        clipboard_stop_event = threading.Event()
        clipboard_thread = threading.Thread(
            target=monitoring_core.monitor_clipboard,
            args=(clipboard_callback, 1.0, clipboard_stop_event),
            name="ClipboardMonitor",
            daemon=True
        )
        clipboard_thread.start()
        logger.info("[*] Clipboard background monitor started thread.")

        # --- Step 3: Server Discovery ---
        courier = EndpointCourier()
        logger.info("[*] Phase 1: Cascade Server Discovery...")
        discovered_url = resolve_admin_backend()

        if not discovered_url:
            logger.error("[!] Discovery failed. (Check server). Falling back to localhost...")
            courier.set_base_url("http://127.0.0.1:8000")
        else:
            logger.info("[+] Discovery Successful: %s", discovered_url)
            courier.set_base_url(discovered_url)

        # --- Step 4: Loading or Initiating Registration Handshake ---
        config = load_cached_config()
        agent_id = config.get("agent_id")
        jwt_token = config.get("jwt_token")

        fingerprinter = HardwareFingerprinter()
        tpm = TPMController()
        shell = RemoteShell()

        hostname = socket.gethostname()
        try:
            ip_address = socket.gethostbyname(hostname)
        except Exception:
            ip_address = "127.0.0.1"
        os_version = platform.platform()
        last_known_hostname = hostname

        if not agent_id or not jwt_token:
            agent_id, jwt_token = register_agent(
                courier, fingerprinter, tpm, hostname, ip_address, os_version
            )
        else:
            logger.info("[+] Resumed session using cached credentials. Agent ID: %s", agent_id)

        # --- Step 5: Main Orchestration Loop ---
        logger.info("[*] Entering main loop execution cycle...\n")
        while True:
            try:
                cycle_start = time.time()
                logger.info("--- Starting Telemetry Collection Cycle ---")

                # --- A. TELEMETRY GATHERING & OFFLINE QUEUING ---
                
                # 1. Process Enumeration & UI Tamper detection
                processes = monitoring_core.get_running_processes()
                notifier_running = any(p.get("name", "").lower() == "notifier_ui.exe" for p in processes)
                
                local_storage.enqueue_telemetry_log({
                    "event_type": "Process_Snapshot",
                    "payload": {"processes": processes},
                    "timestamp": cycle_start
                })

                if not notifier_running:
                    logger.warning("[!] Alert: notifierUI.exe is NOT running! Enqueuing UI Tamper alert.")
                    # local_storage.enqueue_telemetry_log({
                    #     "event_type": "Flagged_Process",
                    #     "payload": {"message": "notifierUI.exe is missing from the process list (UI Tampering)"},
                    #     "timestamp": cycle_start
                    # })
                    local_storage.enqueue_telemetry_log({
                        "event_type": "System_Error",  # <--- Changed from Flagged_Process
                        "payload": {"message": "Notifier UI process was missing and has been restarted."},
                        "timestamp": int(time.time())
                    })
                    
                    # Auto-Restart (Console Runner)
                    exe_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notifier_ui.dist", "notifier_ui.exe")
                    py_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notifier_ui.py")
                    
                    logger.info("[*] Attempting to auto-restart UI in the active user session...")
                    if os.path.exists(exe_path):
                        success = monitoring_core.launch_in_active_session(exe_path)
                        if not success:
                            # Developer Fallback: Since console_runner is run in Session 1, the breakout API will fail.
                            import subprocess
                            subprocess.Popen([exe_path], cwd=os.path.dirname(exe_path), creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
                            success = True
                    else:
                        success = monitoring_core.launch_in_active_session(sys.executable, f'"{py_path}"')
                        if not success:
                            # Developer Fallback for raw .py script
                            import subprocess
                            subprocess.Popen([sys.executable, py_path])
                            success = True
                        
                    if success:
                        logger.info("[+] Successfully restarted notifier UI.")
                    else:
                        logger.error("[!] Failed to restart notifier UI.")

                # 2. USB/Peripheral Drive detection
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

                # 3. Active Window Focus tracking
                active_window = monitoring_core.get_active_window()
                local_storage.enqueue_telemetry_log({
                    "event_type": "Active_Window",
                    "payload": {"active_window": active_window},
                    "timestamp": cycle_start
                })

                # 4. Chrome Browser History extraction
                history_data = monitoring_core.extract_browser_history(hours_back=240)
                if history_data.get("status") == "success":
                    import json, hashlib
                    history_json = json.dumps(history_data.get("history", []), sort_keys=True)
                    history_hash = hashlib.md5(history_json.encode()).hexdigest()
                    
                    if history_hash != globals().get("last_history_hash"):
                        globals()["last_history_hash"] = history_hash
                        local_storage.enqueue_telemetry_log({
                            "event_type": "Browser_History",
                            "payload": history_data,
                            "timestamp": cycle_start
                        })
                else:
                    logger.error(f"Browser History Extraction Failed: {history_data.get('error_message')}")

                # 5. Host Drift Alert detection
                current_hostname = socket.gethostname()
                if current_hostname != last_known_hostname:
                    logger.warning("[!] Alert: Hostname changed from %s to %s!", last_known_hostname, current_hostname)
                    local_storage.enqueue_telemetry_log({
                        "event_type": "System_Error",
                        "payload": {"message": f"Hostname changed from {last_known_hostname} to {current_hostname}"},
                        "timestamp": cycle_start
                    })
                    last_known_hostname = current_hostname

                # Continuous screenshots disabled. Screenshots are now on-demand via commands.
                # --- C. OFFLINE QUEUE TRANSMISSION ---
                pending_logs = local_storage.fetch_pending_logs(batch_size=50)
                if pending_logs:
                    logger.info("[*] Syncing %d pending offline logs with server...", len(pending_logs))
                    successfully_sent_ids = []
                    
                    for log in pending_logs:
                        # Upload synchronous logs dumb payload
                        success = courier.upload_log(
                            agent_id=agent_id,
                            event_type=log["event_type"],
                            event_data=log["event_data"],
                            token=jwt_token
                        )
                        if success:
                            successfully_sent_ids.append(log["id"])
                    
                    # Standardized Transactional Purge ONLY on direct Courier delivery verification
                    if successfully_sent_ids:
                        local_storage.purge_transmitted_logs(successfully_sent_ids)
                        logger.info("[+] Safely purged %d synced logs from offline db.", len(successfully_sent_ids))
                    else:
                        logger.info("[*] Offline database log queue is empty.")

                # --- D. BEACON POLLING & REMOTE COMMAND EXECUTION ---
                logger.info("[*] Polling beacon for remote command execution...")
                
                # Send beacon heartbeat to backend and fetch pending commands simultaneously
                commands = courier.send_beacon(agent_id, jwt_token)
                
                if commands:
                    logger.warning("[!] Received %d command(s) from C2 console server!", len(commands))
                    for cmd in commands:
                        cmd_id = cmd.get("id")
                        cmd_string = cmd.get("command_string", "").strip()
                        logger.warning("[*] Executing remote command [%d]: '%s'", cmd_id, cmd_string)

                        # 1. Engage process management forceful kill switch
                        if cmd_string.lower().startswith("kill "):
                            try:
                                pid_to_kill = int(cmd_string.split(" ", 1)[1].strip())
                                logger.warning("[!] Invoking Win32 TerminateProcess API on PID %d...", pid_to_kill)
                                kill_result = monitoring_core.kill_process(pid_to_kill)
                                if isinstance(kill_result, tuple):
                                    success, msg = kill_result
                                else:
                                    success = bool(kill_result)
                                    msg = ""
                                # (Removed submit_command_result because kill commands don't have a result endpoint and share IDs with RemoteCommands)
                                logger.info("[+] Executed kill command: success=%s", success)
                            except (ValueError, IndexError) as err:
                                error_msg = f"Failed to parse PID from kill command: {err}"
                                logger.error("[-] %s", error_msg)
                        # 2. On-Demand Screenshot Capture
                        elif cmd_string.lower() == "screenshot":
                            logger.info("[*] Executing on-demand screenshot command...")
                            screenshot_data = monitoring_core.capture_screenshot()
                            
                            if screenshot_data.get("status") == "success":
                                file_path = screenshot_data.get("file_path")
                                if file_path and os.path.exists(file_path):
                                    upload_success = courier.upload_screenshot(agent_id, file_path, jwt_token)
                                    try:
                                        os.remove(file_path)
                                    except Exception as err:
                                        logger.error("[!] Failed to delete local screenshot file: %s", err)
                                    
                                    result_dict = {
                                        "output": "Screenshot captured and uploaded successfully." if upload_success else "Screenshot captured but upload failed.",
                                        "error": "" if upload_success else "Upload failed.",
                                        "exit_code": 0 if upload_success else -1,
                                        "execution_time_ms": 0,
                                        "cwd": shell.current_directory,
                                        "blocked": False,
                                        "blocked_reason": None
                                    }
                                else:
                                    logger.error("[!] Screenshot captured but file not found.")
                            else:
                                logger.error("[!] Screenshot capture failed: %s", screenshot_data.get('error_message'))
                            
                            logger.info("[+] Executed screenshot command.")

                        else:
                            logger.warning("[!] Unknown beacon command type: %s", cmd_string)

                # --- E. TERMINAL COMMANDS POLLING ---
                remote_cmds = courier.get_pending_commands(agent_id, jwt_token)
                if remote_cmds:
                    logger.warning("[!] Received %d remote terminal command(s)!", len(remote_cmds))
                    for rcmd in remote_cmds:
                        rcmd_id = rcmd.get("id")
                        cmd_string = rcmd.get("command_string", "").strip()
                        logger.warning("[*] Executing terminal command [%d]: '%s'", rcmd_id, cmd_string)
                        result_dict = shell.execute(cmd_string)
                        courier.submit_command_result(rcmd_id, result_dict, jwt_token)
                        logger.info("[+] Executed terminal command and submitted result.")

            except StaleIdentityError as exc:
                logger.warning(
                    "[!] CRITICAL: Current agent identity is stale or untrusted by host server (HTTP 404): %s",
                    exc
                )
                # Clear active runtime memory
                agent_id = None
                jwt_token = None
                
                # Safely clear the cached identity configuration key
                save_cached_config("", "")
                
                logger.info("[*] Starting self-re-registration subroutine...")
                agent_id, jwt_token = register_agent(
                    courier, fingerprinter, tpm, hostname, ip_address, os_version
                )
                logger.info("[+] Re-registration completed. Resuming telemetry collection loops smoothly.")
                continue

            # Calculate and execute mathematically randomized sleep time
            sleep_sec = get_jittered_sleep(JITTER_INTERVAL_SECONDS, JITTER_FACTOR)
            logger.info("[*] Cycle complete. Sleeping for %.2fs (Mathematical Jitter applied).\n", sleep_sec)
            time.sleep(sleep_sec)

    except KeyboardInterrupt:
        logger.info("\n[*] KeyboardInterrupt detected. Terminating suite runner safely...")
        if clipboard_stop_event:
            clipboard_stop_event.set()
        if clipboard_thread and clipboard_thread.is_alive():
            clipboard_thread.join(timeout=2.0)
        logger.info("[*] Clipboard listener stopped. Goodbye.")


if __name__ == "__main__":
    main()