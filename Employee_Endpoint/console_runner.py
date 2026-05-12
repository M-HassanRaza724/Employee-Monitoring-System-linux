"""Console Runner for the Endpoint Engine.

This script bypasses the Windows Service Control Manager entirely, allowing
us to test the C2 logic pipeline (Registration -> Telemetry -> Polling -> Execution)
directly in the terminal with aggressive print statements.
"""

import time
import socket
import platform

# Import our custom modules
import monitoring_core
from network_client import EndpointCourier

def main():
    print("==================================================")
    print("🔥 INITIATING ENDPOINT CONSOLE RUNNER 🔥")
    print("==================================================")

    # 1. Initialize the Courier
    courier = EndpointCourier()
    agent_id = None

    # Gather system info for registration
    hostname = socket.gethostname()
    try:
        ip_address = socket.gethostbyname(hostname)
    except Exception:
        ip_address = "127.0.0.1"
    os_version = platform.platform()

    print(f"[*] Local System: {hostname} ({ip_address}) - {os_version}")
    print("[*] Entering Main Execution Loop...\n")

    # 2. The Main Execution Loop
    while True:
        try:
            # --- PHASE 1: REGISTRATION ---
            if agent_id is None:
                print("[*] Attempting to register with Backend...")
                agent_id = courier.register_agent(hostname, ip_address, os_version)
                
                if agent_id:
                    print(f"[+] SUCCESS! Registered with Agent ID: {agent_id}")
                else:
                    print("[-] Registration failed (Server offline?). Retrying in 5s...")
                    time.sleep(5)
                    continue  # Skip the rest of the loop until registered

            # --- PHASE 2: TELEMETRY UPLOAD ---
            print("\n[*] Gathering Telemetry...")
            
            # Get Processes
            processes = monitoring_core.get_running_processes()
            print(f"    -> Found {len(processes)} running processes.")
            success_proc = courier.upload_telemetry(agent_id, "processes", {"processes": processes})
            print(f"    -> Process upload success: {success_proc}")
            
            # Get Drives
            all_drives = monitoring_core.detect_current_drives()
            peripherals = monitoring_core.detect_peripheral_drives(all_drives)
            print(f"    -> Found {len(peripherals)} peripheral drives.")
            success_drives = courier.upload_telemetry(agent_id, "drives", {"drives": peripherals})
            print(f"    -> Drive upload success: {success_drives}")

            # --- PHASE 3: BEACON POLLING & EXECUTION ---
            print("[*] Polling Beacon for pending commands...")
            commands = courier.poll_beacon(agent_id)
            
            if commands:
                print(f"[!] Received {len(commands)} command(s) from server!")
                for cmd_string in commands:
                    print(f"    -> Executing: '{cmd_string}'")
                    
                    # Parse the command string (e.g., "kill 1042")
                    if cmd_string.lower().startswith("kill "):
                        try:
                            # Split by space and grab the number
                            pid_to_kill = int(cmd_string.split(" ")[1])
                            print(f"    [!] Engaging Win32 TerminateProcess on PID {pid_to_kill}...")
                            
                            success = monitoring_core.kill_process(pid_to_kill)
                            
                            if success:
                                print(f"    [+] TARGET DOWN. PID {pid_to_kill} terminated successfully.")
                            else:
                                print(f"    [-] MISSED. Failed to terminate PID {pid_to_kill}.")
                        except ValueError:
                            print(f"    [-] Error parsing PID from command: {cmd_string}")
                        except Exception as e:
                            print(f"    [-] Unexpected error during kill execution: {e}")
            else:
                print("[*] No pending commands.")

        except Exception as e:
            # Catch-all to ensure the loop never dies
            print(f"[!] CRITICAL LOOP ERROR: {e}")

        # Sleep before the next cycle
        print("[*] Cycle complete. Sleeping for 5 seconds...\n")
        time.sleep(5)

if __name__ == "__main__":
    main()