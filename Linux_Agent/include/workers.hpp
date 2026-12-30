#pragma once

#include <csignal>
#include <string>

namespace agentd {

// Runtime configuration passed to each worker process.
struct WorkerConfig {
    std::string ipc_key_path;
    std::string watch_dir;
};

// Helper for EINTR-safe sleep that aborts promptly when stop_flag is set.
void interruptible_sleep_ms(int milliseconds, const volatile sig_atomic_t& stop_flag);

// Worker 1: reads /proc/loadavg, /proc/meminfo, and /proc/<pid>/stat into SHM.
int run_telemetry_worker(const WorkerConfig& cfg, const volatile sig_atomic_t& stop_flag);

// Worker 2: epoll loop over inotify and AF_NETLINK uevents, pushing via IPC_NOWAIT.
int run_events_worker(const WorkerConfig& cfg, const volatile sig_atomic_t& stop_flag);

// Worker 3: reads SHM snapshots and drains MQ alerts, logging them cleanly.
int run_control_worker(const WorkerConfig& cfg, const volatile sig_atomic_t& stop_flag);

}  // namespace agentd
