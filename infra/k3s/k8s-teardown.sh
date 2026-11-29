#!/usr/bin/env bash
set -euo pipefail

echo "=== Cleaning up Kubernetes resources for ML Deployment ==="
kubectl delete deployment -l app=classifier-serving --ignore-not-found=true
kubectl delete service -l app=classifier-serving --ignore-not-found=true
kubectl delete hpa -l app=classifier-serving --ignore-not-found=true
kubectl delete hpa classifier-hpa --ignore-not-found=true

echo "Waiting for pods to terminate..."
kubectl wait --for=delete pod -l app=classifier-serving --timeout=60s || true

echo "Cleanup complete. Nodes, K3s cluster, and private registry remain untouched."
