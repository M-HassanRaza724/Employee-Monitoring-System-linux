# AGENTS.md — OmniGuard Linux (`agentd`)

## Active Architecture Scope
This repository contains two distinct endpoint implementations:
- **`Linux_Agent/` (Active):** Native Linux C++17 endpoint telemetry and control daemon (`agentd`) using a multi-process Supervisor–Worker architecture, POSIX system calls, `/proc`, `epoll`/`inotify`/`netlink`, System V IPC, and `systemd`.
- **`Employee_Endpoint/` (Legacy):** Original Windows Python prototype (`ctypes`, `pywin32`, `tkinter`). Do **not** modify `Employee_Endpoint/` unless explicitly asked.

## Engineering Rules for `Linux_Agent/`
- **Language & Flags:** C++17 compiled with `g++ -std=c++17 -Wall -Wextra -Werror -O2`. Zero warnings allowed.
- **Dependencies:**
  - Phase 1–2: Strictly zero external dependencies (C++17 STL + POSIX + System V IPC only).
  - Phase 3: Planned `libcurl` + OpenSSL + `nlohmann/json` for C2 transport.
- **Process & Signal Safety:**
  - `sigaction` handlers must only write `volatile sig_atomic_t` flags — never allocate, log, or call IPC/stdio functions inside signal handlers.
  - Wrap blocking syscalls (`waitpid`, `semop`, `msgrcv`, `msgsnd`, `nanosleep`) in `EINTR`-aware loops that check shutdown flags.
  - Reap children via `while ((pid = waitpid(-1, &status, WNOHANG)) > 0)` to prevent zombies.
  - Support both `--foreground` (`systemd Type=simple`) and `--daemon` (classic `fork` + `setsid` + `umask(0)` + `chdir("/")` + stdio to `/dev/null`).
- **System V IPC Safety:**
  - Always use `SEM_UNDO` on `semop()` mutex operations so a `SIGKILL`ed worker never deadlocks Shared Memory.
  - Always use `IPC_NOWAIT` on `msgsnd()` in producers (`worker_events`) with drop counters; `kernel.msgmnb` defaults to `16384` bytes on Ubuntu.
  - Keep `EventMessage` POD and compact (`<= 512` bytes total).
  - Use `0600` permissions on SHM, semaphore, and MQ objects; distinct `ftok` `proj_id`s (`'S'`, `'M'`, `'Q'`).
  - Destroy all IPC objects with `IPC_RMID` on clean Supervisor shutdown.
- **Backend Alignment:**
  - Do not modify `Admin_Backend/` or `Admin_Frontend/` during agent phases unless explicitly requested.
  - Target existing `Admin_Backend` contracts: uppercase `LogEventType` member names, `peripherals` key for `USB_EVENT`, real `RemoteCommandResult` fields (`output`, `error`, `exit_code`, `execution_time_ms`, `cwd`, `blocked`, `blocked_reason`), and a 10–15s beacon interval (backend online cutoff is 25s).
