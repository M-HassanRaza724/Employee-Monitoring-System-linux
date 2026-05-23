# Employee Endpoint to Server Communication Schema

This document details every JSON payload that the Employee Endpoint sends to the Admin Backend. You can share this with your Backend teammates so they can build the FastAPI Pydantic models correctly.

---

## 1. Zero-Trust Agent Registration

**Endpoint:** `POST /api/agent/register`
**Authentication:** None (This creates the agent)

When the endpoint first boots up (or the `config.ini` is wiped), it gathers hardware fingerprints and a simulated TPM key, then signs the payload.

```json
{
  "hostname": "DESKTOP-ABC123",
  "ip_address": "192.168.1.5",
  "os_version": "Windows-10-10.0.19045-SP0",
  "timestamp": 1718293921.45,
  "hardware_hashes": {
    "hash_mb": "e3b0c44298fc1c149afbf4c8996fb924...",
    "hash_cpu": "8d969eef6ecad3c29a3a629280e686cf...",
    "hash_ssd": "9f86d081884c7d659a2feaa0c55ad015..."
  },
  "tpm_public_key": "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A...",
  "signature": "a7b8c9d0e1f2..."
}
```

---

## 2. Telemetry Log Uploads

**Endpoint:** `POST /api/agent/upload/logs/{agent_id}`
**Authentication:** `Header -> Authorization: Bearer <jwt_token>`

The orchestrator sends telemetry logs sequentially. **IMPORTANT:** The `event_data` field is sent as a _stringified JSON object_. The backend must parse this string back into a dictionary.

### The Base Envelope

```json
{
  "event_type": "Active_Window",
  "event_data": "{\"active_window\": \"Google Chrome\"}"
}
```

### The 6 Types of `event_data` (Un-stringified for readability)

**A. Process_Snapshot**
Sent constantly to update the list of running applications.

```json
{
  "processes": [
    { "name": "chrome.exe", "pid": 1234 },
    { "name": "explorer.exe", "pid": 456 },
    { "name": "notifierUI.exe", "pid": 789 }
  ]
}
```

**B. Flagged_Process (UI Tampering)**
Sent when the employee forcefully closes `notifierUI.exe`.

```json
{
  "message": "notifierUI.exe is missing from the process list (UI Tampering)"
}
```

**C. USB_Event**
Sent to list attached peripheral drives (USBs, CD-ROMs, RAM Disks).

```json
{
  "drives": [
    { "drive_letter": "E", "type": "removable_usb" },
    { "drive_letter": "D", "type": "cdrom" }
  ]
}
```

**D. Active_Window**
Sent to report what application the user is actively focused on. Can be just the window title, OR it can contain an array of Chrome browser history.
_Variant 1 (Window Focus):_

```json
{
  "active_window": "WhatsApp - Google Chrome"
}
```

_Variant 2 (Chrome History Dump):_

```json
{
  "browser_history": {
    "status": "success",
    "browser": "chrome",
    "history": [
      {
        "url": "https://www.youtube.com",
        "title": "YouTube",
        "last_visit_time": 13350123456789000
      }
    ]
  }
}
```

**E. Clipboard**
Sent immediately when the employee copies text using Ctrl+C.

```json
{
  "clipboard_text": "secret_password_123"
}
```

**F. System_Error (Host Drift Alert)**
Sent if the endpoint detects the computer's Hostname has changed unexpectedly.

```json
{
  "message": "Hostname changed from DESKTOP-OLD to DESKTOP-NEW"
}
```

---

## 3. Remote Command Results

**Endpoint:** `PATCH /api/remote-commands/{command_id}/result`
**Authentication:** `Header -> Authorization: Bearer <jwt_token>`

When the admin backend tells the endpoint to "Kill Process 1234", the endpoint attempts it and reports the result back.

**Success Payload:**

```json
{
  "status": "success",
  "message": "Success",
  "output": "Process 1234 terminated successfully."
}
```

**Failure Payload:**

```json
{
  "status": "error",
  "message": "Win32 Error Code: 5",
  "output": "Access Denied"
}
```

---

## 4. Heartbeat Beacon

**Endpoint:** `POST /api/agent/beacon/{agent_id}`
**Authentication:** `Header -> Authorization: Bearer <jwt_token>`

This is a totally empty POST request. It contains **no JSON body whatsoever**. The backend simply uses the arrival time of this request to update the `last_seen` database field so the admin dashboard knows the laptop is currently online.
