# PowerShell script to clean up Kubernetes project resources
Write-Host "=== Cleaning up Kubernetes resources for ML Deployment ==="
if ($env:KUBECONFIG -eq $null -or $env:KUBECONFIG -eq "") {
    $env:KUBECONFIG = "$env:USERPROFILE\.kube\config-k3s"
}

kubectl delete deployment -l app=classifier-serving --ignore-not-found=true
kubectl delete service -l app=classifier-serving --ignore-not-found=true
kubectl delete hpa -l app=classifier-serving --ignore-not-found=true
kubectl delete hpa classifier-hpa --ignore-not-found=true

Write-Host "Waiting for pods to terminate..."
kubectl wait --for=delete pod -l app=classifier-serving --timeout=60s

Write-Host "Cleanup complete. Nodes, K3s cluster, and private registry remain untouched."
