# Start local kind cluster with metrics-server and load image
$clusterName = "ml-prototype"
$clusters = & .venv\Scripts\kind.exe get clusters

if ($clusters -notcontains $clusterName) {
    Write-Host "Creating kind cluster '$clusterName'..."
    & .venv\Scripts\kind.exe create cluster --name $clusterName --config k8s/kind-config.yaml
} else {
    Write-Host "kind cluster '$clusterName' already exists."
}

Write-Host "Switching kubectl context to kind-$clusterName..."
kubectl config use-context "kind-$clusterName"

Write-Host "Installing metrics-server..."
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

Write-Host "Patching metrics-server with --kubelet-insecure-tls for kind..."
kubectl patch deployment metrics-server -n kube-system --type "json" -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

Write-Host "Loading classifier-serving:v1 into kind cluster..."
& .venv\Scripts\kind.exe load docker-image classifier-serving:v1 --name $clusterName

Write-Host "Kind cluster is ready!"
kubectl get nodes
