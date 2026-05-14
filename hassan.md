Edited console_runner.py
Viewed console_runner.py:92-122

Everything is done. Here's the complete status of the discovery system across all four files:

### ✅ All Changes Complete

| File | Status | What Changed |
|------|--------|-------------|
| `config.ini` | ✅ | New `[Discovery]` section with `last_known_ip`, `dns_hostname`, `udp_port` |
| `network_client.py` | ✅ | `resolve_admin_backend()` + 5 helpers, updated `__init__`, added `set_base_url()` |
| `service_watchdog.py` | ✅ | `_discover_server()` loop in `SvcDoRun` Phase 1, 60s retry with SCM-aware waits |
| `console_runner.py` | ✅ | Imports `resolve_admin_backend`, calls it in Phase 1 before registration |


# Multi-Stage Server Discovery — Implementation Walkthrough

## Overview

Replaced the hardcoded `_BEACON_URL` dependency with a production-grade, three-stage server discovery system that the Windows Service watchdog orchestrates before allowing registration or telemetry.

## Files Modified

| File | Change |
|------|--------|
| [config.ini](file:///d:/CS/4thsem/Material/ISL_CSC-201L/Projects/Employee-Monitoring-System/Employee_Endpoint/config.ini) | New `[Discovery]` section with `last_known_ip`, `dns_hostname`, `udp_port` |
| [network_client.py](file:///d:/CS/4thsem/Material/ISL_CSC-201L/Projects/Employee-Monitoring-System/Employee_Endpoint/network_client.py) | Added `resolve_admin_backend()` + 5 internal helpers; updated `EndpointCourier.__init__` |
| [service_watchdog.py](file:///d:/CS/4thsem/Material/ISL_CSC-201L/Projects/Employee-Monitoring-System/Employee_Endpoint/service_watchdog.py) | New `_discover_server()` loop in `SvcDoRun` Phase 1 |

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

> [!IMPORTANT]
> The `console_runner.py` still creates `EndpointCourier()` without a `base_url`. It will work but `self.base_url` will be `None` until you either pass a URL to the constructor or call `set_base_url()`. For local testing, update the constructor call to: `EndpointCourier(base_url="http://127.0.0.1:8000")`
