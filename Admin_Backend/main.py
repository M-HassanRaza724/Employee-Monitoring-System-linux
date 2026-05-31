import logging
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
import models
from database import engine, Base
from routers import agent, dashboard, notifications, remote_control
from fastapi.staticfiles import StaticFiles
import socket
import threading
import time
import ipaddress
import subprocess
import platform
import hmac
import hashlib
import configparser
import os

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')

# ── Load HMAC secret from config.ini ──────────────────────────────────────────
# The same SECRET_KEY must be shared with the Employee Endpoint so it can
# verify that a discovery broadcast genuinely came from this server.
_config = configparser.ConfigParser()
_config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.ini')
if not _config.read(_config_path):
    logger.critical(f"config.ini not found at {_config_path}! Signed broadcasts will fail.")
    SECRET_KEY = ''
else:
    SECRET_KEY = _config.get('Security', 'SECRET_KEY', fallback='')
    if not SECRET_KEY:
        logger.critical("SECRET_KEY is empty in config.ini [Security]. Signed broadcasts will fail.")
    else:
        logger.info("Loaded HMAC SECRET_KEY from config.ini successfully.")

BROADCAST_PORT = 9999

def get_local_ip_and_broadcast():
    """Get the machine's actual LAN IP and corresponding broadcast address based on netmask (Windows/Linux compatible)"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        local_ip = s.getsockname()[0]
    except Exception:
        local_ip = '127.0.0.1'
    finally:
        s.close()
    
    broadcast_address = '255.255.255.255'  # fallback
    
    # Try Windows-specific method using ipconfig
    if platform.system() == 'Windows':
        try:
            output = subprocess.check_output(['ipconfig', '/all'], universal_newlines=True)
            lines = output.split('\n')
            capturing = False
            for line in lines:
                if local_ip in line:
                    # Found the line with our IP, now scan for netmask
                    for i, l in enumerate(lines):
                        if local_ip in l:
                            # Look for Subnet Mask in nearby lines
                            for j in range(max(0, i-5), min(len(lines), i+5)):
                                if 'Subnet Mask' in lines[j]:
                                    netmask = lines[j].split(':')[-1].strip()
                                    try:
                                        network = ipaddress.ip_network(
                                            (local_ip, netmask),
                                            strict=False
                                        )
                                        broadcast_address = str(network.broadcast_address)
                                        logger.info(f"Calculated broadcast address: {broadcast_address} for IP: {local_ip}")
                                        return local_ip, broadcast_address
                                    except Exception:
                                        pass
                            break
        except Exception as e:
            logger.debug(f"Windows ipconfig parsing failed: {e}")
    
    # Try Unix/Linux method using socket.getifaddrs()
    else:
        try:
            for ifaddr in socket.getifaddrs():
                if ifaddr.family == socket.AF_INET and ifaddr.addr == local_ip:
                    network = ipaddress.ip_network(
                        (local_ip, ifaddr.netmask),
                        strict=False
                    )
                    broadcast_address = str(network.broadcast_address)
                    logger.info(f"Calculated broadcast address: {broadcast_address} for IP: {local_ip}")
                    return local_ip, broadcast_address
        except Exception as e:
            logger.debug(f"socket.getifaddrs() failed: {e}")
    
    # Fallback to /24 network (255.255.255.0) - common in home/office networks
    logger.warning(f"Could not detect netmask. Falling back to /24 network assumption.")
    parts = local_ip.split('.')
    broadcast_address = f"{parts[0]}.{parts[1]}.{parts[2]}.255"
    
    return local_ip, broadcast_address

def start_udp_broadcast(): 
    """Runs forever in the background, broadcasting a signed discovery packet to the LAN.
    
    Packet format:  C2_AUTH:<hmac_signature>:<timestamp>|<hostname>|<ip>
    The endpoint verifies the HMAC-SHA256 signature using the shared SECRET_KEY
    before trusting the advertised server IP.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    hostname = socket.gethostname()
    logger.info(f"UDP broadcast thread started. Hostname: {hostname}")
    # print(f"UDP broadcast thread started. Hostname: {hostname}")
    
    while True:
        current_ip, broadcast_address = get_local_ip_and_broadcast()

        # ── Build the signed discovery payload ────────────────────────────
        # payload = "<unix_timestamp>|<hostname>|<ip>"
        timestamp = str(int(time.time()))
        payload = f"{timestamp}|{hostname}|{current_ip}"

        # HMAC-SHA256 signature so the endpoint can verify authenticity
        signature = hmac.new(
            SECRET_KEY.encode('utf-8'),
            payload.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()

        # Final message: "C2_AUTH:<hex_signature>:<payload>"
        message = f"C2_AUTH:{signature}:{payload}".encode('utf-8')

        try:
            s.sendto(message, (broadcast_address, BROADCAST_PORT))
            logger.info(f"Message: {message}")
            logger.info(f"Broadcast signed packet -> {broadcast_address}  (IP={current_ip})")
        except Exception:
            logger.error("Failed to broadcast signed discovery packet.", exc_info=True)

        time.sleep(10)  # Broadcast every 10 seconds

# Launch the background thread before FastAPI fully starts
threading.Thread(target=start_udp_broadcast, daemon=True).start()
logger.info("Started UDP broadcast thread for C2 server discovery.")

# This single line auto-creates your SQLite database file and all the tables!
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Stealth C2 Server", version="1.0")

# Allow the React frontend to communicate with this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In a real production environment, you'd lock this down to specific IPs
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Connect the agent router we just built
app.include_router(agent.router)
app.include_router(dashboard.router)
app.include_router(notifications.router)
app.include_router(remote_control.router)

@app.get("/health")
def health():
    return {"status": "ok"}

# ── Serve React Frontend (SPA) ────────────────────────────────────────────────
# In raw python, it looks in Admin_Frontend/dist. When compiled, it looks in the local 'frontend' folder.
frontend_dist = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend")
if not os.path.exists(frontend_dist):
    frontend_dist = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Admin_Frontend", "dist")

if os.path.exists(os.path.join(frontend_dist, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dist, "assets")), name="assets")

@app.get("/{catchall:path}")
def serve_react_app(catchall: str):
    # Do not intercept API or uploads
    if catchall.startswith("api/") or catchall.startswith("uploads/"):
        return {"error": "Not found"}
        
    file_path = os.path.join(frontend_dist, catchall)
    index_file = os.path.join(frontend_dist, "index.html")
    
    # Serve static files (like favicon.ico, images in public folder)
    if catchall and os.path.isfile(file_path):
        return FileResponse(file_path)
        
    # Serve index.html for all other routes (React Router handles the rest)
    if os.path.exists(index_file):
        return FileResponse(index_file)
        
    return {"status": "Active", "message": "C2 Server is listening (Frontend not built)."}

# ── Entry Point for Nuitka Standalone Executable ──────────────────────────────
if __name__ == "__main__":
    import uvicorn
    import webbrowser
    import threading
    import time
    
    def open_browser():
        time.sleep(2) # Give Uvicorn a 2-second head start to bind to the port
        webbrowser.open("http://localhost:8000")
        
    # Start the browser auto-launch thread
    threading.Thread(target=open_browser, daemon=True).start()

    # When double-clicking the compiled .exe, it will automatically start the server
    logger.info("Starting Uvicorn Server on 0.0.0.0:8000...")
    uvicorn.run(app, host="0.0.0.0", port=8000)