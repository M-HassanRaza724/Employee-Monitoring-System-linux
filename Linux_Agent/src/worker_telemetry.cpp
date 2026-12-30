#include "workers.hpp"

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <dirent.h>
#include <fstream>
#include <memory>
#include <sstream>
#include <string>
#include <unistd.h>
#include <vector>

#include "ipc_manager.hpp"
#include "ipc_types.hpp"
#include "logger.hpp"

namespace agentd {

namespace {

void copy_cstr(char* dst, std::size_t dst_size, const std::string& src) {
    if (dst_size == 0) {
        return;
    }
    std::size_t len = std::min(src.size(), dst_size - 1);
    std::memcpy(dst, src.data(), len);
    dst[len] = '\0';
}

bool is_numeric_name(const char* name) {
    if (name == nullptr || name[0] == '\0') {
        return false;
    }
    for (const char* p = name; *p != '\0'; ++p) {
        if (!std::isdigit(static_cast<unsigned char>(*p))) {
            return false;
        }
    }
    return true;
}

bool read_loadavg(TelemetrySnapshot& snap) {
    std::ifstream file("/proc/loadavg");
    if (!file.is_open()) {
        return false;
    }

    std::string tasks_token;
    if (!(file >> snap.load_1m >> snap.load_5m >> snap.load_15m >> tasks_token)) {
        return false;
    }

    std::size_t slash = tasks_token.find('/');
    if (slash != std::string::npos) {
        snap.running_tasks = static_cast<std::uint32_t>(std::stoul(tasks_token.substr(0, slash)));
        snap.total_tasks   = static_cast<std::uint32_t>(std::stoul(tasks_token.substr(slash + 1)));
    }
    return true;
}

bool read_meminfo(TelemetrySnapshot& snap) {
    std::ifstream file("/proc/meminfo");
    if (!file.is_open()) {
        return false;
    }

    std::string key;
    std::uint64_t value = 0;
    std::string unit;

    while (file >> key >> value >> unit) {
        if (key == "MemTotal:") {
            snap.mem_total_kb = value;
        } else if (key == "MemAvailable:") {
            snap.mem_available_kb = value;
        } else if (key == "MemFree:") {
            snap.mem_free_kb = value;
        }
    }
    return snap.mem_total_kb > 0;
}

bool parse_proc_stat(const char* pid_str, std::uint64_t page_size_kb, ProcessEntry& out_entry) {
    std::string path = "/proc/";
    path += pid_str;
    path += "/stat";

    std::ifstream file(path);
    if (!file.is_open()) {
        // Ephemeral process exited before open (ENOENT/ESRCH).
        return false;
    }

    std::string line;
    if (!std::getline(file, line)) {
        return false;
    }

    // Process names in field 2 are wrapped in '(' and ')' and may contain spaces or ')'.
    // Locate the first '(' and the LAST ')' so parsing after comm is always aligned.
    std::size_t open_paren  = line.find('(');
    std::size_t close_paren = line.rfind(')');
    if (open_paren == std::string::npos || close_paren == std::string::npos ||
        close_paren <= open_paren || close_paren + 2 >= line.size()) {
        return false;
    }

    std::int32_t pid = 0;
    {
        std::istringstream pid_iss(line.substr(0, open_paren));
        if (!(pid_iss >> pid)) {
            return false;
        }
    }

    std::string name = line.substr(open_paren + 1, close_paren - open_paren - 1);

    std::istringstream rest(line.substr(close_paren + 2));
    char state = '?';
    std::int32_t ppid = 0;
    if (!(rest >> state >> ppid)) {
        return false;
    }

    // Skip fields 5..18 (14 fields): pgrp, session, tty_nr, tpgid, flags,
    // minflt, cminflt, majflt, cmajflt, utime, stime, cutime, cstime, priority.
    std::string skip;
    for (int i = 0; i < 14; ++i) {
        if (!(rest >> skip)) {
            return false;
        }
    }

    // Field 19: nice
    long nice_val = 0;
    if (!(rest >> nice_val)) {
        return false;
    }

    // Skip fields 20..23 (4 fields): num_threads, itrealvalue, starttime, vsize.
    for (int i = 0; i < 4; ++i) {
        if (!(rest >> skip)) {
            return false;
        }
    }

    // Field 24: rss (in pages)
    long rss_pages = 0;
    if (!(rest >> rss_pages)) {
        return false;
    }

    out_entry          = {};
    out_entry.pid      = pid;
    out_entry.ppid     = ppid;
    out_entry.state    = state;
    out_entry.nice_val = static_cast<std::int32_t>(nice_val);
    out_entry.rss_kb   = (rss_pages > 0)
                             ? static_cast<std::uint64_t>(rss_pages) * page_size_kb
                             : 0;
    copy_cstr(out_entry.name, sizeof(out_entry.name), name);
    return true;
}

void enumerate_processes(TelemetrySnapshot& snap, std::uint64_t page_size_kb) {
    DIR* dir = ::opendir("/proc");
    if (dir == nullptr) {
        log::warn("worker_telemetry",
                  std::string("opendir(/proc) failed: ") + std::strerror(errno));
        return;
    }

    std::vector<ProcessEntry> entries;
    entries.reserve(kMaxProcesses);

    struct dirent* ent = nullptr;
    while ((ent = ::readdir(dir)) != nullptr) {
        if (!is_numeric_name(ent->d_name)) {
            continue;
        }
        ProcessEntry pe {};
        if (parse_proc_stat(ent->d_name, page_size_kb, pe)) {
            entries.push_back(pe);
        }
    }
    ::closedir(dir);

    snap.total_processes_seen = static_cast<std::uint32_t>(entries.size());

    // Keep highest-RSS processes when total exceeds kMaxProcesses.
    std::sort(entries.begin(), entries.end(), [](const ProcessEntry& a, const ProcessEntry& b) {
        if (a.rss_kb != b.rss_kb) {
            return a.rss_kb > b.rss_kb;
        }
        return a.pid < b.pid;
    });

    std::size_t count = std::min(entries.size(), kMaxProcesses);
    for (std::size_t i = 0; i < count; ++i) {
        snap.processes[i] = entries[i];
    }
    snap.process_count = static_cast<std::uint32_t>(count);
}

}  // namespace

int run_telemetry_worker(const WorkerConfig& cfg,
                         const volatile sig_atomic_t& stop_flag) {
    IpcManager ipc;
    if (!ipc.attach(cfg.ipc_key_path)) {
        log::error("worker_telemetry", "failed to attach to IPC");
        return 1;
    }
    ipc.set_worker_pid(0, static_cast<std::int32_t>(::getpid()), stop_flag);

    long page_size = ::sysconf(_SC_PAGESIZE);
    std::uint64_t page_size_kb = (page_size > 1024) ? static_cast<std::uint64_t>(page_size / 1024) : 4;

    log::info("worker_telemetry", "started (/proc enumeration, interval=1000ms)");

    auto snap = std::make_unique<TelemetrySnapshot>();
    std::uint64_t seq = 0;

    while (!stop_flag) {
        std::memset(snap.get(), 0, sizeof(TelemetrySnapshot));
        snap->sequence      = ++seq;
        snap->timestamp_sec = static_cast<std::int64_t>(std::time(nullptr));

        if (!read_loadavg(*snap)) {
            log::warn("worker_telemetry", "failed to read /proc/loadavg");
        }
        if (!read_meminfo(*snap)) {
            log::warn("worker_telemetry", "failed to read /proc/meminfo");
        }
        enumerate_processes(*snap, page_size_kb);

        if (!ipc.write_telemetry(*snap, stop_flag) && !stop_flag) {
            log::warn("worker_telemetry", "failed to write telemetry snapshot to SHM");
        }

        interruptible_sleep_ms(1000, stop_flag);
    }

    ipc.detach();
    log::info("worker_telemetry", "exiting cleanly");
    return 0;
}

}  // namespace agentd
