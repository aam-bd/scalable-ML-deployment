#!/usr/bin/env bash
set -euo pipefail

PINNED_VERSION="v1.31.2+k3s1"
SERVER_URL="https://10.13.130.137:6443"
NODE_TOKEN="${1:?Error: K3s node token must be passed as argument 1}"
NODE_IP="${2:?Error: Node IP must be passed as argument 2}"
IFACE="ens18"

echo "=== Installing K3s Agent (${PINNED_VERSION}) on ${NODE_IP} ==="

curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${PINNED_VERSION}" \
  K3S_URL="${SERVER_URL}" \
  K3S_TOKEN="${NODE_TOKEN}" \
  sh -s - agent \
  --node-ip "${NODE_IP}" \
  --flannel-iface "${IFACE}"

echo "Waiting for k3s-agent service to be active..."
until systemctl is-active --quiet k3s-agent; do
  sleep 2
done

echo "K3s Agent on ${NODE_IP} installed and active."
