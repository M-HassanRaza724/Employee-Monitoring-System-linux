#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BIN_SRC="${AGENT_DIR}/bin/agentd"
UNIT_SRC="${AGENT_DIR}/config/agentd.service"
BIN_DST="/usr/local/bin/agentd"
UNIT_DST="/etc/systemd/system/agentd.service"

if [[ ! -x "${BIN_SRC}" ]]; then
    echo "Error: ${BIN_SRC} not found or not executable. Run 'make' inside Linux_Agent/ first." >&2
    exit 1
fi

if [[ ! -f "${UNIT_SRC}" ]]; then
    echo "Error: ${UNIT_SRC} not found." >&2
    exit 1
fi

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: Please run as root (e.g., sudo ${BASH_SOURCE[0]})." >&2
    exit 1
fi

install -m 0755 "${BIN_SRC}" "${BIN_DST}"
install -m 0644 "${UNIT_SRC}" "${UNIT_DST}"
systemctl daemon-reload
systemctl enable agentd.service

echo "Installed ${BIN_DST} and ${UNIT_DST}."
echo "Start now with: sudo systemctl start agentd.service"
echo "Inspect logs with: sudo journalctl -u agentd.service -f"
