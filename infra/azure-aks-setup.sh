#!/usr/bin/env bash
# =============================================================================
# ChainVault FinOps — Azure Kubernetes Service (AKS) Infrastructure as Code
# Follows CSC418 Chapter 6.5 (Deploying to AKS) + Helm Monitoring Stack
#
# Usage:
#   export DOCKER_USER="yourdockerhubuser"
#   bash infra/azure-aks-setup.sh
# =============================================================================
set -euo pipefail

RESOURCE_GROUP="${RESOURCE_GROUP:-csc418-chainvault-rg}"
LOCATION="${LOCATION:-eastasia}"
AKS_NAME="${AKS_NAME:-csc418-chainvault-aks}"
NODE_COUNT="${NODE_COUNT:-2}"
DOCKER_USER="${DOCKER_USER:?Please set DOCKER_USER (your Docker Hub username)}"

echo "==> 1. Creating Azure Resource Group: ${RESOURCE_GROUP} (${LOCATION})"
az group create --name "${RESOURCE_GROUP}" --location "${LOCATION}"

echo "==> 2. Creating AKS Cluster: ${AKS_NAME} (${NODE_COUNT} nodes)"
az aks create \
  --resource-group "${RESOURCE_GROUP}" \
  --name "${AKS_NAME}" \
  --node-count "${NODE_COUNT}" \
  --node-vm-size Standard_B2s \
  --generate-ssh-keys

echo "==> 3. Configuring kubectl context"
az aks get-credentials --resource-group "${RESOURCE_GROUP}" --name "${AKS_NAME}" --overwrite-existing
kubectl get nodes

echo "==> 4. Applying Namespace and ConfigMap"
kubectl apply -f k8s/00-namespace.yaml
kubectl apply -f k8s/01-configmap.yaml

echo "==> 5. Creating Kubernetes Secrets (generated securely, never stored in Git)"
kubectl create secret generic chainvault-secrets \
  --namespace chainvault \
  --from-literal=CV_SECRET_KEY="$(openssl rand -hex 32)" \
  --from-literal=WITNESS_SECRET="$(openssl rand -hex 32)" \
  --from-literal=CV_WITNESS_WRITE_TOKEN="$(openssl rand -hex 16)" \
  --from-literal=CV_WITNESS_READ_TOKEN="$(openssl rand -hex 16)" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "==> 6. Deploying MongoDB (StatefulSet + PVC), Witness, Web (3 replicas), and HPA"
kubectl apply -f k8s/03-mongodb.yaml
sed "s|<DOCKER_USER>|${DOCKER_USER}|g" k8s/04-witness.yaml | kubectl apply -f -
sed "s|<DOCKER_USER>|${DOCKER_USER}|g" k8s/05-web.yaml     | kubectl apply -f -
kubectl apply -f k8s/06-hpa.yaml

echo "==> 7. Installing Prometheus + Grafana via Helm (Recommended Monitoring)"
if command -v helm >/dev/null 2>&1; then
  helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
  helm repo update
  helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
    --namespace monitoring --create-namespace
else
  echo "Helm not installed locally; skip or install Helm from https://helm.sh"
fi

echo "==> 8. Waiting for pods & external LoadBalancer IP"
kubectl get pods -n chainvault
kubectl get svc chainvault-web-svc -n chainvault

echo ""
echo "REMINDER: Delete the resource group after your demo to stop Azure charges:"
echo "  az group delete --name ${RESOURCE_GROUP} --yes --no-wait"
