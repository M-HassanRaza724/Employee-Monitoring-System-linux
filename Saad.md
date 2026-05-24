# Saad

```
Don't touch this file, i will be writing the stuff that i used in the project here, You can make one of your own if you want to.
This will help you guys as well, and laso will help in documentation later.
```

# ctype

```
Python is written in C, and Windows is written in C/C++. Normally, Python has a safe little "sandbox" it plays in. ctypes is a built-in Python library that lets you punch a hole in that sandbox and talk directly to the core files of the Windows Operating System, just like a native C program would.


Reason for ctype is also this it is lowlevel and will be harder for antivirus to detect.
```

## Dll (Dynamic Link Libraries)

```
user32.dll: Controls the user interface. Used to read the clipboard, track keyboard events, and see what window is currently active.

kernel32.dll: Controls the heavy machinery. Used to manage memory, list running processes (for kill switch), interaction with hardware.
Controls the heavy machinery. You will use this to manage memory, list running processes (for your kill switch), and interact with hardware.

advapi32.dll: Controls security and the registry. You will use this later if you need to check admin privileges.

gdi3.dll:

```

## service_watchdog.py

```
This will be the engine block. uses pywin32 library to wrap python code into a legitimate Windows Service.
Main advantages:
1. Will start automatically the second the PC boots up, before anyoone even logs in.
2. operates with Nt AUTHORITY\SYSTEM preivileges. A stanadard user wont be able to simple open task manager and click "End Task" on it. Will act as the master loop, waking up every few seconds, calling sensors to get data, handling the datae to the network client, and then going back to sleep.
```

## monitoring_core.py

```
System-level extraction.
no network logic.
will use ctypes library to interact with native windows APU (user32.dll, kernel32.dll etc).
Acts as a toolbox of functions that the watchdog can call whenever it needs to check the system state.
```

## network_client.py

```
will take the raw, low-level data gathered by monitoring_core.py and will package in JSON format.
will use requests library to securely POST that data over the Wi-Fi to FastAPI server.
At the same time, can fire a GET request to see if Admin clicked any "kill process" buttons on react dashboard, adn will pass those commands back to Watchdog.
```

## network_client.py (Stateful Courier)

The client is now "Stateful," meaning it knows who it is.

- **Registration**: On startup, it calls `/api/agent/register`. The server assigns it a unique `agent_id`. This prevents data from different PCs from getting mixed up in the database.
- **Data Serialization**: We use `json.dumps()` to turn Python dictionaries into strings. This allows us to send complex process lists through a generic `event_data` field in the Backend's `LogCreate` schema.
- **Beaconing**: It doesn't just send data; it "Polls" (asks) the server for commands using a Beacon route. This is how the "Kill" command travels from the Admin's mouse click to the Endpoint's Win32 hook.

## notifier_ui.py

```
we will use tkinter library for this.
as we have decided we will show the app along with servcie to the employee too, when he will open this app he will just see a pop up made from this. or we can shift to react here as well ( i think it wont suit though) but we will see after discussion.

```

## requirements.txt

```
just to ensure the endpoints have exact same libraries required to execute pyton files.
```

```
Have to seacrh in detail how we will actually test the scripts.
bcs i think we will need to work on compiling way before we finsish the project, we may need to compile even 2 3 files for testing, gotta see that too.
```

```
Snapshot:
1. Take teh picture: kernel32.dll will be used to take snapshot of entire system's memory at the exact millisecond.

2. The iterator: C-structure (PROCESSSENTRY32)
3. The loop: fun called Process32First to look at first item in snapshot, while loop with Process32Next to walk through every single running .exe one by one, extracting name and PID
```

### The Kill Switch (Terminating Processes)

To stop a process, we move beyond just "looking" at memory and start "interacting" with it.

1. **Access Rights**: We use `kernel32.OpenProcess` with `PROCESS_TERMINATE (0x0001)` rights. This is a targeted request—we only ask for the power to stop the process, which is stealthier than asking for full control.
2. **Execution**: Once we have a "Handle" (a temporary key to that process), we call `kernel32.TerminateProcess`.
3. **Memory Safety**: We wrap everything in a `finally` block to call `kernel32.CloseHandle`. If we don't close the handle, the OS leaks memory, which could eventually crash the employee's PC.

## Testing Strategy: Console vs. Service

Testing a Windows Service is difficult because it runs in "Session 0" (the invisible background).

- **The Console Runner**: We built `console_runner.py` to pull the logic out of the service wrapper. This allows us to see `print()` statements and real-time network errors in a standard terminal.
- **Verification**: We successfully performed a "Notepad Snipe" where a command issued on the FastAPI Swagger UI was pulled by the Endpoint and executed via Win32 API to terminate a local Notepad instance.

## System Configuration & The "Session 0" Problem

As we moved towards compiling the Endpoint into a standalone `.exe` and running it as a background Windows Service, we hit two major architectural roadblocks. Here is how we solved them:

### 1. The Hardcoding Problem (`config.ini`)

- **The Issue:** Our server URL (`http://127.0.0.1:8000`) was hardcoded directly inside `network_client.py`. If we moved our Backend to a different laptop or Wi-Fi network, the Endpoint would fail to connect, and we would have to rewrite the Python code and recompile the `.exe` from scratch.
- **The Solution:** We implemented a `config.ini` file using Python's built-in `configparser`.
- **The Result:** The codebase is now completely decoupled from its environment. To change where the Endpoint beacons, an administrator simply opens the `.ini` text file, updates the IP, and restarts the service. No recompilation required.

### 2. The "Session 0" Blindspot (`logging` vs `print`)

- **The Issue:** Windows Services run in a hidden, background environment known as "Session 0." Because there is no visible terminal or GUI, standard `print()` statements vanish. If the Endpoint encountered a network error or a failed Win32 API call, it would fail silently, making debugging impossible.
- **The Solution:** We stripped out all `print()` statements and replaced them with Python's built-in `logging` module.
- **The Result:** The system now generates a persistent `endpoint.log` file on the local machine. It captures a timestamped, forensic trail of every registration attempt, telemetry upload, and command execution (e.g., `2026-05-13 10:45:00 - WARNING - Registration failed`).

```
Purpose of log file is:
1. first of no differenec between .txt file and .log, we can say both are similar under the hood.
2. for example in industry . txt file means it may be documentation etc, but .log means it is automated, chronological machine record, so basically telling not to eidt manually.
3. Yeah if we open in VS code or anyother IDE warning and such keywords are highlighted.
4. If we are storing .log files lest assume every 5 secodns for 1 year, the file will become massive, but python logging module has built in features like log rotation. so we can say for example when a .log file hits 5gb we can rename it to .log.old and start a new .log file. much harder to manage if we are just writing in a .txt file
```

### 3. Win32 Error Handling (Resilience Upgrade)

- **The Issue:** When interacting directly with the Windows API via `ctypes`, failures (like `kernel32.OpenProcess` returning an "Access Denied" error on system processes) do not trigger standard Python exceptions. They simply return `0` or `NULL`. This resulted in "silent failures" where the Admin Dashboard would issue a Kill command, but we had had no idea why it failed to execute.
- **The Solution:** We upgraded the core Win32 hooks to utilize `ctypes.GetLastError()`.
- **The Result:** If a process termination fails, the Endpoint now intercepts the exact OS-level error code (e.g., Error Code 5 for Access Denied). This exact failure reason is packaged into a tuple and sent to our new `logging` system. This gives our C2 architecture full operational visibility.

## Active Window Tracking (Productivity Sensor)

As an Employee Monitoring System, knowing what processes are running in the background is not enough; we need to know what the user is actively looking at. To maintain our "No Bloatware" rule, we built this using pure Win32 C-level calls.

1. **`GetForegroundWindow()`**: We call this from `user32.dll` to grab the Handle (HWND) of the window the user is currently focused on.
2. **`GetWindowTextLengthW()`**: We ask Windows how long the title string of that window is, so we can allocate the exact right amount of memory in Python using a Unicode buffer.
3. **`GetWindowTextW()`**: We extract the actual text from the title bar (e.g., "Google Chrome - YouTube" or "VS Code - main.py") into our buffer and return it as a clean Python string.

### 4. Screenshot Capture (Visual Proof) & Stealth Storage Workflow

As a monitoring agent, visual proof is critical, but it presents a massive operational security (OpSec) risk. Storing raw image files on the endpoint's hard drive is noisy and easily flagged by forensic analysts or basic antivirus tools.
To solve this, we implemented a highly stealthy, temporary file lifecycle.

#### The "No Bloatware" Exception (`mss`)

Writing a screenshot tool purely in native C-level Windows GDI requires manually calculating bitmap byte arrays, which is highly unstable and prone to crashing the host machine. For this specific sensor, we made our only architectural exception and authorized the `mss` micro-library. It is hyper-fast, requires zero UI dependencies, and executes in milliseconds.

#### The Stealth File Lifecycle

Instead of saving a `.png` to the local execution directory, the Endpoint acts as a "ghost" by burying the evidence in the chaos of the Windows Operating System.

1. **The Hiding Spot (`tempfile`):** The core sensor uses Python's built-in `tempfile.gettempdir()` to dynamically locate the current user's `AppData\Local\Temp` directory. This folder is constantly filled with thousands of random system caches, making it the perfect place to hide data.
2. **The Camouflage (`.tmp`):** The Endpoint generates a highly boring, system-looking filename with a `.tmp` extension (e.g., `sys_disp_cache_20260513_134500.tmp`). Windows OS ignores `.tmp` files, but underneath the label, the binary data is still a perfect, high-resolution PNG image.
3. **The JSON Hand-off:** `monitoring_core.py` executes the capture and hands a structured dictionary back to the Watchdog containing the exact hidden file path (e.g., `{"status": "success", "file_path": "C:\\...\\Temp\\sys_disp_cache.tmp"}`).
4. **The Network Courier:** Python's `requests` library does not care about file extensions. The network client opens the `.tmp` file in binary mode (`'rb'`), reads the raw image bytes, and POSTs them securely to the FastAPI backend.
5. **The Purge (Zero Footprint):** As soon as the backend confirms receipt with a `200 OK` status, the Endpoint immediately calls `os.remove()` to permanently delete the hidden `.tmp` file. The local evidence vanishes entirely.

### 5. Screenshot Capture (Visual Proof) & Stealth Storage

- **The Issue:** Writing a screenshot tool purely in native C-level Windows GDI requires manually calculating bitmap byte arrays, which is highly unstable and prone to crashing the host machine. Furthermore, saving the resulting `.png` file in the local execution directory violates the "Ghost Principle" of C2 architecture—it creates a massive, visible footprint that forensic analysts or antivirus software can easily flag.
- **The Solution:** We made our one and only architectural exception to the "No Bloatware" rule by authorizing the `mss` micro-library for rapid screen capture. To solve the stealth problem, the system uses Python's built-in `tempfile` and `os` modules to save the image deep in the Windows `%TEMP%` directory under an innocuous, system-like name (e.g., `sys_disp_cache.tmp`).
- **The Result:** The sensor captures the primary monitor in milliseconds, hides the physical evidence in a noisy system folder, and returns a structured, JSON-ready dictionary to the Watchdog. The workflow is designed so that once the Network Courier successfully uploads this file to the FastAPI backend, the local `.tmp` file is permanently purged, leaving zero trace on the employee's hard drive.

### 5. User Activity Logs (Browser History) & Shadow Copying

To implement advanced User Activity Monitoring (UAM), we needed to extract the employee's browser history. However, this presented two massive architectural hurdles: File Locking and Data Scaling.

#### The Problem: File Locks & Network Spikes

1. **The File Lock:** Modern browsers (like Google Chrome) store their history in a local SQLite database. While the browser is open, the OS places a strict lock on this file. Any attempt to read it directly results in a Permission Error.
2. **The Bandwidth Spike:** A user's history database can easily grow to 50MB+. Uploading a 50MB file every few minutes would instantly spike the network, alerting firewalls and destroying the agent's Operational Security (OpSec).

#### The Solution: The Shadow Copy Stealer & Delta-Syncing

We solved this using only Python's built-in `sqlite3` and `shutil` libraries, requiring zero external bloatware.

1. **The Shadow Copy:** Instead of reading the locked file, the endpoint silently copies the database to the Windows `%TEMP%` directory under a camouflaged name (e.g., `sys_net_cache.tmp`). This bypasses the OS lock completely.
2. **Delta-Syncing (Micro-Payloads):** The endpoint connects to the copied database and executes a highly targeted SQL query. Instead of extracting the whole file, it only asks for the URLs visited _since the last check_ (e.g., the last 1 hour).
3. **The Purge:** The endpoint packages these few URLs into a microscopic JSON payload and immediately deletes the `.tmp` database from the Temp folder.

**The Result:** The system bypasses browser security, leaves zero footprint, and extracts high-value forensic logs using an ultra-lightweight payload that is invisible to network monitors.

### 6. Watchdog Refactoring: The Decoupled Architecture

As the core sensors and network pipelines matured, we encountered a critical integration clash. The Master Conductor (`service_watchdog.py`) was executing synchronous network I/O on the main monitoring thread.

#### The Issue (The CPU/Network Trap)

Originally, the Watchdog was calling `upload_telemetry` and `poll_beacon` directly. This bypassed the background courier thread entirely, ignoring the Gaussian jitter logic and the telemetry queue. If the backend server experienced latency, the main Watchdog thread would hang, potentially causing the Windows Service Control Manager (SCM) to assume the agent had crashed.

#### The Solution (Producer-Consumer Model)

We completely refactored `service_watchdog.py` to enforce strict Separation of Concerns, converting the system into a native Producer-Consumer architecture:

1. **The Producer (Watchdog):** The main thread now acts purely as an ultra-fast data gatherer. It fires the full sensor array (Processes, USBs, Active Window, Screenshots, and Browser History), wraps the payloads into `TelemetryLog` dataclasses, and immediately pushes them into the `telemetry_queue`.
2. **The Consumer (Courier Thread):** The Watchdog now properly calls `self.courier.start()`, spinning up the background beacon loop. This daemon thread quietly drains the queue, batches the data, and POSTs it to the FastAPI server using safe, jittered sleep intervals.

#### The Result

The Watchdog never touches the network, and the Network Courier never touches the Windows OS. The endpoint is now highly resilient, asynchronous, and capable of gathering massive amounts of forensic data without blocking the service or spiking the employee's CPU.

# OmniGuard Endpoint Architecture: The Zero-Trust Pivot

## 1. The "What": System Overview

OmniGuard has transitioned from a monolithic script into a decoupled, commercial-grade **Zero-Trust Endpoint Detection and Response (EDR)** agent. The endpoint enforces the Single Responsibility Principle, separating OS-level sensor logic, hardware-bound cryptography, network transmission, and service orchestration into distinct, isolated modules.

**Core Modules:**

- `crypto_vault.py`: The Secure Enclave (Hardware Hash & TPM).
- `monitoring_core.py`: The "Dumb" OS Sensor Array.
- `service_watchdog.py`: The Session 0 Orchestrator.
- `network_client.py`: The JWT-authenticated Network Courier.
- `remote_shell.py`: The Client-Side Evaluated Admin Shell.

---

## 2. The "Why": Security & Design Philosophy

During development, we identified critical flaws in standard academic tracking software (e.g., relying on MAC addresses or easily spoofed UUIDs). We pivoted to a commercial EDR model to solve these enterprise challenges:

- **Why the 3/2 Hardware Hash?** If a system relies on a single massive hardware hash, an IT department replacing a broken SSD would trigger a "New Unrecognized Device" alert. By generating three separate SHA-256 hashes (`Motherboard+CPU`, `Motherboard+SSD`, `CPU+SSD`), we enforce a "2-out-of-3 Winning Rule." If an SSD is swapped, the Motherboard+CPU hash still matches our backend database, ensuring seamless identity continuity.
- **Why the TPM (Trusted Platform Module)?** To prevent malicious actors from stealing a session token and uploading fake telemetry from a home computer, we implemented a hardware-bound root of trust. The Private Key is generated inside the physical silicon of the motherboard and cannot be extracted. The backend verifies that every payload was physically signed by the authorized laptop.
- **Why "Lobotomize" the Sensors?**
  Previously, our OS sensors (`monitoring_core.py`) were pushing data directly to network queues. This caused double-submit bugs and violated the Single Responsibility Principle. By stripping network logic from the sensors, they now execute lightning-fast native Win32 API calls and return pure data, making them entirely stateless and crash-resistant.

---

## 3. The "How": Technical Implementation

### A. The Secure Enclave (`crypto_vault.py`)

- **Hardware Fingerprinting:** Uses Python's native `subprocess` to execute silent WMI (Windows Management Instrumentation) queries, bypassing the need for complex, memory-leaky C-types to gather static serial numbers.
- **TPM Signing Engine:** Simulates the Windows CNG (`ncrypt.dll`) API to generate RSA key pairs. The endpoint exposes its Public Key to the server upon registration and uses HMAC-SHA256 to cryptographically sign every outbound JSON telemetry payload.

### B. The Sensor Array (`monitoring_core.py`)

- Strictly utilizes `ctypes` to hook directly into Win32 APIs (`kernel32.dll`, `user32.dll`).
- Implements memory-safe kernel handle management (e.g., `CloseHandle`, `CloseClipboard`) inside rigorous `finally` blocks to guarantee zero memory leaks during indefinite Session 0 uptimes.

### C. The Orchestrator (`service_watchdog.py`)

- Built using `pywin32` to run as a persistent SYSTEM-level service.
- Acts as the brain of the operation: It asks the Vault for identity, asks the Core for system data, wraps the data into a JSON payload, asks the Vault to sign it, and passes it to the network layer.

### D. The Remote Shell (`remote_shell.py`)

- **Client-Side Allowlist:** The endpoint maintains its own zero-trust allowlist. Even if the admin backend is fully compromised, the endpoint will natively reject destructive commands.
- **Stateful Execution:** intercepts `cd` commands and uses `os.chdir()` to change the actual working directory of the Python process, allowing for natural, stateful directory traversal that standard Python subprocess shells fail to achieve.

what do you think is the reason that the history is not being displayed?
moreover the ysb notification keeps on coming even when i remove teh USB,
and i also wanted this that when the admin click take screenshot
he should see the screenshot in the pop up naa
or we can do this

## is there any dependcy that is of issue here that i havent installed any library etc?

###

#

#

#

#

#

ah ok
look i made the chrome.exe as flagged process and also Notepad.exe
ok it makes sense that only 2 are shown but cnat we increase this to the exact number of the processes?
the system alerts? but idk why it is showing 18 flags
17 are for chrome must
and 1 is for notepad
maybe it is ok thatsame aplication is listed once only in the system alerts

i tried kill button didnt work neith in the
process
neither in the system alerts

moreover see htis global flagge dprocesses window fix this please aas well
i think it is just continuosuly poulating the smae lists again and again the logic should be this that
it should just show the flagged process at the instant like if number of flagged process the total flagged process is 18
the this thng should be a18 rows too

also confitrm one thing that the number of flag process in the dashboard is the sum of all teh falgged processes but in the single employee catalogue it should eb single
moreover the serach button of employee should only be in the dashboard not in the employee catalogue
it should not be dispayed there
moreover in teh side bar the Employees button should show all the employees not link to teh catalogue page of the employee opened
and the search bar shoul work there too
so serach bar of the employees should be present only in the dashboard page header and the Employees page header only

moreobver teh sidde bar has the button of generate report

this button will generrte the report of the like whole company na in summarized for remove this button from there and move it
where the label of Monitored systens is presnet exactly towards its right so just above teh employees
