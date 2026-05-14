```text
2_Admin_Backend/              # The FastAPI Server (Admin VM)
├── main.py                   # Core API endpoints and command queue
├── database.py               # SQLite connection setup
├── models.py                 # SQLAlchemy schemas
├── report_gen.py             # ReportLab PDF generation
└── requirements.txt          # fastapi, uvicorn, sqlalchemy


to run
1) move to Admin_Backend directory in cmd 
2) type in cmd:uvicorn main:app --host 0.0.0.0 --port 8000
```