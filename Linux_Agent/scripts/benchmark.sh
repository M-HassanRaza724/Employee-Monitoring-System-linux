#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BIN="${AGENT_DIR}/bin/agentd"
WATCH_DIR="/tmp/agentd_watch"
KEY_PATH="/tmp/agentd_bench.ipc"
ID_FILE="/tmp/agentd_bench.id"
LOG_FILE="/tmp/agentd_bench.log"
DURATION_SEC=10

if [[ ! -x "${BIN}" ]]; then
    echo "Error: ${BIN} not found. Run 'make' in Linux_Agent/ first." >&2
    exit 1
fi

mkdir -p "${WATCH_DIR}"
rm -f "${KEY_PATH}" "${ID_FILE}" "${LOG_FILE}"

# Snapshot pre-existing IPC IDs so leak check isolates agentd objects only.
PRE_MQ="$(ipcs -q | awk 'NR>3 && NF>=2 {print $2}' | sort)"
PRE_SHM="$(ipcs -m | awk 'NR>3 && NF>=2 {print $2}' | sort)"
PRE_SEM="$(ipcs -s | awk 'NR>3 && NF>=2 {print $2}' | sort)"

BIN_SIZE="$(ls -lh "${BIN}" | awk '{print $5}')"
BIN_BYTES="$(stat -c %s "${BIN}")"

"${BIN}" --foreground \
    --ipc-key-path "${KEY_PATH}" \
    --agent-id-file "${ID_FILE}" \
    --watch-dir "${WATCH_DIR}" \
    --server-url "http://127.0.0.1:8000" > "${LOG_FILE}" 2>&1 &
SUP_PID=$!

cleanup() {
    if kill -0 "${SUP_PID}" 2>/dev/null; then
        kill -TERM "${SUP_PID}" 2>/dev/null || true
        wait "${SUP_PID}" 2>/dev/null || true
    fi
    rm -f "${KEY_PATH}" "${ID_FILE}" "${WATCH_DIR}/bench_probe.txt"
}
trap cleanup EXIT

# Wait for supervisor + all 3 workers to come up.
sleep 2

# Capture initial CPU jiffies (utime + stime from /proc/<pid>/stat).
CLK_TCK="$(getconf CLK_TCK)"
mapfile -t PIDS < <(printf "%s\n" "${SUP_PID}"; ps -o pid= --ppid "${SUP_PID}" | awk '{print $1}')

read_cpu_jiffies() {
    local pid="$1"
    awk '{print $14 + $15}' "/proc/${pid}/stat" 2>/dev/null || echo 0
}

declare -A CPU_T0
for p in "${PIDS[@]}"; do
    CPU_T0["$p"]="$(read_cpu_jiffies "$p")"
done

# Measure inotify create/delete detection-to-MQ-drain latency.
T_CREATE_MS="$(date +%s%3N)"
TEST_FILE="${WATCH_DIR}/bench_probe.txt"
touch "${TEST_FILE}"
rm -f "${TEST_FILE}"

LATENCY_MS="N/A"
for _ in $(seq 1 40); do
    if grep -q "IN_CREATE ${TEST_FILE}" "${LOG_FILE}"; then
        T_SEEN_MS="$(date +%s%3N)"
        LATENCY_MS="$((T_SEEN_MS - T_CREATE_MS))"
        break
    fi
    sleep 0.05
done

# Finish the ~10s observation window for idle CPU averaging.
sleep "$((DURATION_SEC - 2))"

# Collect per-process RSS, PSS (from /proc/<pid>/smaps_rollup), and idle CPU %.
TOTAL_RSS_KB=0
TOTAL_PSS_KB=0
TOTAL_CPU_PCT="0.00"
PROC_ROWS=""

for p in "${PIDS[@]}"; do
    ROLE="worker"
    if [[ "$p" == "${SUP_PID}" ]]; then
        ROLE="supervisor"
    fi
    RSS_KB="$(awk '/^VmRSS:/ {print $2}' "/proc/${p}/status" 2>/dev/null || echo 0)"
    PSS_KB="$(awk '/^Pss:/ {print $2}' "/proc/${p}/smaps_rollup" 2>/dev/null || echo 0)"
    if [[ -z "${PSS_KB}" ]]; then PSS_KB=0; fi

    T1="$(read_cpu_jiffies "$p")"
    T0="${CPU_T0[$p]}"
    DJ="$((T1 - T0))"
    CPU_PCT="$(awk -v dj="${DJ}" -v hz="${CLK_TCK}" -v dt="$((DURATION_SEC - 2))" 'BEGIN {printf "%.2f", (dj / (hz * dt)) * 100.0}')"

    TOTAL_RSS_KB="$((TOTAL_RSS_KB + RSS_KB))"
    TOTAL_PSS_KB="$((TOTAL_PSS_KB + PSS_KB))"
    TOTAL_CPU_PCT="$(awk -v a="${TOTAL_CPU_PCT}" -v b="${CPU_PCT}" 'BEGIN {printf "%.2f", a + b}')"

    PROC_ROWS+="| ${p} | ${ROLE} | ${RSS_KB} KB | ${PSS_KB} KB | ${CPU_PCT}% |\n"
done

SHM_NATTCH="$(ipcs -m | awk '$5 == 22632 {print $6; exit}')"
if [[ -z "${SHM_NATTCH}" ]]; then
    SHM_NATTCH="$(ipcs -m | awk 'NR>3 && $1 != "0x00000000" && NF>=6 {print $6; exit}')"
fi

# Clean shutdown + IPC leak check.
kill -TERM "${SUP_PID}"
wait "${SUP_PID}"
SUP_EXIT=$?

POST_MQ="$(ipcs -q | awk 'NR>3 && NF>=2 {print $2}' | sort)"
POST_SHM="$(ipcs -m | awk 'NR>3 && NF>=2 {print $2}' | sort)"
POST_SEM="$(ipcs -s | awk 'NR>3 && NF>=2 {print $2}' | sort)"

LEAK_MQ="$(comm -13 <(echo "${PRE_MQ}") <(echo "${POST_MQ}") | grep -c . || true)"
LEAK_SHM="$(comm -13 <(echo "${PRE_SHM}") <(echo "${POST_SHM}") | grep -c . || true)"
LEAK_SEM="$(comm -13 <(echo "${PRE_SEM}") <(echo "${POST_SEM}") | grep -c . || true)"
TOTAL_LEAKS="$((LEAK_MQ + LEAK_SHM + LEAK_SEM))"

cat <<EOF
## OmniGuard Linux \`agentd\` Benchmark Report

| Metric | Value |
|---|---|
| Binary Size (\`bin/agentd\`) | ${BIN_SIZE} (${BIN_BYTES} bytes) |
| Active Process Count | ${#PIDS[@]} (1 supervisor + 3 workers) |
| SHM Attachment Count (\`nattch\`) | ${SHM_NATTCH:-unknown} |
| Total RSS (sum across processes) | ${TOTAL_RSS_KB} KB |
| Total PSS (unique RAM, \`smaps_rollup\`) | ${TOTAL_PSS_KB} KB |
| Total Idle CPU (${DURATION_SEC}s window) | ${TOTAL_CPU_PCT}% |
| \`inotify\` Detect-to-Drain Latency | ${LATENCY_MS} ms |
| Supervisor Exit Code (\`SIGTERM\`) | ${SUP_EXIT} |
| Leaked SysV IPC Objects (MQ/SHM/SEM) | ${TOTAL_LEAKS} (${LEAK_MQ}/${LEAK_SHM}/${LEAK_SEM}) |

### Per-Process Breakdown

| PID | Role | RSS | PSS | Idle CPU |
|---|---|---|---|---|
$(printf "%b" "${PROC_ROWS}")
EOF

rm -f "${LOG_FILE}"
