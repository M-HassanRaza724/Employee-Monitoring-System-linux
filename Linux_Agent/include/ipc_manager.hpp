#pragma once

#include <csignal>
#include <cstdint>
#include <string>

#include "ipc_types.hpp"

namespace agentd {

// Status returned by non-blocking SysV MQ send/receive operations.
enum class IpcStatus {
    kOk,
    kWouldBlock,
    kInterrupted,
    kError,
};

// RAII wrapper for System V Shared Memory, Semaphore (mutex with SEM_UNDO),
// and Message Queue keyed via ftok().
class IpcManager {
public:
    IpcManager() = default;
    ~IpcManager();

    IpcManager(const IpcManager&) = delete;
    IpcManager& operator=(const IpcManager&) = delete;

    // Supervisor path: creates/ensures anchor file, derives ftok keys, creates IPC objects,
    // initializes semaphore to 1 and zeroes SHM.
    bool create(const std::string& key_path);

    // Worker path: derives ftok keys from existing anchor file and attaches to IPC objects.
    bool attach(const std::string& key_path);

    // Detaches SHM mapping (safe to call in workers and supervisor).
    void detach();

    // Supervisor-only cleanup: detaches SHM and calls IPC_RMID on SHM, SEM, and MQ.
    void destroy();

    // Writes telemetry snapshot into SHM under SEM_UNDO semaphore protection.
    bool write_telemetry(const TelemetrySnapshot& snapshot, const volatile sig_atomic_t& stop_flag);

    // Reads telemetry snapshot + dropped_events counter from SHM under SEM_UNDO protection.
    bool read_telemetry(TelemetrySnapshot& out_snapshot,
                        std::uint64_t& out_dropped_events,
                        const volatile sig_atomic_t& stop_flag);

    // Increments the dropped-event counter in SHM under SEM_UNDO protection.
    bool increment_dropped_events(const volatile sig_atomic_t& stop_flag);

    // Records a worker PID in SHM for self-protection guardrails.
    bool set_worker_pid(std::size_t slot, std::int32_t pid, const volatile sig_atomic_t& stop_flag);

    // Reads all registered worker PIDs from SHM.
    bool get_worker_pids(std::int32_t out_pids[kWorkerCount], const volatile sig_atomic_t& stop_flag);

    // Non-blocking enqueue (IPC_NOWAIT) into the System V Message Queue.
    IpcStatus send_event_nowait(const EventMessage& msg);

    // Non-blocking dequeue (IPC_NOWAIT) from the System V Message Queue.
    IpcStatus recv_event_nowait(EventMessage& out_msg);

    int shm_id() const { return shm_id_; }
    int sem_id() const { return sem_id_; }
    int msg_id() const { return msg_id_; }
    key_t shm_key() const { return shm_key_; }
    key_t sem_key() const { return sem_key_; }
    key_t msg_key() const { return msg_key_; }

private:
    bool ensure_key_file(const std::string& key_path);
    bool derive_keys(const std::string& key_path);
    bool map_shm();
    bool lock_sem(const volatile sig_atomic_t& stop_flag);
    bool unlock_sem();

    std::string key_path_;
    key_t       shm_key_ = -1;
    key_t       sem_key_ = -1;
    key_t       msg_key_ = -1;
    int         shm_id_  = -1;
    int         sem_id_  = -1;
    int         msg_id_  = -1;
    SharedState* shared_ = nullptr;
    bool        is_owner_ = false;
};

}  // namespace agentd
