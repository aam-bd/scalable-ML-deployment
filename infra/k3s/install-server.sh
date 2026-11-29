#!/usr/bin/env bash
set -euo pipefail

PINNED_VERSION="v1.31.2+k3s1"
SERVER_IP="10.13.130.137"
IFACE="ens18"

echo "=== Installing K3s Server (${PINNED_VERSION}) on ${SERVER_IP} ==="

curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${PINNED_VERSION}" sh -s - server \
  --disable traefik \
  --node-ip "${SERVER_IP}" \
  --flannel-iface "${IFACE}" \
  --write-kubeconfig-mode 644

echo "Waiting for k3s server to be active..."
until systemctl is-active --quiet k3s; do
  sleep 2
done

echo "K3s Server installed and active."
sudo kubectl get nodes -o wide
