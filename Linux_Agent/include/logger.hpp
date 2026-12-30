#pragma once

#include <cstdio>
#include <ctime>
#include <string>
#include <unistd.h>

namespace agentd::log {

inline void emit(const char* level, const char* component, const std::string& message) {
    std::time_t now = std::time(nullptr);
    struct tm tm_buf {};
    localtime_r(&now, &tm_buf);

    char ts[32];
    std::strftime(ts, sizeof(ts), "%Y-%m-%d %H:%M:%S", &tm_buf);

    std::FILE* stream = (level[0] == 'E' || level[0] == 'W') ? stderr : stdout;
    std::fprintf(stream, "[%s] [%s] [%s pid=%ld] %s\n",
                 ts,
                 level,
                 component,
                 static_cast<long>(::getpid()),
                 message.c_str());
    std::fflush(stream);
}

inline void info(const char* component, const std::string& msg) { emit("INFO", component, msg); }
inline void warn(const char* component, const std::string& msg) { emit("WARN", component, msg); }
inline void error(const char* component, const std::string& msg) { emit("ERROR", component, msg); }

}  // namespace agentd::log
