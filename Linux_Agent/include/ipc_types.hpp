#pragma once

#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace agentd {

// Distinct ftok() project identifiers for System V IPC resources.
constexpr int kShmProjId = 'S';
constexpr int kSemProjId = 'M';
constexpr int kMsgProjId = 'Q';

// Restrict IPC objects strictly to owner read/write.
constexpr int kIpcPerms = 0600;

// Default ftok() anchor path for unprivileged local development runs.
constexpr const char* kDefaultIpcKeyPath = "./.agentd.ipc";

// Default directory watched by worker_events via inotify.
constexpr const char* kDefaultWatchDir = "/tmp/agentd_watch";

// Default C2 backend URL and persisted agent ID path.
constexpr const char* kDefaultServerUrl   = "http://127.0.0.1:8000";
constexpr const char* kDefaultAgentIdFile = "./.agentd.id";

// Stage-3 UDP C2_AUTH discovery port.
constexpr int kDiscoveryPort = 9999;

// Number of worker slots tracked in SHM for self-protection guardrails.
constexpr std::size_t kWorkerCount = 3;

// Maximum number of process entries stored in SharedState.
constexpr std::size_t kMaxProcesses = 256;

// System V message type (must be > 0).
constexpr long kEventMsgType = 1;

// Event categories stored in EventMessage.
enum class EventCategory : std::uint32_t {
    kHeartbeat = 1,
    kFileEvent = 2,
    kUsbEvent  = 3,
    kSystem    = 4,
};

// Fixed-size POD entry representing a single /proc/<pid>/stat record.
struct ProcessEntry {
    std::int32_t  pid;
    std::int32_t  ppid;
    char          state;
    char          pad[3];
    std::int32_t  nice_val;
    std::uint64_t rss_kb;
    char          name[64];
};

static_assert(std::is_trivially_copyable_v<ProcessEntry>,
              "ProcessEntry must be trivially copyable for SysV SHM");

// Fixed-size POD telemetry snapshot stored inside Shared Memory.
struct TelemetrySnapshot {
    std::uint64_t sequence;
    std::int64_t  timestamp_sec;
    double        load_1m;
    double        load_5m;
    double        load_15m;
    std::uint64_t mem_total_kb;
    std::uint64_t mem_available_kb;
    std::uint64_t mem_free_kb;
    std::uint32_t running_tasks;
    std::uint32_t total_tasks;
    std::uint32_t process_count;
    std::uint32_t total_processes_seen;
    ProcessEntry  processes[kMaxProcesses];
};

static_assert(std::is_trivially_copyable_v<TelemetrySnapshot>,
              "TelemetrySnapshot must be trivially copyable for SysV SHM");

// Root layout mapped into System V Shared Memory.
struct SharedState {
    std::uint64_t     dropped_events;
    std::int32_t      worker_pids[kWorkerCount];
    std::int32_t      reserved;
    TelemetrySnapshot telemetry;
};

static_assert(std::is_trivially_copyable_v<SharedState>,
              "SharedState must be trivially copyable for SysV SHM");

// Compact POD System V Message Queue record.
// Note: kernel.msgmnb defaults to 16384 bytes on Ubuntu, so keeping this <= 512 bytes
// allows at least ~32 queued alerts before backpressure/drops engage.
struct EventMessage {
    long          mtype;
    std::uint32_t category;
    std::uint32_t severity;
    std::int64_t  timestamp_sec;
    std::uint64_t sequence;
    char          source[32];
    char          summary[256];
};

static_assert(std::is_trivially_copyable_v<EventMessage>,
              "EventMessage must be trivially copyable for SysV MQ");
static_assert(sizeof(EventMessage) <= 512,
              "EventMessage must remain compact (<= 512 bytes) for kernel.msgmnb=16384");

// Size passed to msgsnd()/msgrcv() excludes the leading `long mtype` field.
constexpr std::size_t kEventPayloadSize = sizeof(EventMessage) - sizeof(long);

}  // namespace agentd
