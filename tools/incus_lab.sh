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

# P0.1/CBN-04: LAN/host isolation for the lab VM NIC. VM-02: two named, idempotent
# ACLs (no delete/recreate churn); Incus 6.0.5 device set/override handled by set_nic_acl.
# Ranges the VM must never reach: home LAN (RFC1918), the host incusbr0 gateway
# (RFC1918/link-local in every standard Incus setup), and cloud metadata.
BLOCKED_RANGES="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 fe80::/10 fc00::/7"

acl_rule() {  # acl_rule <acl> <action> <destination CIDR> — Incus 6.0 positional syntax
  incus network acl rule add "$1" egress "action=$2" "destination=$3" >/dev/null
}

# Documented Incus semantics (doc/howto/network_acls): rule list order is irrelevant —
# Incus auto-orders by action (drop > reject > allow), unmatched traffic is rejected by
# default, and host baseline services (bridge DHCP/DNS) precede ACL rules and cannot be
# blocked. Rejects therefore carve the blocked ranges out of the online allow-all. The
# live M2.1 probe remains the acceptance gate for host/LAN isolation.
acl_build_rules() {  # acl_build_rules <acl> <online|offline>
  local acl="$1" range
  if [[ "$2" == "offline" ]]; then
    acl_rule "$acl" drop 0.0.0.0/0
    acl_rule "$acl" drop ::/0
    return
  fi
  for range in $BLOCKED_RANGES; do
    acl_rule "$acl" reject "$range"
  done
  acl_rule "$acl" allow 0.0.0.0/0
  acl_rule "$acl" allow ::/0
}

ensure_acl() {  # ensure_acl <online|offline>: idempotent named-ACL create + rules
  local acl="agent-sandbox-$1"
  if ! incus network acl show "$acl" >/dev/null 2>&1; then
    incus network acl create "$acl" >/dev/null
    acl_build_rules "$acl" "$1"
  fi
}

set_nic_acl() {
  if incus config device list "$VM_NAME" | grep -qx 'eth0'; then
    incus config device set "$VM_NAME" eth0 "security.acls=$1" >/dev/null
  else
    incus config device override "$VM_NAME" eth0 "security.acls=$1" >/dev/null
  fi
}

cmd_set_net() {
  require_incus
  require_owned_vm
  ensure_acl "$1"
  set_nic_acl "agent-sandbox-$1"
  incus config set "$VM_NAME" user.agent_sandbox_net="$1"
  echo "Internet egress: ${1^^} (RFC1918/link-local/host remain blocked)."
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
  ensure_acl offline
  echo "Launching disposable KVM VM '$VM_NAME' ($image, ${cpus} vCPU, ${mem} RAM, ${disk} root)..."
  incus launch "$image" "$VM_NAME" --vm \
    -c "limits.cpu=${cpus}" \
    -c "limits.memory=${mem}" \
    -c "${MARKER_KEY}=${MARKER_VAL}" \
    -d "root,size=${disk}" \
    -d "eth0,security.acls=agent-sandbox-offline"

  echo "Waiting for incus-agent inside '$VM_NAME'..."
  for _ in $(seq 1 60); do
    if incus exec "$VM_NAME" -- true >/dev/null 2>&1; then
      echo "VM '$VM_NAME' is ready."
      incus config set "$VM_NAME" user.agent_sandbox_net=offline  # dark from packet 0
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
  online                              Allow public internet egress (host/LAN stays blocked)
  offline                             Drop all non-DHCP/DNS egress (dark harness runs)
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
  online)   shift; cmd_set_net online ;;
  offline)  shift; cmd_set_net offline ;;
  destroy)  shift; cmd_destroy "$@" ;;
  -h|--help|"") usage ;;
  *) die "unknown command: $1 (run with --help)" ;;
esac
