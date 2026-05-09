"""Native Windows sensor helpers for the endpoint engine.

This file intentionally stays close to the Win32 API surface. The first sensor
exposes process enumeration using Toolhelp snapshots so the watchdog can later
layer telemetry, kill-switch logic, and command execution on top.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

TH32CS_SNAPPROCESS = 0x00000002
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


# --- Local Testing Block ---
if __name__ == "__main__":
    import pprint
    
    print("Taking snapshot of Windows memory...")
    try:
        process_list = get_running_processes()
        print(f"Success! Found {len(process_list)} running processes.\n")
        
        # Let's print just the first 15 so it doesn't flood your terminal
        print("First 15 processes:")
        pprint.pprint(process_list[:15])
        
    except Exception as e:
        print(f"[!] Error reading system processes: {e}")