#include "workers.hpp"

#include <algorithm>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <ctime>
#include <linux/netlink.h>
#include <sstream>
#include <string>
#include <sys/epoll.h>
#include <sys/inotify.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

#include "ipc_manager.hpp"
#include "ipc_types.hpp"
#include "logger.hpp"

namespace agentd {

namespace {

constexpr int kMaxEpollEvents   = 16;
constexpr int kEpollTimeoutMs   = 500;
constexpr std::uint32_t kInotifyMask =
    IN_CREATE | IN_DELETE | IN_MODIFY | IN_MOVED_TO | IN_MOVED_FROM;

void copy_cstr(char* dst, std::size_t dst_size, const std::string& src) {
    if (dst_size == 0) {
        return;
    }
    std::size_t len = std::min(src.size(), dst_size - 1);
    std::memcpy(dst, src.data(), len);
    dst[len] = '\0';
}

std::string format_inotify_mask(std::uint32_t mask) {
    std::string out;
    auto append = [&out](const char* name) {
        if (!out.empty()) {
            out += '|';
        }
        out += name;
    };

    if (mask & IN_CREATE)     append("IN_CREATE");
    if (mask & IN_DELETE)     append("IN_DELETE");
    if (mask & IN_MODIFY)     append("IN_MODIFY");
    if (mask & IN_MOVED_TO)   append("IN_MOVED_TO");
    if (mask & IN_MOVED_FROM) append("IN_MOVED_FROM");
    if (mask & IN_ISDIR)      append("IN_ISDIR");
    if (out.empty())          append("IN_UNKNOWN");
    return out;
}

void publish_event(IpcManager& ipc,
                   EventCategory category,
                   std::uint32_t severity,
                   const char* source,
                   const std::string& summary,
                   std::uint64_t& seq,
                   std::uint64_t& local_dropped,
                   const volatile sig_atomic_t& stop_flag) {
    EventMessage msg {};
    msg.mtype         = kEventMsgType;
    msg.category      = static_cast<std::uint32_t>(category);
    msg.severity      = severity;
    msg.timestamp_sec = static_cast<std::int64_t>(std::time(nullptr));
    msg.sequence      = ++seq;
    copy_cstr(msg.source, sizeof(msg.source), source);
    copy_cstr(msg.summary, sizeof(msg.summary), summary);

    IpcStatus st = ipc.send_event_nowait(msg);
    if (st == IpcStatus::kWouldBlock) {
        ++local_dropped;
        ipc.increment_dropped_events(stop_flag);
        std::ostringstream oss;
        oss << "MQ full (EAGAIN); dropped alert seq=" << msg.sequence
            << " local_dropped=" << local_dropped;
        log::warn("worker_events", oss.str());
    } else if (st == IpcStatus::kError) {
        log::warn("worker_events", "msgsnd error while publishing event");
    }
}

void drain_inotify(int inotify_fd,
                   const std::string& watch_dir,
                   IpcManager& ipc,
                   std::uint64_t& seq,
                   std::uint64_t& local_dropped,
                   const volatile sig_atomic_t& stop_flag) {
    alignas(struct inotify_event) char buf[4096];

    while (!stop_flag) {
        ssize_t n = ::read(inotify_fd, buf, sizeof(buf));
        if (n < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                break;
            }
            if (errno == EINTR) {
                continue;
            }
            log::warn("worker_events",
                      std::string("inotify read() error: ") + std::strerror(errno));
            break;
        }
        if (n == 0) {
            break;
        }

        const char* ptr = buf;
        const char* end = buf + n;
        while (ptr < end) {
            const auto* ev = reinterpret_cast<const struct inotify_event*>(ptr);
            std::string mask_str = format_inotify_mask(ev->mask);
            std::string full_path = watch_dir;
            if (ev->len > 0 && ev->name[0] != '\0') {
                if (!full_path.empty() && full_path.back() != '/') {
                    full_path += '/';
                }
                full_path += ev->name;
            }

            std::string summary = mask_str + " " + full_path;
            publish_event(ipc,
                          EventCategory::kFileEvent,
                          2,
                          "inotify",
                          summary,
                          seq,
                          local_dropped,
                          stop_flag);

            ptr += sizeof(struct inotify_event) + ev->len;
        }
    }
}

void drain_netlink(int nl_fd,
                   IpcManager& ipc,
                   std::uint64_t& seq,
                   std::uint64_t& local_dropped,
                   const volatile sig_atomic_t& stop_flag) {
    char buf[4096];

    while (!stop_flag) {
        ssize_t n = ::recv(nl_fd, buf, sizeof(buf) - 1, 0);
        if (n < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                break;
            }
            if (errno == EINTR) {
                continue;
            }
            log::warn("worker_events",
                      std::string("netlink recv() error: ") + std::strerror(errno));
            break;
        }
        if (n == 0) {
            break;
        }

        buf[n] = '\0';

        std::string action;
        std::string subsystem;
        std::string devname;
        std::string product;

        const char* ptr = buf;
        const char* end = buf + n;
        while (ptr < end) {
            std::string kv(ptr);
            if (kv.rfind("ACTION=", 0) == 0) {
                action = kv.substr(7);
            } else if (kv.rfind("SUBSYSTEM=", 0) == 0) {
                subsystem = kv.substr(10);
            } else if (kv.rfind("DEVNAME=", 0) == 0) {
                devname = kv.substr(8);
            } else if (kv.rfind("PRODUCT=", 0) == 0) {
                product = kv.substr(8);
            }
            ptr += kv.size() + 1;
        }

        if ((subsystem == "usb" || subsystem == "block") &&
            (action == "add" || action == "remove")) {
            std::string summary = "ACTION=" + action + " SUBSYSTEM=" + subsystem;
            if (!devname.empty()) {
                summary += " DEVNAME=" + devname;
            }
            if (!product.empty()) {
                summary += " PRODUCT=" + product;
            }
            publish_event(ipc,
                          EventCategory::kUsbEvent,
                          3,
                          "netlink",
                          summary,
                          seq,
                          local_dropped,
                          stop_flag);
        }
    }
}

bool ensure_watch_dir(const std::string& watch_dir) {
    if (::mkdir(watch_dir.c_str(), 0755) == -1 && errno != EEXIST) {
        log::error("worker_events",
                   "mkdir(" + watch_dir + ") failed: " + std::strerror(errno));
        return false;
    }
    return true;
}

int setup_netlink_socket() {
    int nl_fd = ::socket(AF_NETLINK,
                         SOCK_RAW | SOCK_NONBLOCK | SOCK_CLOEXEC,
                         NETLINK_KOBJECT_UEVENT);
    if (nl_fd < 0) {
        log::warn("worker_events",
                  std::string("AF_NETLINK socket unavailable: ") + std::strerror(errno));
        return -1;
    }

    struct sockaddr_nl addr {};
    addr.nl_family = AF_NETLINK;
    addr.nl_pid    = static_cast<std::uint32_t>(::getpid());
    addr.nl_groups = 1;  // Kernel uevent multicast group.

    if (::bind(nl_fd, reinterpret_cast<struct sockaddr*>(&addr), sizeof(addr)) == -1) {
        log::warn("worker_events",
                  std::string("AF_NETLINK bind failed: ") + std::strerror(errno));
        ::close(nl_fd);
        return -1;
    }

    return nl_fd;
}

}  // namespace

int run_events_worker(const WorkerConfig& cfg,
                      const volatile sig_atomic_t& stop_flag) {
    IpcManager ipc;
    if (!ipc.attach(cfg.ipc_key_path)) {
        log::error("worker_events", "failed to attach to IPC");
        return 1;
    }
    ipc.set_worker_pid(1, static_cast<std::int32_t>(::getpid()), stop_flag);

    if (!ensure_watch_dir(cfg.watch_dir)) {
        ipc.detach();
        return 1;
    }

    int epoll_fd = ::epoll_create1(EPOLL_CLOEXEC);
    if (epoll_fd < 0) {
        log::error("worker_events",
                   std::string("epoll_create1() failed: ") + std::strerror(errno));
        ipc.detach();
        return 1;
    }

    int inotify_fd = ::inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    if (inotify_fd < 0) {
        log::error("worker_events",
                   std::string("inotify_init1() failed: ") + std::strerror(errno));
        ::close(epoll_fd);
        ipc.detach();
        return 1;
    }

    int wd = ::inotify_add_watch(inotify_fd, cfg.watch_dir.c_str(), kInotifyMask);
    if (wd < 0) {
        log::error("worker_events",
                   "inotify_add_watch(" + cfg.watch_dir + ") failed: " + std::strerror(errno));
        ::close(inotify_fd);
        ::close(epoll_fd);
        ipc.detach();
        return 1;
    }

    struct epoll_event ev_inotify {};
    ev_inotify.events  = EPOLLIN;
    ev_inotify.data.fd = inotify_fd;
    if (::epoll_ctl(epoll_fd, EPOLL_CTL_ADD, inotify_fd, &ev_inotify) == -1) {
        log::error("worker_events",
                   std::string("epoll_ctl(inotify) failed: ") + std::strerror(errno));
        ::close(inotify_fd);
        ::close(epoll_fd);
        ipc.detach();
        return 1;
    }

    int nl_fd = setup_netlink_socket();
    if (nl_fd >= 0) {
        struct epoll_event ev_nl {};
        ev_nl.events  = EPOLLIN;
        ev_nl.data.fd = nl_fd;
        if (::epoll_ctl(epoll_fd, EPOLL_CTL_ADD, nl_fd, &ev_nl) == -1) {
            log::warn("worker_events",
                      std::string("epoll_ctl(netlink) failed: ") + std::strerror(errno));
            ::close(nl_fd);
            nl_fd = -1;
        }
    }

    {
        std::ostringstream oss;
        oss << "started (epoll watch_dir=" << cfg.watch_dir
            << " netlink=" << (nl_fd >= 0 ? "enabled" : "disabled")
            << " timeout_ms=" << kEpollTimeoutMs << ")";
        log::info("worker_events", oss.str());
    }

    struct epoll_event ready[kMaxEpollEvents];
    std::uint64_t seq           = 0;
    std::uint64_t local_dropped = 0;

    while (!stop_flag) {
        int nfds = ::epoll_wait(epoll_fd, ready, kMaxEpollEvents, kEpollTimeoutMs);
        if (nfds < 0) {
            if (errno == EINTR) {
                continue;
            }
            log::error("worker_events",
                       std::string("epoll_wait() failed: ") + std::strerror(errno));
            break;
        }

        for (int i = 0; i < nfds; ++i) {
            if (ready[i].data.fd == inotify_fd) {
                drain_inotify(inotify_fd, cfg.watch_dir, ipc, seq, local_dropped, stop_flag);
            } else if (nl_fd >= 0 && ready[i].data.fd == nl_fd) {
                drain_netlink(nl_fd, ipc, seq, local_dropped, stop_flag);
            }
        }
    }

    if (nl_fd >= 0) {
        ::close(nl_fd);
    }
    ::close(inotify_fd);
    ::close(epoll_fd);
    ipc.detach();
    log::info("worker_events", "exiting cleanly");
    return 0;
}

}  // namespace agentd
