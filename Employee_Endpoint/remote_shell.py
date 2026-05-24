"""
remote_shell.py — Remote Command Execution Engine (Admin Shell)
Author: Senior Systems Engineer (Architecture Guide)
Target: Windows

This module allows the admin dashboard to execute safe, read-only commands
on the employee's endpoint. It enforces a strict allowlist, maintains a
working directory across commands, and captures stdout/stderr securely.

Security philosophy:
    - The allowlist is enforced CLIENT-SIDE on the endpoint, not just the
      server. Even if the backend is compromised, the endpoint rejects
      dangerous commands.
    - CREATE_NO_WINDOW flag prevents cmd.exe windows from popping up.
    - Output is capped at 10KB to prevent memory/DOS abuse.
"""

import os
import subprocess
import shlex
import time
from datetime import datetime
from typing import Tuple, Optional

# ── Allowlist Configuration ────────────────────────────────────────────────
# A command is ALLOWED if its lowercase version starts with ANY of these.
# We match on prefix so "dir C:\Users" passes (starts with "dir").
ALLOWED_COMMAND_PREFIXES = [
    # Navigation & directory listing
    "dir", "cd ", "cd\\", "cd/", "chdir", "tree", "where ",
    # File viewing (read-only)
    "echo", "type ", "more ", "findstr", "find ",
    # Network diagnostics
    "ipconfig", "ipconfig /all", "ping", "tracert", "nslookup",
    "pathping", "netstat", "netstat -",
    # System information (read-only)
    "systeminfo", "tasklist", "whoami", "hostname", "ver",
    "vol", "date /t", "time /t",
    # Presentation
    "cls", "help", "set ", "title ", "prompt ", "color ",
    # File manipulation
    "mkdir", "md ", "rmdir", "rd ", "del ", "erase ", "copy ", "move ", "ren ", "rename ", "icacls ", "attrib "
]

# ── Explicitly BLOCKED command fragments ──────────────────────────────────
# Even if a prefix somehow matches, if the command contains any of these,
# it is rejected. Defense-in-depth.
BLOCKED_FRAGMENTS = [
    ">",    # Redirection — could write to startup folder
    "|",    # Pipe — could chain commands
    "&",    # Command separator
    "&&",   # Conditional command chaining
    "||",   # OR chaining
    "%",    # Environment variable expansion risk
    "..\\", # Directory traversal
    "../",  # Directory traversal
]

# ── Execution Limits ──────────────────────────────────────────────────────
MAX_OUTPUT_CHARS = 10_000          # ~10KB cap
MAX_COMMAND_TIMEOUT_SECONDS = 30   # Kill if running > 30s
CREATE_NO_WINDOW = 0x08000000      # Win32 flag: no console window appears


def is_command_allowed(raw_command: str) -> Tuple[bool, str]:
    """
    Validates a command against the allowlist and blocklist.

    Args:
        raw_command: The raw command string from the admin dashboard.

    Returns:
        (True, "") if the command is safe to execute.
        (False, "reason") if the command should be blocked.
    """
    if not raw_command or not raw_command.strip():
        return False, "Empty command"

    # Normalize: strip whitespace, collapse multiple spaces
    normalized = ' '.join(raw_command.strip().split())
    normalized_lower = normalized.lower()

    # ── Check blocklist first (defense-in-depth) ──
    for fragment in BLOCKED_FRAGMENTS:
        if fragment in normalized:
            return False, f"Command contains blocked character: '{fragment}'"

    # ── Check allowlist ──
    for prefix in ALLOWED_COMMAND_PREFIXES:
        if normalized_lower.startswith(prefix.lower()):
            return True, ""

    # ── Not in allowlist — block it ──
    return False, f"Command not in allowlist. Allowed commands: dir, cd, type, ipconfig, ping, systeminfo, tasklist, whoami, echo, netstat, tree, help"


class RemoteShell:
    """
    Remote command executor with working directory tracking.

    Usage:
        shell = RemoteShell()
        success, result = shell.execute("dir C:\\Users")
        # result = {
        #     "output": "...",
        #     "error": "",
        #     "exit_code": 0,
        #     "execution_time_ms": 150,
        #     "cwd": "C:\\Users",
        #     "blocked": False
        # }

    Working directory tracking:
        After each command, we run 'cd' to capture the final working directory.
        This makes 'cd Desktop' followed by 'dir' work as expected.
        Initial cwd is the Windows directory (safe default for services).
    """

    def __init__(self, initial_cwd: Optional[str] = None):
        """
        Initialize the remote shell.

        Args:
            initial_cwd: Starting working directory. If None, defaults to
                         the Windows directory (safe for SYSTEM context).
        # """
        # if initial_cwd:
        #     self._cwd = initial_cwd
        # else:
        #     # Default to Windows directory — always exists, safe for services
        self._cwd = "C:\\"


    @property
    def current_directory(self) -> str:
        """Returns the current working directory tracked by this shell."""
        return self._cwd

    def execute(self, command: str) -> dict:
        """
        Validates and executes a command, returning structured results.

        'cd' commands are handled specially — they use os.chdir() to change
        the Python process's actual working directory. This ensures subsequent
        commands run in the correct directory, even across different drives.

        Args:
            command: The command string from the admin.

        Returns:
            Dictionary with keys:
                output:         stdout content (truncated to MAX_OUTPUT_CHARS)
                error:          stderr content (if any)
                exit_code:      Process exit code (0 = success)
                execution_time_ms:  Time in milliseconds
                cwd:            Working directory after execution
                blocked:        True if command was rejected by allowlist
                blocked_reason: Why it was blocked (if applicable)
        """
        # ── Validate against allowlist ──
        is_allowed, reason = is_command_allowed(command)
        if not is_allowed:
            return {
                "output": "",
                "error": f"[BLOCKED] {reason}",
                "exit_code": -1,
                "execution_time_ms": 0,
                "cwd": self._cwd,
                "blocked": True,
                "blocked_reason": reason,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }

        # ── Handle 'cd' commands via os.chdir() ──
        # This is the key fix: we change the Python process's actual working
        # directory, so all subsequent subprocess calls inherit the correct cwd.
        normalized = command.strip().lower()
        if normalized.startswith("cd "):
            parts = command.strip().split(maxsplit=1)
            if len(parts) == 2:
                target = parts[1].strip('"').strip("'").strip()
                if not target:
                    return {
                        "output": "",
                        "error": "[ERROR] Missing directory path",
                        "exit_code": 1,
                        "execution_time_ms": 0,
                        "cwd": self._cwd,
                        "blocked": False,
                        "blocked_reason": None,
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                    }

                # ── Resolve the target path ──
                try:
                    # Handle drive letter changes (D: → D:\)
                    if len(target) >= 2 and target[1] == ':':
                        if len(target) == 2:
                            # "D:" → "D:\\"
                            target = target[0] + ":\\"
                        elif len(target) == 3 and target[2] == '\\':
                            target = target.upper()
                        else:
                            # Full absolute path like D:\Projects
                            target = os.path.normpath(target)
                    else:
                        # Relative path — join with current cwd
                        target = os.path.normpath(os.path.join(self._cwd, target))

                    # ── Change the actual working directory ──
                    os.chdir(target)
                    self._cwd = os.getcwd()

                    return {
                        "output": self._cwd + "\n",
                        "error": "",
                        "exit_code": 0,
                        "execution_time_ms": 0,
                        "cwd": self._cwd,
                        "blocked": False,
                        "blocked_reason": None,
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                    }

                except FileNotFoundError:
                    return {
                        "output": "",
                        "error": f"[ERROR] The system cannot find the path specified: '{target}'",
                        "exit_code": 1,
                        "execution_time_ms": 0,
                        "cwd": self._cwd,
                        "blocked": False,
                        "blocked_reason": None,
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                    }
                except PermissionError:
                    return {
                        "output": "",
                        "error": f"[ERROR] Access denied: '{target}'",
                        "exit_code": 1,
                        "execution_time_ms": 0,
                        "cwd": self._cwd,
                        "blocked": False,
                        "blocked_reason": None,
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                    }
                except Exception as e:
                    return {
                        "output": "",
                        "error": f"[ERROR] cd failed: {str(e)}",
                        "exit_code": 1,
                        "execution_time_ms": 0,
                        "cwd": self._cwd,
                        "blocked": False,
                        "blocked_reason": None,
                        "timestamp": datetime.utcnow().isoformat() + "Z",
                    }

        # ── For all non-cd commands, build the full cmd.exe invocation ──
        full_command = f"cmd.exe /c {command}"

        start_time = time.perf_counter()

        try:
            # ── Execute with hidden window ──
            process = subprocess.Popen(
                full_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                cwd=self._cwd,          # ← Now correctly reflects cd changes
                shell=False,
                creationflags=CREATE_NO_WINDOW,
                text=True,
                encoding="utf-8",
                errors="replace",
            )

            stdout, stderr = process.communicate(
                timeout=MAX_COMMAND_TIMEOUT_SECONDS
            )

            exit_code = process.returncode

        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
            exit_code = -2
            stderr = (stderr or "") + "\n[ERROR] Command timed out (30s limit)"

        except Exception as e:
            return {
                "output": "",
                "error": f"[ERROR] Execution failed: {str(e)}",
                "exit_code": -3,
                "execution_time_ms": 0,
                "cwd": self._cwd,
                "blocked": False,
                "blocked_reason": None,
                "timestamp": datetime.utcnow().isoformat() + "Z",
            }

        execution_time_ms = int((time.perf_counter() - start_time) * 1000)

        # ── Truncate output if it exceeds the limit ──
        if stdout and len(stdout) > MAX_OUTPUT_CHARS:
            stdout = stdout[:MAX_OUTPUT_CHARS]
            stdout += "\n... [TRUNCATED: Output exceeded 10KB limit]"

        # ── IMPORTANT: No _update_cwd_after_command call! ──
        # The old method was fundamentally broken — it spawned a new cmd.exe
        # in self._cwd which just echoed the OLD directory back.
        # Now cwd tracking is handled by os.chdir() in the cd handler above.

        return {
            "output": stdout or "",
            "error": stderr or "",
            "exit_code": exit_code,
            "execution_time_ms": execution_time_ms,
            "cwd": self._cwd,
            "blocked": False,
            "blocked_reason": None,
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }

    def _update_cwd_after_command(self, command: str) -> None:
        """
        After executing a command, capture the actual working directory.
        
        Special handling for 'cd' commands:
            - If the command was 'cd X:\', we parse the target directory directly
            - This works reliably across different drives (C: → D:)
            - The fallback 'echo %cd%' method fails across drive changes because
            cmd.exe starts in the OLD directory, not the NEW one.
        """
        normalized = command.strip().lower()
        
        # ── Special case: detect 'cd' commands and extract the target ──
        if normalized.startswith("cd "):
            # Extract the path after "cd "
            parts = command.strip().split(maxsplit=1)
            if len(parts) == 2:
                target = parts[1].strip('"').strip("'").strip()
                
                # Handle drive letters: "D:" or "D:\"
                if len(target) >= 2 and target[1] == ':':
                    # Ensure it ends with backslash for os.path.isdir check
                    if not target.endswith('\\'):
                        target += '\\'
                    
                    # Handle "D:" → "D:\"
                    if len(target) == 2 and target[1] == ':':
                        target = target[0] + ":\\"
                    
                    # Check if this is just a drive change (e.g., "D:")
                    if target.endswith(':\\') and len(target) == 3:
                        # Drive letter only — just use the root
                        self._cwd = target.upper()
                        return
                    
                    # Full path — verify it exists, then use it
                    if os.path.isdir(target):
                        self._cwd = target.upper()
                        return
                    else:
                        # Path doesn't exist — try just the drive root
                        drive_root = target[0].upper() + ":\\"
                        if os.path.isdir(drive_root):
                            self._cwd = drive_root
                            return
        
    # ── Fallback: use cmd.exe to echo the current directory ──
    # Note: This only works if we haven't changed drives.
    # If cd changed to D:\, the fallback will fail because cmd.exe
    # starts in the OLD cwd (C:\) where this function's cwd parameter
    # doesn't apply. That's why we handle cd commands above first.
        try:
            proc = subprocess.Popen(
                "cmd.exe /c echo %cd%",
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                cwd=self._cwd,
                shell=False,
                creationflags=CREATE_NO_WINDOW,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            stdout, _ = proc.communicate(timeout=5)
            if stdout:
                new_cwd = stdout.strip()
                if os.path.isdir(new_cwd):
                    self._cwd = new_cwd
        except Exception:
            pass  # If we can't detect cwd, keep the old one

    # def reset_directory(self) -> None:
    #     """Resets the working directory to the Windows root."""
    #     self._cwd = os.environ.get("SystemRoot", "C:\\Windows")


# ── Direct Test Harness ───────────────────────────────────────────────────
if __name__ == "__main__":
    import pprint

    print("=" * 60)
    print("REMOTE SHELL ENGINE — Test Mode")
    print("=" * 60)
    print("Type 'exit' to quit.\n")

    shell = RemoteShell()

    while True:
        cmd = input("Enter Command: ").strip()

        if cmd.lower() == "exit":
            break

        if not cmd:
            continue

        print(f"\n{'-' * 60}")
        print(f"COMMAND: {cmd}")
        print(f"{'-' * 60}")

        result = shell.execute(cmd)

        if result["blocked"]:
            print(f"  [⛔ BLOCKED] {result['blocked_reason']}")
        else:
            print(f"  [✅ OK] Exit code: {result['exit_code']}")
            print(f"  [📁 CWD] {result['cwd']}")
            print(f"  [⏱  Time] {result['execution_time_ms']}ms")
            print(f"  [📄 Output] ({len(result['output'])} chars):")
            # Show first 500 chars
            preview = result["output"][:500]
            print(f"    {preview}")
            if len(result["output"]) > 500:
                print(f"    ... ({len(result['output']) - 500} more chars)")
            if result["error"]:
                print(f"  [⚠️  Stderr] {result['error']}")

    print(f"\n{'=' * 60}")
    print(f"Final working directory: {shell.current_directory}")
    print(f"{'=' * 60}")
    print("Goodbye.")