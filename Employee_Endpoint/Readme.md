```text
1_Employee_Endpoint/          # Deployed to Target VM
├── service_watchdog.py       # The core! Registers as a Windows Service running as SYSTEM
├── monitoring_core.py        # The ctypes logic (Clipboard, USB, File Tracking)
├── network_client.py         # Handles communication with the FastAPI backend
├── notifier_ui.py            # The visible "Happy Monitoring!" popup (tkinter or PyQt)
└── requirements.txt          # pywin32, requests/grpc
```

## how to run and build notifier_ui.exe
1. run pip install nuitka

2. Run build_ui.bat and verify the compilation completes without syntax or compiler errors.

3. Before launching the service watchdog/console_runner, verify that the compiled notifier_ui.exe target is sitting in the precise path directory expected by service_watchdog.py (notifier_ui.dist/notifier_ui.exe).

4. Launch service_watchdog.py/console_runner.py and confirm it successfully interfaces with the running process table, reads notifier_ui.exe case-insensitively, and doesn't trigger a false positive payload alert loop.