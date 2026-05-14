from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import models
from database import engine, Base
from routers import agent, dashboard, notifications
from fastapi.staticfiles import StaticFiles
import socket
import threading
import time


BROADCAST_PORT = 9999
MAGIC_WORD = "C2_SERVER_IP:"

def get_local_ip():
    """Hacky but reliable way to get the machine's actual LAN IP"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        IP = s.getsockname()[0]
    except Exception:
        IP = '127.0.0.1'
    finally:
        s.close()
    return IP

def start_udp_broadcast():
    """Runs forever in the background, shouting the IP to the LAN"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    
    while True:
        current_ip = get_local_ip()
        message = f"{MAGIC_WORD}{current_ip}".encode('utf-8')
        try:
            # Send message to the broadcast IP (255.255.255.255)
            s.sendto(message, ('<broadcast>', BROADCAST_PORT))
        except Exception:
            pass
        time.sleep(10) # Shout every 10 seconds

# Launch the background thread before FastAPI fully starts
threading.Thread(target=start_udp_broadcast, daemon=True).start()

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