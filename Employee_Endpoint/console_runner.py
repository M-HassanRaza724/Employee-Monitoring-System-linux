"""Console Runner for the Endpoint Engine.

This script bypasses the Windows Service Control Manager entirely, allowing
us to test the C2 logic pipeline (Registration -> Telemetry -> Polling -> Execution)
directly in the terminal with aggressive print statements.
"""

import time
import socket
import platform
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("endpoint.log"),
        logging.StreamHandler(sys.stdout)
    ]
)

# Import our custom modules
import monitoring_core
from network_client import EndpointCourier, resolve_admin_backend

def main():
    logging.info("==================================================")
    logging.info(" INITIATING DISCOVERY TEST ")
    logging.info("==================================================")

    # ── Phase 1: Server Discovery ─────────────────────────────────────
    # Simulate the watchdog's _discover_server() loop so the console
    # runner exercises the exact same resolution cascade as production.
    courier = EndpointCourier()
    agent_id = None

    logging.info("[*] Phase 1: Server Discovery...")
    discovered_url = resolve_admin_backend()

    if not discovered_url:
        logging.error("[!] Discovery failed. Check if Backend is running and broadcasting.")
        return

    logging.info(f"[+] Discovery Successful: {discovered_url}")
    courier.set_base_url(discovered_url)

    # ── Phase 2: Gather local system info for registration ────────────
    hostname = socket.gethostname()
    try:
        ip_address = socket.gethostbyname(hostname)
    except Exception:
        logging.info("[!] Discovery failed. Check if Backend is running and broadcasting.")
        ip_address = "127.0.0.1"
    os_version = platform.platform()

    logging.info(f"[*] Local System: {hostname} ({ip_address}) - {os_version}")
    logging.info("[*] Entering Main Execution Loop...\n")

    # ── Phase 3: The Main Execution Loop ──────────────────────────────
    while True:
        try:
            # --- REGISTRATION ---
            if agent_id is None:
                logging.info("[*] Attempting to register with Backend...")
                agent_id = courier.register_agent(hostname, ip_address, os_version)
                
                if agent_id:
                    logging.info(f"[+] SUCCESS! Registered with Agent ID: {agent_id}")
                else:
                    logging.warning("[-] Registration failed (Server offline?). Retrying in 5s...")
                    time.sleep(5)
                    continue  # Skip the rest of the loop until registered

            # --- PHASE 2: TELEMETRY UPLOAD ---
            logging.info("\n[*] Gathering Telemetry...")
            
            # Get Processes
            processes = monitoring_core.get_running_processes()
            logging.info(f"    -> Found {len(processes)} running processes.")
            success_proc = courier.upload_telemetry(agent_id, "processes", {"processes": processes})
            logging.info(f"    -> Process upload success: {success_proc}")
            
            # Get Drives
            all_drives = monitoring_core.detect_current_drives()
            peripherals = monitoring_core.detect_peripheral_drives(all_drives)
            logging.info(f"    -> Found {len(peripherals)} peripheral drives.")
            success_drives = courier.upload_telemetry(agent_id, "drives", {"drives": peripherals})
            logging.info(f"    -> Drive upload success: {success_drives}")

            # --- PHASE 3: BEACON POLLING & EXECUTION ---
            logging.info("[*] Polling Beacon for pending commands...")
            commands = courier.poll_beacon(agent_id)
            
            if commands:
                logging.warning(f"[!] Received {len(commands)} command(s) from server!")
                for cmd_string in commands:
                    logging.info(f"    -> Executing: '{cmd_string}'")
                    
                    # Parse the command string (e.g., "kill 1042")
                    if cmd_string.lower().startswith("kill "):
                        try:
                            # Split by space and grab the number
                            pid_to_kill = int(cmd_string.split(" ")[1])
                            logging.warning(f"    [!] Engaging Win32 TerminateProcess on PID {pid_to_kill}...")
                            
                            success, msg = monitoring_core.kill_process(pid_to_kill)
                            
                            if success:
                                logging.info(f"    [+] TARGET DOWN. PID {pid_to_kill} terminated successfully.")
                            else:
                                logging.error(f"    [-] MISSED. Failed to terminate PID {pid_to_kill}. Reason: {msg}")
                        except ValueError:
                            logging.error(f"    [-] Error parsing PID from command: {cmd_string}")
                        except Exception as e:
                            logging.error(f"    [-] Unexpected error during kill execution: {e}")
            else:
                logging.info("[*] No pending commands.")

        except Exception as e:
            # Catch-all to ensure the loop never dies
            logging.error(f"[!] CRITICAL LOOP ERROR: {e}")

        # Sleep before the next cycle
        logging.info("[*] Cycle complete. Sleeping for 5 seconds...\n")
        time.sleep(5)

if __name__ == "__main__":
    main()
