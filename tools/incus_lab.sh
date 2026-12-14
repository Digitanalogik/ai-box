#!/usr/bin/env bash
# Safe, strictly scoped Tier-3 disposable Incus KVM VM helper for M2 (runsc) & M4 (k3s+Cilium).
# Ownership guard: NEVER touches any Incus instance lacking user.agent_sandbox_lab=true.
set -euo pipefail

VM_NAME="agent-sandbox-lab"
MARKER_KEY="user.agent_sandbox_lab"
MARKER_VAL="true"

die() {
  echo "ERROR: $*" >&2
  exit 1
}

require_incus() {
  command -v incus >/dev/null 2>&1 || die "incus CLI not installed (see docs/testing.md)"
  incus info >/dev/null 2>&1 || die "cannot reach incus daemon (is your user in incus-admin?)"
}

vm_exists() {
  incus info "$VM_NAME" >/dev/null 2>&1
}

require_owned_vm() {
  vm_exists || die "VM '$VM_NAME' does not exist (run: bash tools/incus_lab.sh create)"
  local val
  val="$(incus config get "$VM_NAME" "$MARKER_KEY" 2>/dev/null || true)"
  [[ "$val" == "$MARKER_VAL" ]] || die "REFUSED: '$VM_NAME' is missing ownership marker $MARKER_KEY=$MARKER_VAL"
}

cmd_check() {
  echo "Host KVM device:"
  if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    ls -l /dev/kvm
  elif [[ -e /dev/kvm ]]; then
    ls -l /dev/kvm
    echo "WARN: /dev/kvm exists but current user lacks rw access (check kvm/incus-admin group)."
  else
    echo "MISSING: /dev/kvm not found"
  fi
  if command -v incus >/dev/null 2>&1; then
    echo "Incus client: $(incus version 2>/dev/null | head -n1 || echo installed)"
    if incus info >/dev/null 2>&1; then
      echo "Incus daemon: reachable"
      if vm_exists; then
        incus list "^${VM_NAME}$"
      else
        echo "Lab VM '$VM_NAME': not created yet"
      fi
    else
      echo "Incus daemon: NOT reachable (run 'incus admin init --minimal' and join incus-admin)"
    fi
  else
    echo "Incus client: NOT installed (sudo apt install -y incus incus-client qemu-system-x86)"
  fi
}

cmd_create() {
  local cpus="4" mem="4GiB" disk="20GiB" image="images:ubuntu/24.04"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --cpus) cpus="$2"; shift 2 ;;
      --mem) mem="$2"; shift 2 ;;
      --disk) disk="$2"; shift 2 ;;
      --image) image="$2"; shift 2 ;;
      *) die "unknown option: $1" ;;
    esac
  done
  require_incus
  [[ -e /dev/kvm ]] || die "/dev/kvm not present on host"
  if vm_exists; then
    die "VM '$VM_NAME' already exists; use 'status', 'shell', 'restore', or 'destroy'"
  fi
  echo "Launching disposable KVM VM '$VM_NAME' ($image, ${cpus} vCPU, ${mem} RAM, ${disk} root)..."
  incus launch "$image" "$VM_NAME" --vm \
    -c "limits.cpu=${cpus}" \
    -c "limits.memory=${mem}" \
    -c "${MARKER_KEY}=${MARKER_VAL}" \
    -d "root,size=${disk}"

  echo "Waiting for incus-agent inside '$VM_NAME'..."
  for _ in $(seq 1 60); do
    if incus exec "$VM_NAME" -- true >/dev/null 2>&1; then
      echo "VM '$VM_NAME' is ready."
      echo "Recommended next step: bash tools/incus_lab.sh snapshot clean-base"
      return 0
    fi
    sleep 2
  done
  die "timed out waiting for incus-agent in '$VM_NAME'"
}

cmd_snapshot() {
  local snap="${1:-}"
  [[ "$snap" =~ ^[a-zA-Z0-9._-]{1,64}$ ]] || die "usage: $0 snapshot <name>"
  require_incus
  require_owned_vm
  incus snapshot create "$VM_NAME" "$snap"
  echo "Created snapshot '$snap' on '$VM_NAME'."
}

cmd_restore() {
  local snap="${1:-}"
  [[ "$snap" =~ ^[a-zA-Z0-9._-]{1,64}$ ]] || die "usage: $0 restore <name>"
  require_incus
  require_owned_vm
  incus snapshot restore "$VM_NAME" "$snap"
  echo "Restored '$VM_NAME' to snapshot '$snap'."
}

cmd_shell() {
  require_incus
  require_owned_vm
  exec incus exec "$VM_NAME" -- bash -l
}

cmd_status() {
  require_incus
  require_owned_vm
  incus list "^${VM_NAME}$"
  echo "--- Snapshots ---"
  incus snapshot list "$VM_NAME"
}

cmd_destroy() {
  require_incus
  require_owned_vm
  echo "Stopping and deleting owned lab VM '$VM_NAME'..."
  incus delete --force "$VM_NAME"
  echo "Deleted '$VM_NAME'."
}

usage() {
  cat <<EOF
Usage: bash tools/incus_lab.sh <command> [args]

Commands:
  check                               Read-only check of /dev/kvm, Incus daemon, and lab VM
  create [--cpus 4] [--mem 4GiB]      Create disposable '$VM_NAME' KVM VM
  snapshot <name>                     Create a fast snapshot (e.g. clean-base)
  restore <name>                      Roll back '$VM_NAME' to a named snapshot
  shell                               Open a root shell inside '$VM_NAME'
  status                              Show '$VM_NAME' status and snapshots
  destroy                             Delete ONLY the marker-verified '$VM_NAME' VM
EOF
}

case "${1:-}" in
  check)    shift; cmd_check "$@" ;;
  create)   shift; cmd_create "$@" ;;
  snapshot) shift; cmd_snapshot "$@" ;;
  restore)  shift; cmd_restore "$@" ;;
  shell)    shift; cmd_shell "$@" ;;
  status)   shift; cmd_status "$@" ;;
  destroy)  shift; cmd_destroy "$@" ;;
  -h|--help|"") usage ;;
  *) die "unknown command: $1 (run with --help)" ;;
esac
