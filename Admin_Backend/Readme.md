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
├── enums.py             # help structuring code with enums
├── schemas.py           # Pydantic models for strict API request/response validation
└── requirements.txt     # Python dependencies



to run
1) move to Admin_Backend directory in cmd
2) type in cmd:
uvicorn main:app --host 0.0.0.0 --port 8000
```
