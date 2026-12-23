#!/usr/bin/env bash
# Raise CycloneDDS socket receive buffer ceiling when it is below 64 MiB.
# Never touches net.core.rmem_default. Restore with: scripts/host-setup.sh teardown
# Also installs RealSense udev rules. teardown does not remove them.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

TARGET_RMEM_MAX=67108864
BACKUP_FILE="${ROKEY_SYSCTL_BACKUP:-/var/tmp/rokey-sysctl-rmem_max.bak}"
UDEV_RULES_SRC="${ROKEY_UDEV_RULES_SRC:-${REPO_ROOT}/config/udev/99-rokey-realsense.rules}"
UDEV_RULES_DEST="${ROKEY_UDEV_RULES_DEST:-/etc/udev/rules.d/99-rokey-realsense.rules}"
UDEVADM="${ROKEY_UDEVADM:-udevadm}"

usage() {
  echo "Usage: $0 [setup|teardown]" >&2
}

read_rmem_max() {
  if [[ -n "${ROKEY_SYSCTL_FILE_RMEM_MAX:-}" ]]; then
    cat "${ROKEY_SYSCTL_FILE_RMEM_MAX}"
    return
  fi
  sysctl -n net.core.rmem_max
}

write_rmem_max() {
  local value="$1"
  if [[ -n "${ROKEY_SYSCTL_FILE_RMEM_MAX:-}" ]]; then
    printf '%s\n' "${value}" >"${ROKEY_SYSCTL_FILE_RMEM_MAX}"
    return
  fi
  if [[ -w /proc/sys/net/core/rmem_max ]]; then
    sysctl -w "net.core.rmem_max=${value}" >/dev/null
    return
  fi
  sudo sysctl -w "net.core.rmem_max=${value}" >/dev/null
}

require_uint() {
  local name="$1"
  local value="$2"
  if [[ ! "${value}" =~ ^[0-9]+$ ]]; then
    echo "${name} is not an unsigned integer: ${value}" >&2
    return 1
  fi
}

setup_sysctl() {
  local current
  current="$(read_rmem_max | tr -d '[:space:]')"
  require_uint "net.core.rmem_max" "${current}"
  if ((current >= TARGET_RMEM_MAX)); then
    echo "net.core.rmem_max=${current} already >= ${TARGET_RMEM_MAX}; leaving unchanged"
    echo "net.core.rmem_default was not modified"
    return 0
  fi
  if [[ ! -f "${BACKUP_FILE}" ]]; then
    mkdir -p "$(dirname "${BACKUP_FILE}")"
    printf '%s\n' "${current}" >"${BACKUP_FILE}"
    echo "backed up net.core.rmem_max=${current} to ${BACKUP_FILE}"
  fi
  write_rmem_max "${TARGET_RMEM_MAX}"
  echo "set net.core.rmem_max=${TARGET_RMEM_MAX} (was ${current})"
  echo "net.core.rmem_default was not modified"
}

install_udev_rules() {
  if [[ ! -f "${UDEV_RULES_SRC}" ]]; then
    echo "udev rules source not found: ${UDEV_RULES_SRC}" >&2
    exit 1
  fi
  install -D -m 0644 "${UDEV_RULES_SRC}" "${UDEV_RULES_DEST}"
  "${UDEVADM}" control --reload-rules
  "${UDEVADM}" trigger
  echo "installed RealSense udev rules to ${UDEV_RULES_DEST}"
}

setup() {
  setup_sysctl
  install_udev_rules
}

teardown() {
  if [[ ! -f "${BACKUP_FILE}" ]]; then
    echo "no backup at ${BACKUP_FILE}; nothing to restore"
    return 0
  fi
  local original
  original="$(tr -d '[:space:]' <"${BACKUP_FILE}")"
  require_uint "backup net.core.rmem_max" "${original}"
  write_rmem_max "${original}"
  rm -f "${BACKUP_FILE}"
  echo "restored net.core.rmem_max=${original}"
  echo "net.core.rmem_default was not modified"
}

case "${1:-setup}" in
  setup) setup ;;
  teardown) teardown ;;
  -h | --help)
    usage
    exit 0
    ;;
  *)
    usage
    exit 2
    ;;
esac
