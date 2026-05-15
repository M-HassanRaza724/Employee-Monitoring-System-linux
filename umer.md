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