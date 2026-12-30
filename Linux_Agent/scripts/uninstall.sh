#!/usr/bin/env bash
set -euo pipefail

BIN_DST="/usr/local/bin/agentd"
UNIT_DST="/etc/systemd/system/agentd.service"

if [[ "${EUID}" -ne 0 ]]; then
    echo "Error: Please run as root (e.g., sudo ${BASH_SOURCE[0]})." >&2
    exit 1
fi

if systemctl list-unit-files agentd.service >/dev/null 2>&1; then
    systemctl stop agentd.service 2>/dev/null || true
    systemctl disable agentd.service 2>/dev/null || true
fi

rm -f "${UNIT_DST}" "${BIN_DST}"
systemctl daemon-reload
systemctl reset-failed 2>/dev/null || true

echo "Removed ${UNIT_DST} and ${BIN_DST}."
echo "Note: /var/lib/agentd (persisted agent_id) was preserved. Remove manually if desired."
