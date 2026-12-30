#include "ipc_manager.hpp"

#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sstream>
#include <sys/ipc.h>
#include <sys/msg.h>
#include <sys/sem.h>
#include <sys/shm.h>
#include <sys/stat.h>
#include <unistd.h>

#include "logger.hpp"

namespace agentd {

namespace {

// Linux requires user-space code to declare union semun for semctl().
union SemUnion {
    int              val;
    struct semid_ds* buf;
    unsigned short*  array;
};

std::string errno_str(const char* op) {
    std::ostringstream oss;
    oss << op << " failed: " << std::strerror(errno) << " (errno=" << errno << ")";
    return oss.str();
}

}  // namespace

IpcManager::~IpcManager() {
    if (is_owner_) {
        destroy();
    } else {
        detach();
    }
}

bool IpcManager::ensure_key_file(const std::string& key_path) {
    int fd = ::open(key_path.c_str(), O_CREAT | O_RDWR, 0600);
    if (fd < 0) {
        log::error("ipc", errno_str("open(ipc_key_path)"));
        return false;
    }
    ::close(fd);
    return true;
}

bool IpcManager::derive_keys(const std::string& key_path) {
    shm_key_ = ::ftok(key_path.c_str(), kShmProjId);
    if (shm_key_ == -1) {
        log::error("ipc", errno_str("ftok(SHM)"));
        return false;
    }
    sem_key_ = ::ftok(key_path.c_str(), kSemProjId);
    if (sem_key_ == -1) {
        log::error("ipc", errno_str("ftok(SEM)"));
        return false;
    }
    msg_key_ = ::ftok(key_path.c_str(), kMsgProjId);
    if (msg_key_ == -1) {
        log::error("ipc", errno_str("ftok(MQ)"));
        return false;
    }
    key_path_ = key_path;
    return true;
}

bool IpcManager::map_shm() {
    void* addr = ::shmat(shm_id_, nullptr, 0);
    if (addr == reinterpret_cast<void*>(-1)) {
        log::error("ipc", errno_str("shmat"));
        return false;
    }
    shared_ = static_cast<SharedState*>(addr);
    return true;
}

bool IpcManager::create(const std::string& key_path) {
    if (!ensure_key_file(key_path) || !derive_keys(key_path)) {
        return false;
    }

    // Create or recycle stale SHM segment.
    shm_id_ = ::shmget(shm_key_, sizeof(SharedState), IPC_CREAT | IPC_EXCL | kIpcPerms);
    if (shm_id_ == -1 && errno == EEXIST) {
        int stale = ::shmget(shm_key_, 0, 0);
        if (stale != -1) {
            ::shmctl(stale, IPC_RMID, nullptr);
        }
        shm_id_ = ::shmget(shm_key_, sizeof(SharedState), IPC_CREAT | IPC_EXCL | kIpcPerms);
    }
    if (shm_id_ == -1) {
        log::error("ipc", errno_str("shmget(create)"));
        return false;
    }

    // Create or recycle stale Semaphore array (1 binary mutex semaphore).
    sem_id_ = ::semget(sem_key_, 1, IPC_CREAT | IPC_EXCL | kIpcPerms);
    if (sem_id_ == -1 && errno == EEXIST) {
        int stale = ::semget(sem_key_, 1, 0);
        if (stale != -1) {
            ::semctl(stale, 0, IPC_RMID);
        }
        sem_id_ = ::semget(sem_key_, 1, IPC_CREAT | IPC_EXCL | kIpcPerms);
    }
    if (sem_id_ == -1) {
        log::error("ipc", errno_str("semget(create)"));
        is_owner_ = true;
        destroy();
        return false;
    }

    SemUnion arg {};
    arg.val = 1;
    if (::semctl(sem_id_, 0, SETVAL, arg) == -1) {
        log::error("ipc", errno_str("semctl(SETVAL)"));
        is_owner_ = true;
        destroy();
        return false;
    }

    // Create or recycle stale Message Queue.
    msg_id_ = ::msgget(msg_key_, IPC_CREAT | IPC_EXCL | kIpcPerms);
    if (msg_id_ == -1 && errno == EEXIST) {
        int stale = ::msgget(msg_key_, 0);
        if (stale != -1) {
            ::msgctl(stale, IPC_RMID, nullptr);
        }
        msg_id_ = ::msgget(msg_key_, IPC_CREAT | IPC_EXCL | kIpcPerms);
    }
    if (msg_id_ == -1) {
        log::error("ipc", errno_str("msgget(create)"));
        is_owner_ = true;
        destroy();
        return false;
    }

    if (!map_shm()) {
        is_owner_ = true;
        destroy();
        return false;
    }

    std::memset(shared_, 0, sizeof(SharedState));
    // Detach in supervisor after initialization so forked workers do not inherit
    // an extra SHM mapping (keeps ipcs -m nattch == 3, one per active worker).
    detach();
    is_owner_ = true;

    std::ostringstream oss;
    oss << "IPC created (key_path=" << key_path_
        << " shm_id=" << shm_id_
        << " sem_id=" << sem_id_
        << " msg_id=" << msg_id_
        << " shm_bytes=" << sizeof(SharedState)
        << " msg_bytes=" << sizeof(EventMessage) << ")";
    log::info("ipc", oss.str());
    return true;
}

bool IpcManager::attach(const std::string& key_path) {
    if (!derive_keys(key_path)) {
        return false;
    }

    shm_id_ = ::shmget(shm_key_, sizeof(SharedState), kIpcPerms);
    if (shm_id_ == -1) {
        log::error("ipc", errno_str("shmget(attach)"));
        return false;
    }

    sem_id_ = ::semget(sem_key_, 1, kIpcPerms);
    if (sem_id_ == -1) {
        log::error("ipc", errno_str("semget(attach)"));
        return false;
    }

    msg_id_ = ::msgget(msg_key_, kIpcPerms);
    if (msg_id_ == -1) {
        log::error("ipc", errno_str("msgget(attach)"));
        return false;
    }

    if (!map_shm()) {
        return false;
    }

    is_owner_ = false;
    return true;
}

void IpcManager::detach() {
    if (shared_ != nullptr) {
        if (::shmdt(shared_) == -1) {
            log::warn("ipc", errno_str("shmdt"));
        }
        shared_ = nullptr;
    }
}

void IpcManager::destroy() {
    detach();

    if (shm_id_ != -1) {
        if (::shmctl(shm_id_, IPC_RMID, nullptr) == -1 && errno != EINVAL && errno != EIDRM) {
            log::warn("ipc", errno_str("shmctl(IPC_RMID)"));
        }
        shm_id_ = -1;
    }

    if (sem_id_ != -1) {
        if (::semctl(sem_id_, 0, IPC_RMID) == -1 && errno != EINVAL && errno != EIDRM) {
            log::warn("ipc", errno_str("semctl(IPC_RMID)"));
        }
        sem_id_ = -1;
    }

    if (msg_id_ != -1) {
        if (::msgctl(msg_id_, IPC_RMID, nullptr) == -1 && errno != EINVAL && errno != EIDRM) {
            log::warn("ipc", errno_str("msgctl(IPC_RMID)"));
        }
        msg_id_ = -1;
    }

    is_owner_ = false;
}

bool IpcManager::lock_sem(const volatile sig_atomic_t& stop_flag) {
    struct sembuf op {};
    op.sem_num = 0;
    op.sem_op  = -1;
    op.sem_flg = SEM_UNDO;  // Kernel reverts lock if worker dies via SIGKILL.

    while (::semop(sem_id_, &op, 1) == -1) {
        if (errno == EINTR) {
            if (stop_flag) {
                return false;
            }
            continue;
        }
        log::error("ipc", errno_str("semop(lock)"));
        return false;
    }
    return true;
}

bool IpcManager::unlock_sem() {
    struct sembuf op {};
    op.sem_num = 0;
    op.sem_op  = 1;
    op.sem_flg = SEM_UNDO;

    while (::semop(sem_id_, &op, 1) == -1) {
        if (errno == EINTR) {
            continue;
        }
        log::error("ipc", errno_str("semop(unlock)"));
        return false;
    }
    return true;
}

bool IpcManager::write_telemetry(const TelemetrySnapshot& snapshot,
                                 const volatile sig_atomic_t& stop_flag) {
    if (shared_ == nullptr || !lock_sem(stop_flag)) {
        return false;
    }
    shared_->telemetry = snapshot;
    return unlock_sem();
}

bool IpcManager::read_telemetry(TelemetrySnapshot& out_snapshot,
                                std::uint64_t& out_dropped_events,
                                const volatile sig_atomic_t& stop_flag) {
    if (shared_ == nullptr || !lock_sem(stop_flag)) {
        return false;
    }
    out_snapshot       = shared_->telemetry;
    out_dropped_events = shared_->dropped_events;
    return unlock_sem();
}

bool IpcManager::increment_dropped_events(const volatile sig_atomic_t& stop_flag) {
    if (shared_ == nullptr || !lock_sem(stop_flag)) {
        return false;
    }
    ++shared_->dropped_events;
    return unlock_sem();
}

bool IpcManager::set_worker_pid(std::size_t slot,
                                std::int32_t pid,
                                const volatile sig_atomic_t& stop_flag) {
    if (shared_ == nullptr || slot >= kWorkerCount || !lock_sem(stop_flag)) {
        return false;
    }
    shared_->worker_pids[slot] = pid;
    return unlock_sem();
}

bool IpcManager::get_worker_pids(std::int32_t out_pids[kWorkerCount],
                                 const volatile sig_atomic_t& stop_flag) {
    if (shared_ == nullptr || !lock_sem(stop_flag)) {
        return false;
    }
    for (std::size_t i = 0; i < kWorkerCount; ++i) {
        out_pids[i] = shared_->worker_pids[i];
    }
    return unlock_sem();
}

IpcStatus IpcManager::send_event_nowait(const EventMessage& msg) {
    while (::msgsnd(msg_id_, &msg, kEventPayloadSize, IPC_NOWAIT) == -1) {
        if (errno == EINTR) {
            return IpcStatus::kInterrupted;
        }
        if (errno == EAGAIN) {
            return IpcStatus::kWouldBlock;
        }
        log::error("ipc", errno_str("msgsnd(IPC_NOWAIT)"));
        return IpcStatus::kError;
    }
    return IpcStatus::kOk;
}

IpcStatus IpcManager::recv_event_nowait(EventMessage& out_msg) {
    ssize_t rc = ::msgrcv(msg_id_, &out_msg, kEventPayloadSize, kEventMsgType, IPC_NOWAIT);
    if (rc == -1) {
        if (errno == EINTR) {
            return IpcStatus::kInterrupted;
        }
        if (errno == ENOMSG) {
            return IpcStatus::kWouldBlock;
        }
        log::error("ipc", errno_str("msgrcv(IPC_NOWAIT)"));
        return IpcStatus::kError;
    }
    return IpcStatus::kOk;
}

}  // namespace agentd
