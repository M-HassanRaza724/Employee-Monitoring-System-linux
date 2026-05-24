"""Native Windows sensor helpers for the endpoint engine.

This file intentionally stays close to the Win32 API surface. The first sensor
exposes process enumeration using Toolhelp snapshots so the watchdog can later
layer telemetry, kill-switch logic, and command execution on top.
"""

from __future__ import annotations

import os
import tempfile
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta
import mss
import sqlite3
import shutil
import time
import subprocess
from typing import Callable

DRIVE_UNKNOWN     = 0
DRIVE_NO_ROOT_DIR = 1
DRIVE_REMOVABLE   = 2
DRIVE_FIXED       = 3
DRIVE_REMOTE      = 4
DRIVE_CDROM       = 5
DRIVE_RAMDISK     = 6

# Target types: we care about removable, CDROM, and RAMDISK as "peripherals"
# that could indicate external device activity.
TARGET_DRIVE_TYPES = {DRIVE_REMOVABLE, DRIVE_CDROM, DRIVE_RAMDISK}


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_TERMINATE = 0x0001
MAX_PATH = 260
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


class PROCESSENTRY32W(ctypes.Structure):
	"""C-compatible snapshot record returned by Process32FirstW/Process32NextW."""

	_fields_ = [
		("dwSize", wintypes.DWORD),
		("cntUsage", wintypes.DWORD),
		("th32ProcessID", wintypes.DWORD),
		("th32DefaultHeapID", ctypes.c_size_t),
		("th32ModuleID", wintypes.DWORD),
		("cntThreads", wintypes.DWORD),
		("th32ParentProcessID", wintypes.DWORD),
		("pcPriClassBase", wintypes.LONG),
		("dwFlags", wintypes.DWORD),
		("szExeFile", wintypes.WCHAR * MAX_PATH),
	]


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE

kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL

kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL

kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE

kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.TerminateProcess.restype = wintypes.BOOL

def get_running_processes() -> list[dict[str, int | str]]:
	"""Return the current running processes as name/PID dictionaries.

	The Toolhelp snapshot API is the simplest native path for process
	enumeration. We always close the snapshot handle in a finally block so the
	endpoint does not leak kernel handles during long-running service uptime.
	"""

	if not hasattr(ctypes, "WinDLL"):
		raise OSError("get_running_processes requires Windows")

	snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
	if snapshot == INVALID_HANDLE_VALUE:
		raise ctypes.WinError(ctypes.get_last_error())

	processes: list[dict[str, int | str]] = []
	entry = PROCESSENTRY32W()
	entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)

	try:
		has_entry = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
		if not has_entry:
			raise ctypes.WinError(ctypes.get_last_error())

		while True:
			processes.append(
				{
					"name": entry.szExeFile,
					"pid": int(entry.th32ProcessID),
				}
			)

			has_entry = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
			if not has_entry:
				break

	finally:
		kernel32.CloseHandle(snapshot)

	return processes


# ---------------------------------------------------------------------------
# Clipboard Sensor
# ---------------------------------------------------------------------------
# Win32 APIs used:
#   OpenClipboard(hWndNewOwner)  – Acquires exclusive access to the clipboard.
#                                   We pass NULL (0) because we have no window.
#   GetClipboardSequenceNumber() – A lightweight monotonic counter incremented
#                                   by the OS every time clipboard content
#                                   changes. We poll this rather than installing
#                                   a SetClipboardViewer hook to avoid the hook
#                                   chain complexity.
#   IsClipboardFormatAvailable() – Checks if CF_UNICODETEXT (13) is present
#                                   without opening the clipboard.
#   GetClipboardData(uFormat)    – Returns a HANDLE to a global memory block
#                                   containing the clipboard data.
#   GlobalLock / GlobalUnlock    – Maps/unmaps the memory block so we can read
#                                   it as a pointer.
#   CloseClipboard()             – Releases the exclusive lock. MUST always be
#                                   called after OpenClipboard succeeds.

user32   = ctypes.WinDLL("user32",   use_last_error=True)

# --- Prototype declarations for clipboard APIs ---
# OpenClipboard: BOOL OpenClipboard(HWND hWndNewOwner)
user32.OpenClipboard.argtypes  = [wintypes.HWND]
user32.OpenClipboard.restype   = wintypes.BOOL

# CloseClipboard: BOOL CloseClipboard(void)
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype  = wintypes.BOOL

# GetClipboardSequenceNumber: DWORD GetClipboardSequenceNumber(void)
# Returns a number that increases every time clipboard content changes.
user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype  = wintypes.DWORD

# IsClipboardFormatAvailable: BOOL IsClipboardFormatAvailable(UINT format)
user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
user32.IsClipboardFormatAvailable.restype  = wintypes.BOOL

# GetClipboardData: HANDLE GetClipboardData(UINT uFormat)
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype  = wintypes.HANDLE

# GlobalLock / GlobalUnlock live in kernel32
# GlobalLock: LPVOID GlobalLock(HGLOBAL hMem)  – returns a raw pointer.
kernel32.GlobalLock.argtypes   = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype    = ctypes.c_void_p

# GlobalUnlock: BOOL GlobalUnlock(HGLOBAL hMem)
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype  = wintypes.BOOL

# CF_UNICODETEXT (13): UTF-16LE text format – the standard Windows text format.
CF_UNICODETEXT: int = 13


def monitor_clipboard(callback: Callable[[str], None], poll_interval: float = 1.0, stop_event=None) -> None:
	"""Poll the clipboard for new text content and invoke the callback.

	Design:
		Instead of registering a SetClipboardViewer hook (which requires a
		message loop and window handle), we compare GetClipboardSequenceNumber()
		on each poll cycle. The OS increments this counter atomically whenever
		clipboard content changes — no window required.

	Args:
		callback: A function to invoke with the new clipboard text.
		poll_interval: Seconds to sleep between polls. 1 s is a good default;
			lower values increase CPU usage but reduce detection latency.
		stop_event: An optional threading.Event. When set(), this function exits
			cleanly. Pass None to run until the calling thread is terminated.
	"""
	# Seed the last-seen sequence number so we do not fire on stale content
	# that was already on the clipboard before monitoring started.
	last_seq: int = user32.GetClipboardSequenceNumber()

	while stop_event is None or not stop_event.is_set():
		time.sleep(poll_interval)

		current_seq: int = user32.GetClipboardSequenceNumber()

		# Sequence number unchanged → clipboard content has not changed.
		if current_seq == last_seq:
			continue

		last_seq = current_seq

		# Only proceed if the clipboard holds Unicode text.
		if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
			continue

		# Acquire exclusive clipboard access. NULL owner = no associated window.
		if not user32.OpenClipboard(None):
			# Another process holds the clipboard; skip this cycle.
			continue

		clipboard_text: str | None = None
		try:
			# GetClipboardData returns a HANDLE (HGLOBAL) to a global memory
			# block. We must NOT free this handle — it is owned by the OS.
			h_data: int = user32.GetClipboardData(CF_UNICODETEXT)
			if not h_data:
				continue  # CloseClipboard fires in finally.

			# GlobalLock maps the handle to a raw pointer and increments the
			# internal lock count so the OS does not move the block.
			ptr = kernel32.GlobalLock(h_data)
			if not ptr:
				continue

			try:
				# Cast the raw void* to a wchar_p so Python can decode the
				# UTF-16LE string directly without manual byte-level parsing.
				clipboard_text = ctypes.wstring_at(ptr)
			finally:
				# Always release the lock even if wstring_at raises.
				kernel32.GlobalUnlock(h_data)

		finally:
			# CRITICAL: release clipboard access so other apps are not blocked.
			user32.CloseClipboard()

		if not clipboard_text:
			continue

		# --- Telemetry: invoke the callback with the text ---
		callback(clipboard_text)


def kill_process(pid: int) -> tuple[bool, str]:
	"""Forcefully terminate a specific process using native Win32 APIs.
	
	This function opens a handle to the target process with PROCESS_TERMINATE
	rights, terminates it, and ensures the handle is closed in a finally block
	to prevent kernel memory leaks.
	"""
	if not hasattr(ctypes, "WinDLL"):
		raise OSError("kill_process requires Windows")
		
	# Open a handle to the process with termination rights
	handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
	if not handle:
		# Return False if we cannot open the process (e.g., Access Denied or PID doesn't exist)
		error_code = ctypes.GetLastError()
		return (False, f"Win32 Error Code: {error_code}")
		
	try:
		# 1 is the forced exit code
		result = kernel32.TerminateProcess(handle, 1)
		if not result:
			error_code = ctypes.GetLastError()
			return (False, f"Win32 Error Code: {error_code}")
		return (True, "Success")
	finally:
		# Always close the handle to prevent memory leaks
		kernel32.CloseHandle(handle)


def _get_logical_drives() -> int:
    r"""
    Calls GetLogicalDrives() via kernel32.dll.
    
    Returns a bitmask. Bit 0 = A:\, bit 1 = B:\, ..., bit 25 = Z:\.
    If bit N is set, the corresponding drive letter is available.
    
    Win32 signature:
        DWORD GetLogicalDrives();
    
    No parameters, no cleanup needed. This is a snapshot of the current
    namespace of drive letters.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetLogicalDrives.argtypes = []
    kernel32.GetLogicalDrives.restype = wintypes.DWORD

    
    return kernel32.GetLogicalDrives()


def get_system_hardware_primitives() -> dict[str, str]:
    """Extract raw string identifiers for motherboard, CPU, and primary storage.

    This function extracts CPU ID, Motherboard Serial Number, and Disk Drive
    Serial Number directly from native system binaries (wmic). It uses the
    CREATE_NO_WINDOW creation flag (0x08000000) to ensure that no command
    prompt window flashes on the desktop when executing background queries.

    Returns:
        dict: A flat dictionary containing cpu_id, motherboard_serial, and storage_serial.
    """
    def query_wmic(command: str) -> str:
        try:
            # We use CREATE_NO_WINDOW to ensure no console flashes during execution
            creation_flags = 0
            if hasattr(subprocess, 'CREATE_NO_WINDOW'):
                creation_flags = subprocess.CREATE_NO_WINDOW
            else:
                creation_flags = 0x08000000

            output = subprocess.check_output(
                command, 
                shell=True, 
                text=True, 
                creationflags=creation_flags
            )
            # wmic output typically has: header row, data row, empty lines.
            lines = [line.strip() for line in output.split('\n') if line.strip()]
            if len(lines) > 1:
                return lines[1]
            return "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    cpu_id = query_wmic("wmic cpu get processorid")
    motherboard_serial = query_wmic("wmic baseboard get serialnumber")
    storage_serial = query_wmic("wmic diskdrive get serialnumber")

    return {
        "cpu_id": cpu_id,
        "motherboard_serial": motherboard_serial,
        "storage_serial": storage_serial
    }

def _get_drive_type(root_path: str) -> int:
    """
    Calls GetDriveTypeW(lpRootPathName) via kernel32.dll.
    
    Args:
        root_path: e.g., "D:\\" (must be in the form "X:\\").
    
    Returns:
        UINT drive type constant (DRIVE_REMOVABLE, DRIVE_FIXED, etc.)
    
    Win32 signature:
        UINT GetDriveTypeW(LPCWSTR lpRootPathName);
    
    Note: The 'W' suffix means the wide-character (UTF-16) version.
    ctypes automatically converts Python strings to WCHAR arrays.
    """
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    kernel32.GetDriveTypeW.restype = wintypes.UINT
    
    return kernel32.GetDriveTypeW(root_path)


def detect_current_drives():
    """
    Scans all drive letters A:-Z: and returns a dictionary mapping
    drive letter (e.g., "D") to its type (e.g., DRIVE_REMOVABLE).
    
    Only returns drive letters that are currently present.
    """
    bitmask = _get_logical_drives()
    drives = {}
    
    # Iterate bits 0-25 (A through Z)
    for i in range(26):
        if bitmask & (1 << i):
            letter = chr(ord('A') + i)
            root = f"{letter}:\\"
            dtype = _get_drive_type(root)
            if dtype != DRIVE_NO_ROOT_DIR:
                drives[letter] = dtype
    
    return drives

# def detect_peripheral_drives(drives):
#     """
#     Filters the full drive map to only return peripheral-type drives
#     (removable, CD-ROM, RAM disk).
    
#     Returns structured records ready for JSON serialization to the admin API.
#     """
#     peripherals = []
#     for letter, dtype in drives.items():
#         if dtype in TARGET_DRIVE_TYPES:
#             # Human-readable type name for the dashboard
#             type_names = {
#                 DRIVE_REMOVABLE: "removable_usb",
#                 DRIVE_CDROM: "cdrom",
#                 DRIVE_RAMDISK: "ramdisk",
#             }
#             peripherals.append({
#                 "drive_letter": letter,
#                 "type": type_names.get(dtype, f"unknown_{dtype}"),
#             })
#     return peripherals

# def detect_peripheral_drives(drives):
#     # Only return drives that are Removable AND have an actual name/label (ignores power cables)
#     return [d for d in drives if d['drive_type'] == 'Removable' and d.get('label') and d.get('label').strip() != ""]

def detect_peripheral_drives(drives):
    """
    Filters the full drive map to only return peripheral-type drives
    (removable, CD-ROM, RAM disk).
    
    Returns structured records ready for JSON serialization to the admin API.
    """
    peripherals = []
    for letter, dtype in drives.items():
        if dtype in TARGET_DRIVE_TYPES:
            # Human-readable type name for the dashboard
            type_names = {
                DRIVE_REMOVABLE: "removable_usb",
                DRIVE_CDROM: "cdrom",
                DRIVE_RAMDISK: "ramdisk",
            }
            peripherals.append({
                "drive_letter": f"{letter}:\\",
                "type": type_names.get(dtype, f"unknown_{dtype}"),
            })
    return peripherals

def get_active_window() -> str:
    """
    Returns the title of the currently active (foreground) window using Win32 API.
    Returns "Unknown" if no window is active or an error occurs.
    """
    if not hasattr(ctypes, "windll"):
        return "Unknown"
        
    # Get the handle of the foreground window
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    if not hwnd:
        return "Unknown"
        
    # Find out how long the title string is
    length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return "Unknown"
        
    # Create a unicode buffer (length + 1 for the null terminator)
    buffer = ctypes.create_unicode_buffer(length + 1)
    
    # Extract the title into the buffer
    result = ctypes.windll.user32.GetWindowTextW(hwnd, buffer, length + 1)
    
    if result > 0:
        return buffer.value
    return "Unknown"

def capture_screenshot():
    """
    Captures the primary monitor and saves it to a stealthy temp file.
    Returns a JSON-ready dictionary with status, hidden file path, and ISO 8601 timestamp.
    """
    try:
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        stealth_filename = f"sys_disp_cache_{timestamp_str}.tmp"
        hidden_path = os.path.join(tempfile.gettempdir(), stealth_filename)

        with mss.mss() as sct:
            sct.shot(mon=1, output=hidden_path)
            
        timestamp = datetime.now().isoformat()
        return {
            "status": "success",
            "file_path": hidden_path,
            "timestamp": timestamp
        }
    except Exception as e:
        return {
            "status": "error",
            "error_message": str(e)
        }

def extract_browser_history(hours_back=1):
    """
    Safely extracts recent Google Chrome history by shadow-copying the locked SQLite DB
    to the system Temp directory, querying it, and deleting the trace.
    Returns a JSON-ready dictionary.
    """
    temp_db_path = None
    try:
        import glob
        
        # When running as a SYSTEM service in Session 0, LOCALAPPDATA points to 
        # C:\Windows\System32\config\systemprofile\AppData\Local. We must scan the 
        # actual C:\Users\* directories to find the logged-in user's browser history.
        base_users_path = os.path.join(os.environ.get("SystemDrive", "C:"), "\\Users", "*", "AppData", "Local")
        
        possible_patterns = [
            # Chrome
            os.path.join(base_users_path, "Google", "Chrome", "User Data", "*", "History"),
            # Edge
            os.path.join(base_users_path, "Microsoft", "Edge", "User Data", "*", "History"),
            # Brave
            os.path.join(base_users_path, "BraveSoftware", "Brave-Browser", "User Data", "*", "History")
        ]
        
        all_history_files = []
        for pattern in possible_patterns:
            matches = glob.glob(pattern)
            if matches:
                for match in matches:
                    try:
                        if os.path.getsize(match) > 10000: # Ensure it's a real database
                            all_history_files.append(match)
                    except OSError:
                        pass
                        
        if all_history_files:
            # Sort by last modified time (newest first) to find the active profile (e.g. Profile 17 instead of an old Default)
            all_history_files.sort(key=os.path.getmtime, reverse=True)
            history_path = all_history_files[0]
        else:
            history_path = None
                
        if not history_path:
            raise FileNotFoundError("Chrome/Edge History file not found in any expected locations.")
            
        # Stealth Mechanism: Create a fake temp file
        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_db_path = os.path.join(tempfile.gettempdir(), f"sys_net_cache_{timestamp_str}.tmp")
        
        # Silently copy the locked database (Raw binary read to bypass Chrome file locks)
        with open(history_path, 'rb') as src, open(temp_db_path, 'wb') as dst:
            dst.write(src.read())
        
        # Connect to the temp database
        conn = sqlite3.connect(temp_db_path)
        try:
            cursor = conn.cursor()
            
            # Chrome uses WebKit timestamps (microseconds since Jan 1, 1601 UTC)
            now_utc = datetime.utcnow()
            epoch_start = datetime(1601, 1, 1)
            threshold_utc = now_utc - timedelta(hours=hours_back)
            webkit_threshold = int((threshold_utc - epoch_start).total_seconds() * 1_000_000)
            
            query = """
                SELECT url, title, last_visit_time 
                FROM urls 
                ORDER BY last_visit_time DESC 
                LIMIT 25
            """
            cursor.execute(query)
            rows = cursor.fetchall()
        finally:
            # Must close to release the file lock for os.remove
            conn.close()
            
        # Cleanup: Delete the shadow copy immediately
        os.remove(temp_db_path)
        temp_db_path = None
        
        history_list = []
        for row in rows:
            url, title, last_visit_time = row
            history_list.append({
                "url": url,
                "title": title,
                "last_visit_time": last_visit_time
            })
            
        return {
            "status": "success",
            "browser": "chrome",
            "history": history_list
        }
        
    except Exception as e:
        # Emergency cleanup if something failed
        if temp_db_path and os.path.exists(temp_db_path):
            try:
                os.remove(temp_db_path)
            except Exception:
                pass
        return {
            "status": "error",
            "error_message": str(e)
        }

# ---------------------------------------------------------------------------
# Session 0 Breakout (Service Process Orchestration)
# ---------------------------------------------------------------------------
wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
userenv  = ctypes.WinDLL("userenv", use_last_error=True)

class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]

class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]

# Define argument types to prevent 64-bit pointer truncation crashes
kernel32.WTSGetActiveConsoleSessionId.argtypes = []
kernel32.WTSGetActiveConsoleSessionId.restype = wintypes.DWORD

wtsapi32.WTSQueryUserToken.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
wtsapi32.WTSQueryUserToken.restype = wintypes.BOOL

advapi32.DuplicateTokenEx.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)
]
advapi32.DuplicateTokenEx.restype = wintypes.BOOL

userenv.CreateEnvironmentBlock.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.BOOL]
userenv.CreateEnvironmentBlock.restype = wintypes.BOOL

userenv.DestroyEnvironmentBlock.argtypes = [ctypes.c_void_p]
userenv.DestroyEnvironmentBlock.restype = wintypes.BOOL

advapi32.CreateProcessAsUserW.argtypes = [
    wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR,
    ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
    wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
    ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION)
]
advapi32.CreateProcessAsUserW.restype = wintypes.BOOL


def launch_in_active_session(executable_path: str, arguments: str = "") -> bool:
    """Launches a process in the active user's session (Session 1+).
    
    This function is designed to be called by a Session 0 SYSTEM service. It grabs
    the active console session ID, extracts the logged-in user's token, duplicates
    it, builds the user's environment block, and launches the process on their desktop.
    """
    if not hasattr(ctypes, "WinDLL"):
        return False
        
    session_id = kernel32.WTSGetActiveConsoleSessionId()
    if session_id == 0xFFFFFFFF:
        return False # No active console session
        
    hToken = wintypes.HANDLE()
    if not wtsapi32.WTSQueryUserToken(session_id, ctypes.byref(hToken)):
        return False
        
    hTokenDuplicate = wintypes.HANDLE()
    # MAXIMUM_ALLOWED = 0x02000000, SecurityIdentification = 2, TokenPrimary = 1
    if not advapi32.DuplicateTokenEx(hToken, 0x02000000, None, 2, 1, ctypes.byref(hTokenDuplicate)):
        kernel32.CloseHandle(hToken)
        return False
        
    lpEnvironment = ctypes.c_void_p()
    if not userenv.CreateEnvironmentBlock(ctypes.byref(lpEnvironment), hTokenDuplicate, False):
        kernel32.CloseHandle(hTokenDuplicate)
        kernel32.CloseHandle(hToken)
        return False
        
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(STARTUPINFOW)
    # Target the interactive window station and desktop
    si.lpDesktop = ctypes.c_wchar_p("winsta0\\default")
    
    pi = PROCESS_INFORMATION()
    
    cmd_line = f'"{executable_path}" {arguments}'.strip()
    cmd_buffer = ctypes.create_unicode_buffer(cmd_line)
    
    # CREATE_UNICODE_ENVIRONMENT = 0x00000400, CREATE_NO_WINDOW = 0x08000000
    flags = 0x00000400 | 0x08000000
    
    success = advapi32.CreateProcessAsUserW(
        hTokenDuplicate,
        None, # lpApplicationName
        cmd_buffer, # lpCommandLine
        None, # lpProcessAttributes
        None, # lpThreadAttributes
        False, # bInheritHandles
        flags, # dwCreationFlags
        lpEnvironment,
        None, # lpCurrentDirectory
        ctypes.byref(si),
        ctypes.byref(pi)
    )
    
    # Critical Memory Cleanup
    userenv.DestroyEnvironmentBlock(lpEnvironment)
    kernel32.CloseHandle(hTokenDuplicate)
    kernel32.CloseHandle(hToken)
    
    if success:
        kernel32.CloseHandle(pi.hProcess)
        kernel32.CloseHandle(pi.hThread)
        
    return bool(success)


# --- Local Testing Block ---
if __name__ == "__main__":
    import pprint
    import time

    # ───────────────────────────────────────────────
    # TEST 1: Process Enumeration (Snapshot)
    # Uncomment to verify the endpoint can read running system processes.
    # ───────────────────────────────────────────────
    # print("=" * 60)
    # print("TEST 1: Process Enumeration")
    # print("=" * 60)
    # try:
    #     process_list = get_running_processes()
    #     print(f"Success! Found {len(process_list)} running processes.\n")
    #     print("First 15 processes:")
    #     pprint.pprint(process_list[:15])
    # except Exception as e:
    #     print(f"[!] Error reading system processes: {e}")

    # ───────────────────────────────────────────────
    # TEST 2: Drive Letter Polling (One Snapshot)
    # Uncomment to verify logical drives and peripheral detection.
    # ───────────────────────────────────────────────
    # print("\n" + "=" * 60)
    # print("TEST 2: GetLogicalDrives() — Full Drive Map")
    # print("=" * 60)
    # bitmask = _get_logical_drives()
    # print(f"\nRaw bitmask: 0b{bitmask:026b} ({bitmask})")
    # print(f"(Bit 0 = A:, bit 1 = B:, ..., bit 25 = Z:)\n")
    # all_drives = detect_current_drives()
    # print("All detected drives:")
    # for letter, dtype in sorted(all_drives.items()):
    #     type_name = {
    #         DRIVE_UNKNOWN:     "UNKNOWN",
    #         DRIVE_NO_ROOT_DIR: "NO_ROOT",
    #         DRIVE_REMOVABLE:   "REMOVABLE (USB/External)",
    #         DRIVE_FIXED:       "FIXED (Internal HDD/SSD)",
    #         DRIVE_REMOTE:      "REMOTE (Network Drive)",
    #         DRIVE_CDROM:       "CDROM (Optical)",
    #         DRIVE_RAMDISK:     "RAMDISK",
    #     }.get(dtype, f"UNKNOWN_{dtype}")
    #     print(f"  {letter}:\\  →  {type_name}")
    # peripherals = detect_peripheral_drives(all_drives)
    # if peripherals:
    #     print(f"\nFound {len(peripherals)} peripheral device(s):")
    #     pprint.pprint(peripherals)
    # else:
    #     print("\nNo peripheral drives detected right now.")
    #     print("(Try plugging in a USB flash drive and re-running.)")

    # ───────────────────────────────────────────────
    # TEST 3: Active Window Tracking & USB Tracking (Continuous)
    # Uncomment to verify real-time monitoring loop.
    # ───────────────────────────────────────────────
    # print("\n" + "=" * 60)
    # print("TEST 3: Active Window & USB Tracking")
    # print("=" * 60)
    # print("Press Ctrl+C to exit...")
    # try:
    #     while True:
    #         active_win = get_active_window()
    #         current_drives = detect_current_drives()
    #         peripherals = detect_peripheral_drives(current_drives)
    #         print(f"Active Window: {active_win} | USBs: {peripherals}")
    #         time.sleep(2)
    # except KeyboardInterrupt:
    #     print("\nExiting test loop.")

    # ───────────────────────────────────────────────
    # TEST 4: Stealth Screenshot Capture
    # Uncomment to verify screenshot capture.
    # ───────────────────────────────────────────────
    # print("\n" + "=" * 60)
    # print("TEST 4: Stealth Screenshot Capture")
    # print("=" * 60)
    # print("[+] Taking stealth screenshot...")
    # screenshot_result = capture_screenshot()
    # print("    -> Result:")
    # pprint.pprint(screenshot_result)
    # print("\n[+] Stealth test complete.")

    # ───────────────────────────────────────────────
    # TEST 5: Browser History Extraction
    # Currently ACTIVE test. Extracts recent Chrome history.
    # ───────────────────────────────────────────────
    # print("\n" + "=" * 60)
    # print("TEST 5: Browser History Extraction")
    # print("=" * 60)
    # print(f"[+] Extracting Chrome history for the last 1 hour(s)...")
    # history_result = extract_browser_history(hours_back=1)
    # print("    -> Result:")
    # pprint.pprint(history_result)
    # print("\n[+] Browser history test complete.")

