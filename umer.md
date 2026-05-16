# Backend & C2 Server Dev Log

FastAPI: The Python framework used to build our server. Chosen because it handles asynchronous requests (async/await) perfectly, which is crucial when multiple agents are pinging the server at the same time.

Uvicorn: The ASGI web server that actually runs the FastAPI code.


## 📂 Directory Structure
```text
Admin_Backend/
├── uploads/
│   └── screenshots/     # Stores compressed JPEGs from agents
├── routers/
│   ├── __init__.py
│   ├── agent.py         # Endpoints for the stealth agent (registration, beacons)
│   ├── notifications.py # Endpoints for the notifications on dashboard
│   ├── remote_control.py# Endpoints for remote shells,etc
│   └── dashboard.py     # Endpoints for the React frontend (data retrieval, commands)
├── .env                 # Secret environment variables (DATABASE_URL)
├── .gitignore           # Prevents secrets and __pycache__ from pushing to Git
├── database.py          # SQLAlchemy engine and WAL mode configuration
├── main.py              # FastAPI application entry point and CORS setup
├── models.py            # SQLite database tables (Agent, Log, Command)
├── schemas.py           # Pydantic models for strict API request/response validation
└── requirements.txt     # Python dependencies

### Note:

I made a new branch (umer_employee_endpoint), for now on i will be working entirely in this branch for employee enpoint process. Will not create a new one.


## 💻 Remote Execution Engine (`remote_shell.py`)
This module executes read-only admin commands on the target machine securely, stealthily, and statefully.

**1. Client-Side Security (Zero Trust)**
* **Strict Allowlist:** Only permits harmless reconnaissance commands (e.g., `dir`, `cd`, `ipconfig`, `ping`, `systeminfo`).
* **Hard Blocklist:** Instantly rejects commands containing execution chainers or file modifiers (`>`, `|`, `&`, `..\`), even if the server is compromised.

**2. Absolute Stealth**
* **Window Suppression:** Injects the `0x08000000` (`CREATE_NO_WINDOW`) Win32 flag. 
* **Result:** `cmd.exe` executes silently in the background without flashing on the target's screen.

**3. Persistent State Tracking**
* **The `cd` Problem:** Python `subprocess` loses directory state between commands. 
* **The Solution:** Intercepts `cd` commands and natively changes the Python process directory via `os.chdir()`. Ensures seamless drive hopping (e.g., `C:\` -> `D:\`).

**4. Resource Safeguards (DOS Protection)**
* **Timeouts:** Kills hanging commands after **30 seconds**.
* **Memory Caps:** Truncates excessive output logs at **10KB** to prevent payload bloat.

**Data Return Payload:**
```json
{
    "output": "Directory of C:\\...",
    "error": "", 
    "exit_code": 0,                     
    "execution_time_ms": 150,           
    "cwd": "C:\\Users\\Target",       
    "blocked": false,                   
    "blocked_reason": null
}