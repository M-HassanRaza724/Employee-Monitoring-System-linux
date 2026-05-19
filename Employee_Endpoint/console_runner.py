"""Console Runner for the Endpoint Engine.

This script bypasses the Windows Service Control Manager entirely, allowing
us to test the C2 logic pipeline and ALL monitoring_core sensors directly 
in the terminal with aggressive print statements.
"""

import time
import socket
import platform
import logging
import sys
import threading

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("endpoint_console_test.log"),
        logging.StreamHandler(sys.stdout)
    ]
)

# Import our custom modules
import monitoring_core
from network_client import EndpointCourier, resolve_admin_backend

def clipboard_callback(text: str) -> None:
    """Callback fired whenever the user copies text to the clipboard."""
    logging.warning(f"    [CLIPBOARD INTERCEPT] '{text}'")

def main():
    logging.info("==================================================")
    logging.info(" INITIATING FULL SENSOR TEST SUITE ")
    logging.info("==================================================")

    # ── Spin up the Clipboard Monitor Thread ──────────────────────────
    # Because monitor_clipboard is a blocking while loop, it must run
    # in its own background thread so it doesn't freeze the console runner.
    clipboard_stop_event = threading.Event()
    clipboard_thread = threading.Thread(
        target=monitoring_core.monitor_clipboard,
        args=(clipboard_callback, 1.0, clipboard_stop_event),
        daemon=True
    )
    clipboard_thread.start()
    logging.info("[*] Clipboard background monitor started.")

    # ── Phase 1: Server Discovery ─────────────────────────────────────
    courier = EndpointCourier()
    agent_id = None

    logging.info("[*] Phase 1: Server Discovery...")
    discovered_url = resolve_admin_backend()

    if not discovered_url:
        logging.error("[!] Discovery failed. (Check if backend is broadcasting). Simulating offline mode...")
        # Fallback for local testing if server is completely offline
        courier.set_base_url("http://127.0.0.1:8000")
    else:
        logging.info(f"[+] Discovery Successful: {discovered_url}")
        courier.set_base_url(discovered_url)

    # ── Phase 2: Gather local system info for registration ────────────
    hostname = socket.gethostname()
    try:
        ip_address = socket.gethostbyname(hostname)
    except Exception:
        ip_address = "127.0.0.1"
    os_version = platform.platform()

    logging.info(f"[*] Local System: {hostname} ({ip_address}) - {os_version}")
    logging.info("[*] Entering Main Execution Loop...\n")

    # ── Phase 3: The Main Execution Loop ──────────────────────────────
    try:
        while True:
            # --- REGISTRATION ---
            if agent_id is None:
                logging.info("[*] Attempting to register with Backend...")
                # Note: Still using the old Phase 1 register_agent signature for testing
                agent_id = courier.register_agent(hostname, ip_address, os_version)
                
                if agent_id:
                    logging.info(f"[+] SUCCESS! Registered with Agent ID: {agent_id}")
                else:
                    logging.warning("[-] Registration failed (Server offline?). Retrying in 5s...")
                    time.sleep(5)
                    continue

            # --- PHASE 2: TELEMETRY GATHERING ---
            logging.info("\n[*] Gathering Telemetry from ALL Sensors...")
            
            # 1. Active Window
            active_window = monitoring_core.get_active_window()
            logging.info(f"    -> Active Window: '{active_window}'")
            courier.upload_telemetry(agent_id, "active_window", {"active_window": active_window})

            # 2. Processes
            processes = monitoring_core.get_running_processes()
            logging.info(f"    -> Found {len(processes)} running processes.")
            courier.upload_telemetry(agent_id, "processes", {"processes": processes})
            
            # 3. Drives & USBs
            all_drives = monitoring_core.detect_current_drives()
            peripherals = monitoring_core.detect_peripheral_drives(all_drives)
            logging.info(f"    -> Found {len(peripherals)} peripheral drives.")
            courier.upload_telemetry(agent_id, "drives", {"drives": peripherals})

            # 4. Stealth Screenshot
            screenshot_data = monitoring_core.capture_screenshot()
            if screenshot_data.get("status") == "success":
                logging.info(f"    -> Screenshot captured: {screenshot_data.get('file_path')}")
                courier.upload_telemetry(agent_id, "screenshot", screenshot_data)
            else:
                logging.error(f"    -> Screenshot failed: {screenshot_data.get('error_message')}")

            # 5. Browser History (Chrome)
            history_data = monitoring_core.extract_browser_history(hours_back=1)
            if history_data.get("status") == "success":
                hist_len = len(history_data.get("history", []))
                logging.info(f"    -> Extracted {hist_len} recent Chrome history records.")
                courier.upload_telemetry(agent_id, "browser_history", history_data)
            else:
                logging.error(f"    -> Browser history extraction failed: {history_data.get('error_message')}")

            # --- PHASE 3: BEACON POLLING & EXECUTION ---
            logging.info("[*] Polling Beacon for pending commands...")
            commands = courier.poll_beacon(agent_id)
            
            if commands:
                logging.warning(f"[!] Received {len(commands)} command(s) from server!")
                for cmd_string in commands:
                    logging.info(f"    -> Executing: '{cmd_string}'")
                    
                    if cmd_string.lower().startswith("kill "):
                        try:
                            pid_to_kill = int(cmd_string.split(" ")[1])
                            logging.warning(f"    [!] Engaging Win32 TerminateProcess on PID {pid_to_kill}...")
                            success, msg = monitoring_core.kill_process(pid_to_kill)
                            if success:
                                logging.info(f"    [+] TARGET DOWN. PID {pid_to_kill} terminated.")
                            else:
                                logging.error(f"    [-] MISSED. Failed to terminate PID {pid_to_kill}. Reason: {msg}")
                        except ValueError:
                            logging.error(f"    [-] Error parsing PID from command: {cmd_string}")
            else:
                logging.info("[*] No pending commands.")

            logging.info("[*] Cycle complete. Sleeping for 10 seconds...\n")
            time.sleep(10)

    except KeyboardInterrupt:
        logging.info("\n[*] Ctrl+C detected. Shutting down testing suite...")
        clipboard_stop_event.set()
        logging.info("[*] Goodbye.")

if __name__ == "__main__":
    main()