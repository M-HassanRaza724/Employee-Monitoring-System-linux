# Employee-Monitoring-System

```text
Following this structure for now

Enterprise_Monitor_Project/
│
├── 1_Employee_Endpoint/          # Deployed to Target VM
│   ├── service_watchdog.py       # The core! Registers as a Windows Service running as SYSTEM
│   ├── monitoring_core.py        # The ctypes logic (Clipboard, USB, File Tracking)
│   ├── network_client.py         # Handles communication with the FastAPI backend
│   ├── models.py                 # strict log structure
│   ├── notifier_ui.py            # The visible "Happy Monitoring!" popup (tkinter or PyQt)
│   ├── console_runner.py         # test the C2 logic pipeline
│   ├── crypto_vault.py           # for safeguarding registration signature
│   ├── remote_shell.py           # for testing remote shell execution
│   └── requirements.txt          # pywin32, requests/grpc
│
├── 2_Admin_Backend/              # The FastAPI Server (Admin VM)
│   ├── main.py                   # Core API endpoints and command queue
│   ├── database.py               # SQLite connection setup
│   ├── models.py                 # SQLAlchemy schemas
│   ├── report_gen.py             # ReportLab PDF generation
│   └── requirements.txt          # fastapi, uvicorn, sqlalchemy
│
├── 3_Admin_Frontend/             # The React Dashboard (Admin VM)
│   ├── package.json              # Node dependencies
│   ├── tailwind.config.js        # Styling rules
│   └── src/
│       ├── App.jsx               # Main React routing
│       └── components/           # UI components (Sidebar, Tables, Admin Controls)
│
└── Deployment/                   # The Lockdown Phase
    ├── setup.iss                 # Inno Setup to install the Service and UI
    └── secure_uninstall.bat      # Script requiring an Admin password to stop the service

```