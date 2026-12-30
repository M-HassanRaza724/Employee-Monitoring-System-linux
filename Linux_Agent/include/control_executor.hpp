#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace agentd {

struct ControlResult {
    int         exit_code         = 0;
    std::string output;
    std::string error;
    int         execution_time_ms = 0;
    std::string cwd;
    bool        blocked           = false;
    std::string blocked_reason;
};

// Executes allowlisted control operations strictly via native POSIX syscalls:
//   kill <pid> [SIGTERM|SIGKILL] | kill -9 <pid>
//   pause <pid>                  (SIGSTOP)
//   resume <pid>                 (SIGCONT)
//   renice <pid> <val>           (setpriority)
//   chmod <octal> <path>         (chmod)
//   chown <uid>:<gid> <path>     (chown)
//   unlink <path>                (unlink)
// Enforces PID and canonicalized path guardrails and audit-logs every decision.
ControlResult execute_control_command(const std::string& command_string,
                                      const std::vector<std::int32_t>& protected_pids);

}  // namespace agentd
