#include "workers.hpp"

#include <algorithm>
#include <cstdint>
#include <iomanip>
#include <memory>
#include <sstream>
#include <string>

#include "ipc_manager.hpp"
#include "ipc_types.hpp"
#include "logger.hpp"

namespace agentd {

namespace {

const char* category_name(std::uint32_t cat) {
    switch (static_cast<EventCategory>(cat)) {
        case EventCategory::kHeartbeat: return "HEARTBEAT";
        case EventCategory::kFileEvent: return "FILE_EVENT";
        case EventCategory::kUsbEvent:  return "USB_EVENT";
        case EventCategory::kSystem:    return "SYSTEM";
        default:                        return "UNKNOWN";
    }
}

}  // namespace

int run_control_worker(const WorkerConfig& cfg,
                       const volatile sig_atomic_t& stop_flag) {
    IpcManager ipc;
    if (!ipc.attach(cfg.ipc_key_path)) {
        log::error("worker_control", "failed to attach to IPC");
        return 1;
    }

    log::info("worker_control", "started (local drain mode, no C2 transport yet)");

    auto snap = std::make_unique<TelemetrySnapshot>();
    std::uint64_t last_seq = 0;

    while (!stop_flag) {
        std::uint64_t dropped = 0;
        if (ipc.read_telemetry(*snap, dropped, stop_flag)) {
            if (snap->sequence != 0 && snap->sequence != last_seq) {
                last_seq = snap->sequence;

                std::ostringstream oss;
                oss << std::fixed << std::setprecision(2)
                    << "telemetry seq=" << snap->sequence
                    << " procs=" << snap->process_count << "/" << snap->total_processes_seen
                    << " load=" << snap->load_1m << "/" << snap->load_5m << "/" << snap->load_15m
                    << " mem_avail_kb=" << snap->mem_available_kb << "/" << snap->mem_total_kb
                    << " dropped=" << dropped
                    << " top=[";

                std::uint32_t top_n = std::min<std::uint32_t>(snap->process_count, 3);
                for (std::uint32_t i = 0; i < top_n; ++i) {
                    if (i > 0) {
                        oss << ", ";
                    }
                    const auto& p = snap->processes[i];
                    oss << p.pid << ":" << p.name << "(" << p.rss_kb << "KB)";
                }
                oss << "]";
                log::info("worker_control", oss.str());
            }
        }

        // Drain all currently queued events without blocking.
        while (!stop_flag) {
            EventMessage msg {};
            IpcStatus st = ipc.recv_event_nowait(msg);
            if (st == IpcStatus::kOk) {
                std::ostringstream oss;
                oss << "event ts=" << msg.timestamp_sec
                    << " seq=" << msg.sequence
                    << " cat=" << category_name(msg.category)
                    << " sev=" << msg.severity
                    << " src=" << msg.source
                    << " summary=\"" << msg.summary << "\"";
                log::info("worker_control", oss.str());
                continue;
            }
            if (st == IpcStatus::kWouldBlock || st == IpcStatus::kInterrupted) {
                break;
            }
            log::warn("worker_control", "error draining message queue");
            break;
        }

        interruptible_sleep_ms(500, stop_flag);
    }

    ipc.detach();
    log::info("worker_control", "exiting cleanly");
    return 0;
}

}  // namespace agentd
