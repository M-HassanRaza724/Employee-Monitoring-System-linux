#include "workers.hpp"

#include <array>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fcntl.h>
#include <limits.h>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>

#include "ipc_manager.hpp"
#include "ipc_types.hpp"
#include "logger.hpp"

namespace {

// Signal handlers may only modify volatile sig_atomic_t flags.
volatile sig_atomic_t g_stop_requested = 0;
volatile sig_atomic_t g_child_exited   = 0;

void handle_term_signal(int /*signum*/) {
    g_stop_requested = 1;
}

void handle_chld_signal(int /*signum*/) {
    g_child_exited = 1;
}

bool install_signal_handlers() {
    struct sigaction sa_term {};
    sa_term.sa_handler = handle_term_signal;
    sigemptyset(&sa_term.sa_mask);
    sa_term.sa_flags = 0;  // No SA_RESTART so blocking syscalls wake on shutdown.

    if (::sigaction(SIGINT, &sa_term, nullptr) == -1 ||
        ::sigaction(SIGTERM, &sa_term, nullptr) == -1) {
        return false;
    }

    struct sigaction sa_chld {};
    sa_chld.sa_handler = handle_chld_signal;
    sigemptyset(&sa_chld.sa_mask);
    sa_chld.sa_flags = SA_NOCLDSTOP;

    if (::sigaction(SIGCHLD, &sa_chld, nullptr) == -1) {
        return false;
    }

    return true;
}

using WorkerFn = int (*)(const agentd::WorkerConfig&, const volatile sig_atomic_t&);

struct WorkerSlot {
    const char* name;
    WorkerFn    entry;
    pid_t       pid               = -1;
    int         rapid_crashes     = 0;
    std::chrono::steady_clock::time_point window_start {};
    std::chrono::steady_clock::time_point next_respawn {};
    bool        respawn_disabled  = false;
};

constexpr int kMaxRapidCrashes      = 5;
constexpr int kCrashWindowSeconds   = 30;
constexpr int kShutdownGraceMs      = 3000;
constexpr int kSupervisorPollMs     = 200;

std::string resolve_key_path_before_chdir(const std::string& raw_path) {
    if (!raw_path.empty() && raw_path[0] == '/') {
        return raw_path;
    }
    char cwd[PATH_MAX];
    if (::getcwd(cwd, sizeof(cwd)) == nullptr) {
        return raw_path;
    }
    std::string combined = cwd;
    combined += '/';
    combined += raw_path;
    return combined;
}

bool daemonize() {
    pid_t pid = ::fork();
    if (pid < 0) {
        return false;
    }
    if (pid > 0) {
        _exit(0);  // Parent exits so child runs in background.
    }

    if (::setsid() == -1) {
        return false;
    }

    ::umask(0);

    if (::chdir("/") == -1) {
        return false;
    }

    int devnull = ::open("/dev/null", O_RDWR);
    if (devnull < 0) {
        return false;
    }
    ::dup2(devnull, STDIN_FILENO);
    ::dup2(devnull, STDOUT_FILENO);
    ::dup2(devnull, STDERR_FILENO);
    if (devnull > STDERR_FILENO) {
        ::close(devnull);
    }

    return true;
}

pid_t spawn_worker(const WorkerSlot& slot, const agentd::WorkerConfig& cfg) {
    pid_t pid = ::fork();
    if (pid < 0) {
        agentd::log::error("supervisor",
                           std::string("fork() failed for ") + slot.name + ": " + std::strerror(errno));
        return -1;
    }
    if (pid == 0) {
        // Child resets stop flag and ignores SIGCHLD.
        g_stop_requested = 0;
        g_child_exited   = 0;

        struct sigaction sa_dfl {};
        sa_dfl.sa_handler = SIG_DFL;
        sigemptyset(&sa_dfl.sa_mask);
        ::sigaction(SIGCHLD, &sa_dfl, nullptr);

        int rc = slot.entry(cfg, g_stop_requested);
        _exit(rc);
    }

    std::ostringstream oss;
    oss << "spawned " << slot.name << " pid=" << static_cast<long>(pid);
    agentd::log::info("supervisor", oss.str());
    return pid;
}

void print_usage(const char* prog) {
    std::fprintf(stderr,
                 "Usage: %s [--foreground | --daemon] [--ipc-key-path <path>] "
                 "[--watch-dir <path>] [--server-url <url>] [--agent-id-file <path>] "
                 "[--discover] [--discovery-key <secret>]\n",
                 prog);
}

void reap_exited_children(std::array<WorkerSlot, 3>& workers, bool shutting_down) {
    using Clock = std::chrono::steady_clock;

    int status = 0;
    while (true) {
        pid_t pid = ::waitpid(-1, &status, WNOHANG);
        if (pid == 0) {
            break;
        }
        if (pid == -1) {
            if (errno == EINTR) {
                continue;
            }
            if (errno == ECHILD) {
                break;
            }
            agentd::log::warn("supervisor",
                              std::string("waitpid() error: ") + std::strerror(errno));
            break;
        }

        for (auto& w : workers) {
            if (w.pid != pid) {
                continue;
            }
            w.pid = -1;

            std::ostringstream oss;
            oss << w.name << " exited (pid=" << static_cast<long>(pid);
            if (WIFEXITED(status)) {
                oss << ", code=" << WEXITSTATUS(status) << ")";
            } else if (WIFSIGNALED(status)) {
                oss << ", signal=" << WTERMSIG(status) << ")";
            } else {
                oss << ", status=" << status << ")";
            }

            if (shutting_down) {
                agentd::log::info("supervisor", oss.str());
                break;
            }

            auto now = Clock::now();
            if (w.window_start.time_since_epoch().count() == 0 ||
                std::chrono::duration_cast<std::chrono::seconds>(now - w.window_start).count() >
                    kCrashWindowSeconds) {
                w.window_start  = now;
                w.rapid_crashes = 1;
            } else {
                ++w.rapid_crashes;
            }

            if (w.rapid_crashes > kMaxRapidCrashes) {
                w.respawn_disabled = true;
                oss << " — rapid crash cap reached (" << kMaxRapidCrashes
                    << "/" << kCrashWindowSeconds << "s), respawn disabled";
                agentd::log::error("supervisor", oss.str());
                break;
            }

            // First crash respawns immediately; subsequent rapid crashes apply backoff.
            int backoff_ms = 0;
            if (w.rapid_crashes > 1) {
                int exp = w.rapid_crashes - 2;
                backoff_ms = 1000 << (exp > 3 ? 3 : exp);  // 1s, 2s, 4s, 8s cap
            }
            w.next_respawn = now + std::chrono::milliseconds(backoff_ms);
            oss << " — scheduling respawn (attempt=" << w.rapid_crashes
                << ", backoff_ms=" << backoff_ms << ")";
            agentd::log::warn("supervisor", oss.str());
            break;
        }
    }
}

void shutdown_workers(std::array<WorkerSlot, 3>& workers) {
    agentd::log::info("supervisor", "shutdown initiated: sending SIGTERM to workers");

    for (auto& w : workers) {
        if (w.pid > 0) {
            if (::kill(w.pid, SIGTERM) == -1 && errno != ESRCH) {
                agentd::log::warn("supervisor",
                                  std::string("kill(SIGTERM) failed for ") + w.name + ": " +
                                      std::strerror(errno));
            }
        }
    }

    auto deadline = std::chrono::steady_clock::now() +
                    std::chrono::milliseconds(kShutdownGraceMs);

    while (true) {
        reap_exited_children(workers, true);

        bool any_alive = false;
        for (const auto& w : workers) {
            if (w.pid > 0) {
                any_alive = true;
                break;
            }
        }
        if (!any_alive) {
            break;
        }

        if (std::chrono::steady_clock::now() >= deadline) {
            agentd::log::warn("supervisor", "grace period expired: escalating to SIGKILL");
            for (auto& w : workers) {
                if (w.pid > 0) {
                    ::kill(w.pid, SIGKILL);
                }
            }
            // Wait synchronously for killed workers to be reaped cleanly.
            for (auto& w : workers) {
                if (w.pid > 0) {
                    int status = 0;
                    while (::waitpid(w.pid, &status, 0) == -1 && errno == EINTR) {
                    }
                    w.pid = -1;
                }
            }
            break;
        }

        struct timespec ts {};
        ts.tv_sec  = 0;
        ts.tv_nsec = 50 * 1000 * 1000L;  // 50ms
        ::nanosleep(&ts, nullptr);
    }
}

}  // namespace

namespace agentd {

void interruptible_sleep_ms(int milliseconds, const volatile sig_atomic_t& stop_flag) {
    struct timespec req {};
    req.tv_sec  = milliseconds / 1000;
    req.tv_nsec = static_cast<long>(milliseconds % 1000) * 1000000L;

    struct timespec rem {};
    while (!stop_flag) {
        if (::nanosleep(&req, &rem) == 0) {
            break;
        }
        if (errno != EINTR) {
            break;
        }
        req = rem;
    }
}

}  // namespace agentd

int main(int argc, char* argv[]) {
    bool        run_as_daemon = false;
    agentd::WorkerConfig cfg {
        agentd::kDefaultIpcKeyPath,
        agentd::kDefaultWatchDir,
        agentd::kDefaultServerUrl,
        agentd::kDefaultAgentIdFile,
        "",
        false,
    };

    if (const char* env_key = std::getenv("AGENTD_DISCOVERY_KEY")) {
        cfg.discovery_secret = env_key;
    }

    for (int i = 1; i < argc; ++i) {
        if (std::strcmp(argv[i], "--foreground") == 0) {
            run_as_daemon = false;
        } else if (std::strcmp(argv[i], "--daemon") == 0) {
            run_as_daemon = true;
        } else if (std::strcmp(argv[i], "--ipc-key-path") == 0) {
            if (i + 1 >= argc) {
                print_usage(argv[0]);
                return 1;
            }
            cfg.ipc_key_path = argv[++i];
        } else if (std::strcmp(argv[i], "--watch-dir") == 0) {
            if (i + 1 >= argc) {
                print_usage(argv[0]);
                return 1;
            }
            cfg.watch_dir = argv[++i];
        } else if (std::strcmp(argv[i], "--server-url") == 0) {
            if (i + 1 >= argc) {
                print_usage(argv[0]);
                return 1;
            }
            cfg.server_url = argv[++i];
        } else if (std::strcmp(argv[i], "--agent-id-file") == 0) {
            if (i + 1 >= argc) {
                print_usage(argv[0]);
                return 1;
            }
            cfg.agent_id_file = argv[++i];
        } else if (std::strcmp(argv[i], "--discovery-key") == 0) {
            if (i + 1 >= argc) {
                print_usage(argv[0]);
                return 1;
            }
            cfg.discovery_secret = argv[++i];
        } else if (std::strcmp(argv[i], "--discover") == 0) {
            cfg.use_discovery = true;
        } else if (std::strcmp(argv[i], "--help") == 0 || std::strcmp(argv[i], "-h") == 0) {
            print_usage(argv[0]);
            return 0;
        } else {
            print_usage(argv[0]);
            return 1;
        }
    }

    if (run_as_daemon) {
        // Resolve relative paths before daemonize() calls chdir("/").
        cfg.ipc_key_path  = resolve_key_path_before_chdir(cfg.ipc_key_path);
        cfg.watch_dir     = resolve_key_path_before_chdir(cfg.watch_dir);
        cfg.agent_id_file = resolve_key_path_before_chdir(cfg.agent_id_file);
        if (!daemonize()) {
            agentd::log::error("supervisor",
                               std::string("daemonize() failed: ") + std::strerror(errno));
            return 1;
        }
    }

    if (!install_signal_handlers()) {
        agentd::log::error("supervisor",
                           std::string("sigaction() failed: ") + std::strerror(errno));
        return 1;
    }

    agentd::IpcManager ipc;
    if (!ipc.create(cfg.ipc_key_path)) {
        agentd::log::error("supervisor", "failed to initialize System V IPC");
        return 1;
    }

    std::array<WorkerSlot, 3> workers = {{
        {"worker_telemetry", agentd::run_telemetry_worker},
        {"worker_events",    agentd::run_events_worker},
        {"worker_control",   agentd::run_control_worker},
    }};

    agentd::log::info("supervisor", "starting worker group");
    for (auto& w : workers) {
        w.pid = spawn_worker(w, cfg);
    }

    while (!g_stop_requested) {
        if (g_child_exited) {
            g_child_exited = 0;
            reap_exited_children(workers, false);
        } else {
            // Also poll waitpid defensively in case a SIGCHLD coalesced.
            reap_exited_children(workers, false);
        }

        auto now = std::chrono::steady_clock::now();
        for (auto& w : workers) {
            if (w.pid == -1 && !w.respawn_disabled && now >= w.next_respawn && !g_stop_requested) {
                w.pid = spawn_worker(w, cfg);
            }
        }

        agentd::interruptible_sleep_ms(kSupervisorPollMs, g_stop_requested);
    }

    shutdown_workers(workers);
    ipc.destroy();
    agentd::log::info("supervisor", "clean shutdown complete (IPC removed)");
    return 0;
}
