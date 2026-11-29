# Delete local kind cluster
$clusterName = "ml-prototype"
Write-Host "Deleting kind cluster '$clusterName'..."
& .venv\Scripts\kind.exe delete cluster --name $clusterName
Write-Host "Kind cluster deleted."
