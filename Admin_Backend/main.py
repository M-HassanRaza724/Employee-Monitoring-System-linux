import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import models
from database import engine, Base
from routers import agent, dashboard, notifications
from fastapi.staticfiles import StaticFiles
import socket
import threading
import time
import ipaddress
import subprocess
import platform

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')


BROADCAST_PORT = 9999
MAGIC_WORD = "C2_SERVER_IP:"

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
    """Runs forever in the background, broadcasting the server IP and calculating broadcast address dynamically"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    
    while True:
        current_ip, broadcast_address = get_local_ip_and_broadcast()
        message = f"{MAGIC_WORD}{current_ip}".encode('utf-8')
        try:
            # Send message to the dynamically calculated broadcast address
            logger.info(f"Broadcasting C2 server IP: {current_ip} to {broadcast_address}")
            s.sendto(message, (broadcast_address, BROADCAST_PORT))
        except Exception:
            logger.error("Failed to broadcast C2 server IP.", exc_info=True)
            pass
        time.sleep(10) # Shout every 10 seconds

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

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Connect the agent router we just built
app.include_router(agent.router)
app.include_router(dashboard.router)
app.include_router(notifications.router)

@app.get("/")
def root():
    return {"status": "Active", "message": "C2 Server is listening."}

@app.get("/health")
def health():
    return {"status": "ok"}