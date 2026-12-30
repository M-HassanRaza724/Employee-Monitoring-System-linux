#include "workers.hpp"

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <ctime>
#include <deque>
#include <iomanip>
#include <memory>
#include <nlohmann/json.hpp>
#include <random>
#include <sstream>
#include <string>
#include <unistd.h>
#include <vector>

#include "control_executor.hpp"
#include "http_client.hpp"
#include "ipc_manager.hpp"
#include "ipc_types.hpp"
#include "logger.hpp"

namespace agentd {

namespace {

using json = nlohmann::json;
using Clock = std::chrono::steady_clock;

constexpr std::size_t kMaxPendingEvents = 256;
constexpr int         kDrainPollMs      = 500;
constexpr int         kMaxBackoffSec    = 20;

const char* category_name(std::uint32_t cat) {
    switch (static_cast<EventCategory>(cat)) {
        case EventCategory::kHeartbeat: return "HEARTBEAT";
        case EventCategory::kFileEvent: return "FILE_EVENT";
        case EventCategory::kUsbEvent:  return "USB_EVENT";
        case EventCategory::kSystem:    return "SYSTEM";
        default:                        return "UNKNOWN";
    }
}

std::string trim_trailing_slash(std::string url) {
    while (!url.empty() && url.back() == '/') {
        url.pop_back();
    }
    return url;
}

int sample_beacon_interval_ms(std::mt19937& rng) {
    // Gaussian jitter centered at 12s, clamped strictly to [10s, 15s]
    // (well inside Admin_Backend's 25s online cutoff).
    std::normal_distribution<double> dist(12.0, 1.0);
    double sec = std::clamp(dist(rng), 10.0, 15.0);
    return static_cast<int>(sec * 1000.0);
}

std::vector<std::int32_t> read_protected_pids(IpcManager& ipc,
                                              const volatile sig_atomic_t& stop_flag) {
    std::int32_t raw[kWorkerCount] {};
    std::vector<std::int32_t> out;
    if (ipc.get_worker_pids(raw, stop_flag)) {
        for (std::size_t i = 0; i < kWorkerCount; ++i) {
            if (raw[i] > 0) {
                out.push_back(raw[i]);
            }
        }
    }
    return out;
}

bool register_with_c2(HttpClient& http,
                      const std::string& server_url,
                      const std::string& agent_id_file,
                      std::string& out_agent_id) {
    HardwareHashes hw = compute_hardware_hashes();
    std::string hostname = get_hostname_str();
    std::string ip_addr  = get_local_ip_str();
    std::string os_ver   = get_os_version_str();
    double      ts       = static_cast<double>(std::time(nullptr));

    json payload = {
        {"hostname", hostname},
        {"ip_address", ip_addr},
        {"os_version", os_ver},
        {"timestamp", ts},
        {"hardware_hashes", {
            {"hash_mb", hw.hash_mb},
            {"hash_cpu", hw.hash_cpu},
            {"hash_ssd", hw.hash_ssd},
        }},
        {"tpm_public_key", "linux-agentd-v1"},
    };
    payload["signature"] = sha256_hex(payload.dump());

    std::string url = server_url + "/api/agent/register";
    HttpResponse resp = http.post_json(url, payload.dump());
    if (!resp.ok) {
        std::ostringstream oss;
        oss << "registration failed http=" << resp.http_code
            << " err=\"" << (resp.error.empty() ? resp.body : resp.error) << "\"";
        log::warn("worker_control", oss.str());
        return false;
    }

    try {
        json parsed = json::parse(resp.body);
        out_agent_id = parsed.at("id").get<std::string>();
    } catch (const std::exception& e) {
        log::warn("worker_control", std::string("invalid registration JSON: ") + e.what());
        return false;
    }

    save_agent_id(agent_id_file, out_agent_id);
    log::info("worker_control",
              "registered with C2 server url=" + server_url + " agent_id=" + out_agent_id);
    return true;
}

json build_process_snapshot_log(const TelemetrySnapshot& snap) {
    json procs = json::array();
    for (std::uint32_t i = 0; i < snap.process_count; ++i) {
        const auto& p = snap.processes[i];
        procs.push_back({
            {"pid", p.pid},
            {"ppid", p.ppid},
            {"name", std::string(p.name)},
            {"state", std::string(1, p.state)},
            {"nice", p.nice_val},
            {"rss_kb", p.rss_kb},
            {"memory", std::to_string(p.rss_kb) + " KB"},
        });
    }

    return {
        {"event_type", "PROCESS_SNAPSHOT"},
        {"timestamp", static_cast<double>(snap.timestamp_sec)},
        {"event_data", {
            {"sequence", snap.sequence},
            {"load_1m", snap.load_1m},
            {"load_5m", snap.load_5m},
            {"load_15m", snap.load_15m},
            {"mem_total_kb", snap.mem_total_kb},
            {"mem_available_kb", snap.mem_available_kb},
            {"mem_free_kb", snap.mem_free_kb},
            {"process_count", snap.process_count},
            {"total_processes_seen", snap.total_processes_seen},
            {"processes", procs},
        }},
    };
}

json build_event_log(const EventMessage& msg) {
    // Admin_Backend stores Log.event_type as SQLEnum(LogEventType).
    // Valid uppercase member names include PROCESS_SNAPSHOT, USB_EVENT, SYSTEM_ERROR.
    std::string summary(msg.summary);
    if (static_cast<EventCategory>(msg.category) == EventCategory::kUsbEvent) {
        // Align with Admin_Frontend/src/Components/LogsTable.jsx mapDrive():
        // reads path/letter, name/label, and type/drive_type on each peripheral entry.
        return {
            {"event_type", "USB_EVENT"},
            {"timestamp", static_cast<double>(msg.timestamp_sec)},
            {"event_data", {
                {"source", std::string(msg.source)},
                {"severity", msg.severity},
                {"sequence", msg.sequence},
                {"peripherals", json::array({
                    {
                        {"path", summary},
                        {"name", std::string(msg.source)},
                        {"type", "usb_uevent"},
                        {"summary", summary},
                    },
                })},
            }},
        };
    }

    // Include "content" so LogsTable.jsx General Live Feed renders readable text
    // instead of falling back to JSON.stringify(parsed).
    return {
        {"event_type", "SYSTEM_ERROR"},
        {"timestamp", static_cast<double>(msg.timestamp_sec)},
        {"event_data", {
            {"kind", category_name(msg.category)},
            {"source", std::string(msg.source)},
            {"severity", msg.severity},
            {"sequence", msg.sequence},
            {"content", "[" + std::string(category_name(msg.category)) + "] " + summary},
            {"summary", summary},
        }},
    };
}

void poll_and_execute_remote_commands(HttpClient& http,
                                      const std::string& server_url,
                                      const std::string& agent_id,
                                      IpcManager& ipc,
                                      const volatile sig_atomic_t& stop_flag) {
    std::string url = server_url + "/api/remote-commands/pending?agent_id=" + agent_id;
    HttpResponse resp = http.get(url);
    if (!resp.ok) {
        if (resp.http_code != 0) {
            std::ostringstream oss;
            oss << "pending remote-commands poll failed http=" << resp.http_code;
            log::warn("worker_control", oss.str());
        }
        return;
    }

    json cmds;
    try {
        cmds = json::parse(resp.body);
    } catch (const std::exception& e) {
        log::warn("worker_control", std::string("invalid remote-commands JSON: ") + e.what());
        return;
    }

    if (!cmds.is_array()) {
        return;
    }

    auto protected_pids = read_protected_pids(ipc, stop_flag);
    for (const auto& cmd : cmds) {
        if (stop_flag) {
            break;
        }
        int cmd_id = cmd.value("id", -1);
        std::string cmd_str = cmd.value("command_string", "");
        if (cmd_id < 0) {
            continue;
        }

        ControlResult res = execute_control_command(cmd_str, protected_pids);

        json result_body = {
            {"output", res.output},
            {"error", res.error},
            {"exit_code", res.exit_code},
            {"execution_time_ms", res.execution_time_ms},
            {"cwd", res.cwd},
            {"blocked", res.blocked},
        };
        if (res.blocked) {
            result_body["blocked_reason"] = res.blocked_reason;
        } else {
            result_body["blocked_reason"] = nullptr;
        }

        std::string patch_url = server_url + "/api/remote-commands/" +
                                std::to_string(cmd_id) + "/result";
        HttpResponse pr = http.patch_json(patch_url, result_body.dump());
        if (!pr.ok) {
            std::ostringstream oss;
            oss << "failed to submit result for cmd_id=" << cmd_id
                << " http=" << pr.http_code
                << " err=\"" << (pr.error.empty() ? pr.body : pr.error) << "\"";
            log::warn("worker_control", oss.str());
        } else {
            std::ostringstream oss;
            oss << "submitted result cmd_id=" << cmd_id
                << " blocked=" << (res.blocked ? "true" : "false")
                << " exit_code=" << res.exit_code
                << " http=" << pr.http_code;
            log::info("worker_control", oss.str());
        }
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
    ipc.set_worker_pid(2, static_cast<std::int32_t>(::getpid()), stop_flag);

    std::string server_url = trim_trailing_slash(cfg.server_url);
    if (cfg.use_discovery && !cfg.discovery_secret.empty()) {
        std::string discovered = discover_c2_server(cfg.discovery_secret, kDiscoveryPort, 2500);
        if (!discovered.empty()) {
            server_url = discovered;
        }
    }

    log::info("worker_control",
              "started (C2 bridge server_url=" + server_url +
                  " agent_id_file=" + cfg.agent_id_file + ")");

    HttpClient http;
    std::string agent_id = load_agent_id(cfg.agent_id_file);
    if (!agent_id.empty()) {
        log::info("worker_control", "loaded cached agent_id=" + agent_id);
    }

    std::random_device rd;
    std::mt19937 rng(rd());

    auto snap = std::make_unique<TelemetrySnapshot>();
    std::uint64_t last_log_seq = 0;
    std::uint64_t last_upload_seq = 0;
    std::deque<EventMessage> pending_events;

    int backoff_sec = 0;
    auto next_sync = Clock::now();  // Perform initial register + beacon immediately.

    while (!stop_flag) {
        std::uint64_t dropped = 0;
        if (ipc.read_telemetry(*snap, dropped, stop_flag)) {
            if (snap->sequence != 0 && snap->sequence != last_log_seq) {
                last_log_seq = snap->sequence;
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
                    if (i > 0) oss << ", ";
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

                if (pending_events.size() >= kMaxPendingEvents) {
                    pending_events.pop_front();
                }
                pending_events.push_back(msg);
                continue;
            }
            if (st == IpcStatus::kWouldBlock || st == IpcStatus::kInterrupted) {
                break;
            }
            log::warn("worker_control", "error draining message queue");
            break;
        }

        // C2 sync cycle (register -> beacon -> upload logs -> poll remote commands).
        if (!stop_flag && Clock::now() >= next_sync) {
            bool cycle_ok = true;

            if (agent_id.empty()) {
                if (!register_with_c2(http, server_url, cfg.agent_id_file, agent_id)) {
                    cycle_ok = false;
                }
            }

            if (cycle_ok && !agent_id.empty()) {
                // 1. Beacon
                std::string beacon_url = server_url + "/api/agent/beacon/" + agent_id;
                HttpResponse br = http.post_json(beacon_url, "{}");
                if (br.http_code == 404) {
                    log::warn("worker_control", "beacon returned 404; clearing cached agent_id to re-register");
                    agent_id.clear();
                    cycle_ok = false;
                } else if (!br.ok) {
                    std::ostringstream oss;
                    oss << "beacon failed http=" << br.http_code
                        << " err=\"" << (br.error.empty() ? br.body : br.error) << "\"";
                    log::warn("worker_control", oss.str());
                    cycle_ok = false;
                } else {
                    std::ostringstream oss;
                    oss << "beacon ok http=" << br.http_code << " agent_id=" << agent_id;
                    log::info("worker_control", oss.str());

                    // Execute any legacy Command rows returned directly by /beacon.
                    try {
                        json bcmds = json::parse(br.body);
                        if (bcmds.is_array() && !bcmds.empty()) {
                            auto protected_pids = read_protected_pids(ipc, stop_flag);
                            for (const auto& cmd : bcmds) {
                                std::string cmd_str = cmd.value("command_string", "");
                                if (!cmd_str.empty()) {
                                    execute_control_command(cmd_str, protected_pids);
                                }
                            }
                        }
                    } catch (...) {
                    }
                }
            }

            if (cycle_ok && !agent_id.empty()) {
                // 2. Upload batched logs (latest PROCESS_SNAPSHOT + drained events)
                json batch = json::array();
                bool include_snap = (snap->sequence != 0 && snap->sequence != last_upload_seq);
                if (include_snap) {
                    batch.push_back(build_process_snapshot_log(*snap));
                }
                std::size_t event_count = pending_events.size();
                for (std::size_t i = 0; i < event_count; ++i) {
                    batch.push_back(build_event_log(pending_events[i]));
                }

                if (!batch.empty()) {
                    std::string upload_url = server_url + "/api/agent/upload/logs/" + agent_id;
                    HttpResponse ur = http.post_json(upload_url, batch.dump());
                    if (ur.ok) {
                        if (include_snap) {
                            last_upload_seq = snap->sequence;
                        }
                        for (std::size_t i = 0; i < event_count; ++i) {
                            pending_events.pop_front();
                        }
                        std::ostringstream oss;
                        oss << "uploaded " << batch.size() << " log(s) http=" << ur.http_code;
                        log::info("worker_control", oss.str());
                    } else {
                        std::ostringstream oss;
                        oss << "log upload failed http=" << ur.http_code
                            << " err=\"" << (ur.error.empty() ? ur.body : ur.error) << "\"";
                        log::warn("worker_control", oss.str());
                        cycle_ok = false;
                    }
                }
            }

            if (cycle_ok && !agent_id.empty()) {
                // 3. Poll and execute pending remote commands
                poll_and_execute_remote_commands(http, server_url, agent_id, ipc, stop_flag);
            }

            if (cycle_ok) {
                backoff_sec = 0;
                int interval_ms = sample_beacon_interval_ms(rng);
                next_sync = Clock::now() + std::chrono::milliseconds(interval_ms);
            } else {
                // Exponential backoff on network/server errors, capped below backend cutoff.
                backoff_sec = (backoff_sec == 0) ? 2 : std::min(backoff_sec * 2, kMaxBackoffSec);
                if (cfg.use_discovery && !cfg.discovery_secret.empty()) {
                    std::string discovered = discover_c2_server(cfg.discovery_secret, kDiscoveryPort, 1000);
                    if (!discovered.empty()) {
                        server_url = discovered;
                    }
                }
                next_sync = Clock::now() + std::chrono::seconds(backoff_sec);
            }
        }

        interruptible_sleep_ms(kDrainPollMs, stop_flag);
    }

    ipc.detach();
    log::info("worker_control", "exiting cleanly");
    return 0;
}

}  // namespace agentd
