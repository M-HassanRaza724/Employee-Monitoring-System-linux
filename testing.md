# Integration Testing Protocol

This document outlines the steps required to verify the end-to-end communication between the Windows Endpoint and the Admin Backend.

---

## 1. Prerequisites

- **Administrator Privileges**: Terminal/IDE must be run as Admin to allow Win32 API calls (OpenProcess/TerminateProcess).
- **Active Backend**: The FastAPI server must be running on `http://127.0.0.1:8000`.
- **Environment**: The Endpoint `venv` must be active with `pywin32` and `requests` installed.

---

## 2. Test Case: The "Notepad Snipe" (Process Termination)

**Objective**: Verify that a command issued from the Admin Dashboard successfully reaches the Endpoint and terminates a local process.

### Execution Steps:

1.  **Prepare Target**: Open a blank Notepad window.
2.  **Identify PID**: Find the Notepad Process ID (PID) via Task Manager (Details tab).
3.  **Queue Command**:
    - Open Swagger UI (`/docs`).
    - Use `POST /api/admin/command` with the following body:
      ```json
      {
        "agent_id": <YOUR_CURRENT_ID>,
        "command_string": "kill <NOTEPAD_PID>"
      }
      ```
4.  **Run Endpoint**: Execute `python console_runner.py`.
5.  **Observe**:
    - Terminal should log `SUCCESS! Registered with Agent ID: X`.
    - Terminal should log `Engaging Win32 TerminateProcess on PID XXXX`.
    - The Notepad window should instantly close.

---

## 3. Test Case: Telemetry Integrity

**Objective**: Ensure system data is correctly serialized and stored in the database.

### Execution Steps:

1.  Run `console_runner.py`.
2.  Verify `Process upload success: True` appears in the terminal.
3.  Refresh the Admin Dashboard (or check the SQLite database) to confirm the `agent_logs` table contains the stringified JSON list of 300+ processes.

---

## 4. Resilience Testing (Network Outage)

**Objective**: Confirm the Windows Service does not crash if the server is unreachable.

### Execution Steps:

1.  Shut down the FastAPI server (`Ctrl+C` in backend terminal).
2.  Run `console_runner.py`.
3.  **Expected Result**: The terminal should log `Registration failed (Server offline?). Retrying in 5s...` and continue looping without crashing.
