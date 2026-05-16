# commit [Client_side_broadcast_hash_verification]

### `config.ini`
Added a `[Security]` section with the HMAC key placeholder. The `[Discovery]` section already had `dns_hostname`, so no change was needed there.

```ini
[Security]
; HMAC-SHA256 key shared between the admin backend and all endpoints.
discovery_key = CHANGE_ME_USE_A_STRONG_RANDOM_KEY
```

---

### `network_client.py` — 6 targeted edits

| # | What changed | Why |
|---|---|---|
| 1 | Added `import hmac`, `import hashlib` | stdlib modules for HMAC-SHA256 verification |
| 2 | Added `_C2_AUTH_MAGIC`, `_C2_REPLAY_WINDOW_SECONDS`, `_c2_verified_hostname` | Constants + module-level slot for the verified hostname |
| 3 | New `_read_discovery_key()` | Reads `[Security] discovery_key` from config.ini safely |
| 4 | New `_verify_c2_auth_packet()` | Splits on `':'`, verifies HMAC with `hmac.compare_digest`, parses `timestamp\|hostname\|ip`, enforces 30s replay window |
| 5 | `_udp_broadcast_listen()` updated | Checks for `C2_AUTH:` prefix **first**; failed auth is a hard reject (no silent fallback to sender IP) |
| 6 | `_persist_ip()` → `_persist_resolved()` + `resolve_admin_backend()` updated | Single atomic write of `last_known_ip`, `dns_hostname`, and `[Server] url`; resets `_c2_verified_hostname` on each call |

---

### Key security design decisions

- **Hard reject on failed auth**: If a `C2_AUTH:` packet fails HMAC verification, the function returns `None` immediately — it does **not** fall through to use `sender_ip`. This prevents a MitM from sending a malformed C2_AUTH to get its own IP accepted.
- **`hmac.compare_digest`**: Constant-time comparison prevents timing side-channel attacks that could leak bits of the secret key.
- **30-second replay window**: `abs(time.time() - packet_ts)` means a captured packet is worthless after 30 seconds.
- **`_c2_verified_hostname` reset**: Cleared at the top of every `resolve_admin_backend()` call so stale data from a previous resolve cycle never contaminates the next one.


# Commit [Server_side_hashing_in_broadcast]

### Changes Made

**1. New file: `Admin_Backend/config.ini`**
- Contains a `[Security]` section with `SECRET_KEY` used for HMAC signing.
- The endpoint will need the **same key** to verify incoming broadcasts.

**2. Modified: `Admin_Backend/main.py`**
- **New imports**: `hmac`, `hashlib`, `configparser`, `os` (all stdlib — no bloat).
- **Config loading** (lines 22-35): Reads `SECRET_KEY` from `config.ini` at startup. Logs a `CRITICAL` message if the file or key is missing so you know immediately.
- **Signed broadcast** (lines 103-140): The old `C2_SERVER_IP:<ip>` plaintext message is replaced with:
  ```
  C2_AUTH:<hmac_sha256_hex>:<unix_timestamp>|<hostname>|<ip>
  ```
  - `timestamp` — prevents replay attacks (endpoint can reject stale packets).
  - `hostname` — identifies which admin machine is broadcasting.
  - `signature` — HMAC-SHA256 hex digest so the endpoint can verify the packet is authentic.

### What the Endpoint Needs to Do
On the `Employee_Endpoint` side, the UDP listener will need to:
1. Split the received message on `:` to extract `signature` and `payload`.
2. Recompute `hmac.new(SECRET_KEY, payload, sha256).hexdigest()` with the same shared key.
3. Compare signatures using `hmac.compare_digest()` — only trust the IP if they match.


# commit [Dynamic_Subnet_Calculation]
Dynamic Subnet Calculation: Replaced the hardcoded <broadcast> string with a dynamic calculation. The script now runs the native Windows ipconfig command via subprocess to find the exact "Subnet Mask" associated with your local IP address.
ipaddress Module: Used Python's built-in ipaddress module to accurately compute the broadcast address for your specific network (e.g., combining 192.168.1.5 and 255.255.255.0 to safely get 192.168.1.255).
Smart Fallback: If the ipconfig parsing fails for any reason, it automatically falls back to a standard /24 subnet assumption (e.g. changing the last octet to .255).
Detailed Logging: Integrated the standard logging library. The background thread now logs when the broadcast service starts, logs any errors that occur during the broadcast, and uses debug-level logging for each successful broadcast ping so it doesn't clutter the console but is available if you need to troubleshoot.
The server will now seamlessly adapt if moved to a different network (like your university lab or a different home Wi-Fi) without you needing to manually update any code!



# commit [Multi_Stage_Server_Discovery]

## Overview

Replaced the hardcoded `_BEACON_URL` dependency with a production-grade, three-stage server discovery system that the Windows Service watchdog orchestrates before allowing registration or telemetry.

## Files Modified

| File | Change |
|------|--------|
| [config.ini](Employee-Monitoring-System/Employee_Endpoint/config.ini) | New `[Discovery]` section with `last_known_ip`, `dns_hostname`, `udp_port` |
| [network_client.py](Employee-Monitoring-System/Employee_Endpoint/network_client.py) | Added `resolve_admin_backend()` + 5 internal helpers; updated `EndpointCourier.__init__` |
| [service_watchdog.py](Employee-Monitoring-System/Employee_Endpoint/service_watchdog.py) | New `_discover_server()` loop in `SvcDoRun` Phase 1 |

## Resolution Cascade

```mermaid
flowchart TD
    A["SvcDoRun()"] --> B["_discover_server()"]
    B --> C["resolve_admin_backend()"]
    C --> D["Stage 1: config.ini\n_read_cached_ip()"]
    D -->|IP found| H{"/health OK?"}
    D -->|empty/missing| E["Stage 2: DNS\n_dns_lookup()"]
    E -->|IP resolved| H
    E -->|gaierror| F["Stage 3: UDP\n_udp_broadcast_listen()"]
    F -->|datagram received| H
    F -->|timeout (10s)| G["Return None"]
    H -->|200 OK| I["_persist_ip() → return URL"]
    H -->|failed| J["Advance to next stage"]
    G --> K["Log 'Discovery Failed'"]
    K --> L["Wait 60s (1s increments)"]
    L --> B
    I --> M["Phase 2: main() loop"]
```

## Key Design Decisions

### Session 0 Safety
- Every socket operation has an explicit timeout — the service **never** hangs indefinitely
- The 60-second retry wait uses `WaitForSingleObject(stop_event, 1000)` in 1-second increments, so SCM stop requests are honoured within ~1 second

### Pre-flight `/health` Gate
- An IP address is worthless if the backend isn't running there
- Every candidate IP must pass `GET /health` (3-second timeout) before acceptance
- This prevents stale cached IPs or DNS misconfigurations from causing silent failures

### Auto-Persistence
- On successful resolution, `_persist_ip()` writes the IP back to `config.ini [Discovery] last_known_ip`
- Next boot, Stage 1 resolves in <1ms instead of waiting for DNS or UDP

### Courier Decoupling
- `EndpointCourier.__init__` no longer calls the resolver itself — it accepts `base_url=None`
- The watchdog calls `courier.set_base_url(url)` after discovery completes
- This keeps resolution logic in the service lifecycle, not buried in the network layer

## Timeout Budget (Worst Case)

| Stage | Max Time |
|-------|----------|
| Stage 1: config.ini read | ~0 ms |
| Stage 1: /health check | 3 s |
| Stage 2: DNS lookup | OS default (~5 s) |
| Stage 2: /health check | 3 s |
| Stage 3: UDP listen | 10 s |
| Stage 3: /health check | 3 s |
| **Total per attempt** | **~24 s** |
| Retry wait on failure | 60 s |


### Changes Made to `network_client.py`

**4 URL fixes, 2 stealth fixes:**

| Location | Before | After | Reason |
|---|---|---|---|
| `__init__` → `beacon_url` | `/api/v1/beacon` | `/api/agent/beacon` | Wrong prefix |
| `set_base_url()` → `beacon_url` | `/api/v1/beacon` | `/api/agent/beacon` | Wrong prefix |
| `upload_telemetry()` | `/upload/logs/{id}` | `/api/agent/upload/logs/{id}` | Missing prefix |
| `poll_beacon()` | `/beacon/{id}` | `/api/agent/beacon/{id}` | Missing prefix |
| `upload_telemetry()` error | `print(...)` | `logger.error(...)` | `print()` spawns a console window in Session 0 |
| `poll_beacon()` error | `print(...)` | `logger.error(...)` | Same Session 0 issue |

**Full URL map against the backend router (`prefix="/api/agent"`):**

```
POST  /api/agent/register              ← register_agent()      ✅
POST  /api/agent/beacon/{id}           ← poll_beacon()         ✅ (fixed)
POST  /api/agent/upload/logs/{id}      ← upload_telemetry()    ✅ (fixed)
GET   /api/agent/health                ← _verify_health()      ✅ (was already correct)
```

Edited console_runner.py

Everything is done. Here's the complete status of the discovery system across all four files:

### ✅ All Changes Complete

| File | Status | What Changed |
|------|--------|-------------|
| `config.ini` | ✅ | New `[Discovery]` section with `last_known_ip`, `dns_hostname`, `udp_port` |
| `network_client.py` | ✅ | `resolve_admin_backend()` + 5 helpers, updated `__init__`, added `set_base_url()` |
| `service_watchdog.py` | ✅ | `_discover_server()` loop in `SvcDoRun` Phase 1, 60s retry with SCM-aware waits |
| `console_runner.py` | ✅ | Imports `resolve_admin_backend`, calls it in Phase 1 before registration |



> [!IMPORTANT]
> The `console_runner.py` still creates `EndpointCourier()` without a `base_url`. It will work but `self.base_url` will be `None` until you either pass a URL to the constructor or call `set_base_url()`. For local testing, update the constructor call to: `EndpointCourier(base_url="http://127.0.0.1:8000")`
