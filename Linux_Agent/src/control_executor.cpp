#include "control_executor.hpp"

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <chrono>
#include <csignal>
#include <cstdlib>
#include <cstring>
#include <limits.h>
#include <sstream>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

#include "logger.hpp"

namespace agentd {

namespace {

std::string to_lower(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
    });
    return s;
}

std::string current_cwd() {
    char buf[PATH_MAX];
    if (::getcwd(buf, sizeof(buf)) == nullptr) {
        return "/";
    }
    return std::string(buf);
}

std::vector<std::string> split_tokens(const std::string& cmd) {
    std::istringstream iss(cmd);
    std::vector<std::string> tokens;
    std::string tok;
    while (iss >> tok) {
        tokens.push_back(tok);
    }
    return tokens;
}

bool parse_int32(const std::string& s, std::int32_t& out) {
    if (s.empty()) return false;
    char* end = nullptr;
    errno = 0;
    long val = std::strtol(s.c_str(), &end, 10);
    if (errno != 0 || end == s.c_str() || *end != '\0') {
        return false;
    }
    out = static_cast<std::int32_t>(val);
    return true;
}

bool parse_octal_mode(const std::string& s, mode_t& out) {
    if (s.empty()) return false;
    for (char c : s) {
        if (c < '0' || c > '7') return false;
    }
    char* end = nullptr;
    errno = 0;
    unsigned long val = std::strtoul(s.c_str(), &end, 8);
    if (errno != 0 || end == s.c_str() || *end != '\0' || val > 07777UL) {
        return false;
    }
    out = static_cast<mode_t>(val);
    return true;
}

bool is_protected_pid(std::int32_t pid,
                      const std::vector<std::int32_t>& protected_pids,
                      std::string& reason) {
    if (pid <= 1) {
        reason = "Refused: PID <= 1 is protected system/init process";
        return true;
    }
    if (pid == static_cast<std::int32_t>(::getpid())) {
        reason = "Refused: cannot target own worker_control PID";
        return true;
    }
    if (pid == static_cast<std::int32_t>(::getppid())) {
        reason = "Refused: cannot target own supervisor PID";
        return true;
    }
    for (std::int32_t p : protected_pids) {
        if (p > 0 && pid == p) {
            reason = "Refused: cannot target own agentd worker PID";
            return true;
        }
    }
    return false;
}

bool canonicalize_and_check_path(const std::string& raw_path,
                                 std::string& out_resolved,
                                 bool& out_blocked,
                                 std::string& out_reason) {
    out_blocked = false;
    char resolved[PATH_MAX];
    if (::realpath(raw_path.c_str(), resolved) == nullptr) {
        out_reason = std::string("realpath(") + raw_path + ") failed: " + std::strerror(errno);
        return false;
    }
    out_resolved = resolved;

    static const char* kProtectedRoots[] = {
        "/etc", "/usr", "/boot", "/bin", "/sbin", "/lib", "/lib64", "/proc", "/sys",
    };

    if (out_resolved == "/") {
        out_blocked = true;
        out_reason  = "Refused: root directory '/' is protected";
        return false;
    }

    for (const char* root : kProtectedRoots) {
        std::string r(root);
        if (out_resolved == r || out_resolved.rfind(r + "/", 0) == 0) {
            out_blocked = true;
            out_reason  = "Refused: path '" + out_resolved + "' is under protected system root " + r;
            return false;
        }
    }

    return true;
}

ControlResult make_blocked(const std::string& cmd, const std::string& reason) {
    log::warn("control_exec", "BLOCKED cmd=\"" + cmd + "\" reason=\"" + reason + "\"");
    ControlResult r;
    r.exit_code      = -1;
    r.error          = reason;
    r.cwd            = current_cwd();
    r.blocked        = true;
    r.blocked_reason = reason;
    return r;
}

}  // namespace

ControlResult execute_control_command(const std::string& command_string,
                                      const std::vector<std::int32_t>& protected_pids) {
    auto start = std::chrono::steady_clock::now();
    auto finish = [&start](ControlResult r) {
        auto end = std::chrono::steady_clock::now();
        r.execution_time_ms = static_cast<int>(
            std::chrono::duration_cast<std::chrono::milliseconds>(end - start).count());
        if (r.cwd.empty()) {
            r.cwd = current_cwd();
        }
        return r;
    };

    auto tokens = split_tokens(command_string);
    if (tokens.empty()) {
        return finish(make_blocked(command_string, "Empty command string"));
    }

    std::string verb = to_lower(tokens[0]);
    ControlResult res;
    res.cwd = current_cwd();

    if (verb == "kill" || verb == "pause" || verb == "resume") {
        std::int32_t pid = -1;
        int sig = SIGTERM;
        const char* sig_name = "SIGTERM";

        if (verb == "pause") {
            if (tokens.size() != 2 || !parse_int32(tokens[1], pid)) {
                return finish(make_blocked(command_string, "Usage: pause <pid>"));
            }
            sig = SIGSTOP;
            sig_name = "SIGSTOP";
        } else if (verb == "resume") {
            if (tokens.size() != 2 || !parse_int32(tokens[1], pid)) {
                return finish(make_blocked(command_string, "Usage: resume <pid>"));
            }
            sig = SIGCONT;
            sig_name = "SIGCONT";
        } else {
            // kill <pid> [SIGTERM|SIGKILL] | kill -9 <pid> | kill -15 <pid>
            if (tokens.size() == 2) {
                if (!parse_int32(tokens[1], pid)) {
                    return finish(make_blocked(command_string, "Usage: kill <pid> [SIGTERM|SIGKILL]"));
                }
            } else if (tokens.size() == 3) {
                std::string t1 = to_lower(tokens[1]);
                if (t1 == "-9" || t1 == "-sigkill" || t1 == "-kill") {
                    sig = SIGKILL;
                    sig_name = "SIGKILL";
                    if (!parse_int32(tokens[2], pid)) {
                        return finish(make_blocked(command_string, "Invalid PID for kill"));
                    }
                } else if (t1 == "-15" || t1 == "-sigterm" || t1 == "-term") {
                    sig = SIGTERM;
                    sig_name = "SIGTERM";
                    if (!parse_int32(tokens[2], pid)) {
                        return finish(make_blocked(command_string, "Invalid PID for kill"));
                    }
                } else if (parse_int32(tokens[1], pid)) {
                    std::string sname = to_lower(tokens[2]);
                    if (sname == "sigkill" || sname == "kill" || sname == "9") {
                        sig = SIGKILL;
                        sig_name = "SIGKILL";
                    } else if (sname == "sigterm" || sname == "term" || sname == "15") {
                        sig = SIGTERM;
                        sig_name = "SIGTERM";
                    } else {
                        return finish(make_blocked(command_string, "Unsupported signal (use SIGTERM or SIGKILL)"));
                    }
                } else {
                    return finish(make_blocked(command_string, "Usage: kill <pid> [SIGTERM|SIGKILL]"));
                }
            } else {
                return finish(make_blocked(command_string, "Usage: kill <pid> [SIGTERM|SIGKILL]"));
            }
        }

        std::string reason;
        if (is_protected_pid(pid, protected_pids, reason)) {
            return finish(make_blocked(command_string, reason));
        }

        if (::kill(static_cast<pid_t>(pid), sig) == -1) {
            res.exit_code = 1;
            res.error = std::string("kill(") + std::to_string(pid) + ", " + sig_name +
                        ") failed: " + std::strerror(errno);
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        res.exit_code = 0;
        res.output = std::string("Sent ") + sig_name + " to PID " + std::to_string(pid);
        log::info("control_exec", "EXECUTED cmd=\"" + command_string + "\" result=\"" + res.output + "\"");
        return finish(res);
    }

    if (verb == "renice") {
        if (tokens.size() != 3) {
            return finish(make_blocked(command_string, "Usage: renice <pid> <nice_val>"));
        }
        std::int32_t pid = -1;
        std::int32_t nice_val = 0;
        if (!parse_int32(tokens[1], pid) || !parse_int32(tokens[2], nice_val)) {
            return finish(make_blocked(command_string, "Invalid integer argument for renice"));
        }
        if (nice_val < -20 || nice_val > 19) {
            return finish(make_blocked(command_string, "Refused: nice value must be in [-20, 19]"));
        }

        std::string reason;
        if (is_protected_pid(pid, protected_pids, reason)) {
            return finish(make_blocked(command_string, reason));
        }

        if (::setpriority(PRIO_PROCESS, static_cast<id_t>(pid), nice_val) == -1) {
            res.exit_code = 1;
            res.error = std::string("setpriority(") + std::to_string(pid) + ", " +
                        std::to_string(nice_val) + ") failed: " + std::strerror(errno);
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        res.exit_code = 0;
        res.output = "Set nice priority of PID " + std::to_string(pid) + " to " + std::to_string(nice_val);
        log::info("control_exec", "EXECUTED cmd=\"" + command_string + "\" result=\"" + res.output + "\"");
        return finish(res);
    }

    if (verb == "chmod") {
        if (tokens.size() != 3) {
            return finish(make_blocked(command_string, "Usage: chmod <octal> <path>"));
        }
        mode_t mode = 0;
        if (!parse_octal_mode(tokens[1], mode)) {
            return finish(make_blocked(command_string, "Invalid octal mode for chmod"));
        }

        std::string resolved;
        std::string reason;
        bool blocked = false;
        if (!canonicalize_and_check_path(tokens[2], resolved, blocked, reason)) {
            if (blocked) {
                return finish(make_blocked(command_string, reason));
            }
            res.exit_code = 1;
            res.error = reason;
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        if (::chmod(resolved.c_str(), mode) == -1) {
            res.exit_code = 1;
            res.error = "chmod(" + resolved + ") failed: " + std::strerror(errno);
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        res.exit_code = 0;
        res.output = "Changed mode of " + resolved + " to " + tokens[1];
        log::info("control_exec", "EXECUTED cmd=\"" + command_string + "\" result=\"" + res.output + "\"");
        return finish(res);
    }

    if (verb == "chown") {
        if (tokens.size() != 3) {
            return finish(make_blocked(command_string, "Usage: chown <uid>:<gid> <path>"));
        }
        std::size_t colon = tokens[1].find(':');
        if (colon == std::string::npos) {
            return finish(make_blocked(command_string, "Usage: chown <uid>:<gid> <path>"));
        }
        std::int32_t uid = -1;
        std::int32_t gid = -1;
        if (!parse_int32(tokens[1].substr(0, colon), uid) ||
            !parse_int32(tokens[1].substr(colon + 1), gid) ||
            uid < 0 || gid < 0) {
            return finish(make_blocked(command_string, "Invalid numeric uid:gid for chown"));
        }

        std::string resolved;
        std::string reason;
        bool blocked = false;
        if (!canonicalize_and_check_path(tokens[2], resolved, blocked, reason)) {
            if (blocked) {
                return finish(make_blocked(command_string, reason));
            }
            res.exit_code = 1;
            res.error = reason;
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        if (::chown(resolved.c_str(), static_cast<uid_t>(uid), static_cast<gid_t>(gid)) == -1) {
            res.exit_code = 1;
            res.error = "chown(" + resolved + ") failed: " + std::strerror(errno);
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        res.exit_code = 0;
        res.output = "Changed owner of " + resolved + " to " + std::to_string(uid) + ":" + std::to_string(gid);
        log::info("control_exec", "EXECUTED cmd=\"" + command_string + "\" result=\"" + res.output + "\"");
        return finish(res);
    }

    if (verb == "unlink") {
        if (tokens.size() != 2) {
            return finish(make_blocked(command_string, "Usage: unlink <path>"));
        }

        std::string resolved;
        std::string reason;
        bool blocked = false;
        if (!canonicalize_and_check_path(tokens[1], resolved, blocked, reason)) {
            if (blocked) {
                return finish(make_blocked(command_string, reason));
            }
            res.exit_code = 1;
            res.error = reason;
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        if (::unlink(resolved.c_str()) == -1) {
            res.exit_code = 1;
            res.error = "unlink(" + resolved + ") failed: " + std::strerror(errno);
            log::warn("control_exec", "FAILED cmd=\"" + command_string + "\" err=\"" + res.error + "\"");
            return finish(res);
        }

        res.exit_code = 0;
        res.output = "Unlinked " + resolved;
        log::info("control_exec", "EXECUTED cmd=\"" + command_string + "\" result=\"" + res.output + "\"");
        return finish(res);
    }

    return finish(make_blocked(command_string,
                               "Unsupported command '" + verb + "' (native POSIX allowlist only)"));
}

}  // namespace agentd
