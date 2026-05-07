```text
1_Employee_Endpoint/          # Deployed to Target VM
├── service_watchdog.py       # The core! Registers as a Windows Service running as SYSTEM
├── monitoring_core.py        # The ctypes logic (Clipboard, USB, File Tracking)
├── network_client.py         # Handles communication with the FastAPI backend
├── notifier_ui.py            # The visible "Happy Monitoring!" popup (tkinter or PyQt)
└── requirements.txt          # pywin32, requests/grpc
```