#!/usr/bin/env bash
# Cài ArgoCD lên cluster và trỏ ArgoCD vào repo nt548-gitops (chạy SAU deploy-infra.sh).
# Đây là lần DUY NHẤT con người "apply" vào cluster; từ đây mọi thay đổi đi qua Git.
#   ./scripts/bootstrap-argocd.sh
set -euo pipefail

ARGOCD_VERSION="${ARGOCD_VERSION:-v3.6.3}"   # ghim phiên bản, không dùng "stable"
GITOPS_REPO_URL="https://github.com/ngocthuan-tech/nt548-gitops.git"
ROOT_APP_URL="https://raw.githubusercontent.com/ngocthuan-tech/nt548-gitops/main/apps/root.yaml"

echo "==> Cluster hiện tại: $(kubectl config current-context)"
kubectl get nodes

# ---------- 1. Cài ArgoCD ----------
echo "==> Cài ArgoCD $ARGOCD_VERSION vào namespace argocd"
kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
# --server-side: CRD của ArgoCD lớn, apply kiểu thường dễ lỗi "annotations too long"
kubectl apply -n argocd --server-side --force-conflicts \
  -f "https://raw.githubusercontent.com/argoproj/argo-cd/${ARGOCD_VERSION}/manifests/install.yaml"

echo "==> Chờ ArgoCD sẵn sàng (~2–3 phút)"
kubectl wait -n argocd --for=condition=Available deployment --all --timeout=600s

# ---------- 2. Chuẩn bị cho phần Monitoring của TV3 ----------
# Mật khẩu Grafana KHÔNG nằm trong Git → tạo Secret bằng lệnh
kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
if ! kubectl get secret grafana-admin -n monitoring >/dev/null 2>&1; then
  GRAFANA_PASS="$(openssl rand -base64 18)"
  kubectl create secret generic grafana-admin -n monitoring \
    --from-literal=admin-user=admin --from-literal=admin-password="$GRAFANA_PASS"
  echo "==> Mật khẩu Grafana (user admin): $GRAFANA_PASS   ← lưu lại, gửi riêng cho TV3"
fi

# ---------- 3. App-of-apps: ArgoCD tự đọc mọi Application trong repo gitops ----------
echo "==> Apply root application từ $GITOPS_REPO_URL"
kubectl apply -n argocd -f "$ROOT_APP_URL"

echo
echo "==> Xong. Xem trạng thái:"
echo "    kubectl get applications -n argocd"
echo "    kubectl get pods -n app"
echo
echo "==> Mở giao diện ArgoCD:"
echo "    kubectl port-forward svc/argocd-server -n argocd 8443:443   → https://localhost:8443"
echo -n "    user: admin | mật khẩu: "
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
echo
echo "==> Địa chỉ app (Load Balancer, chờ 2–3 phút sau khi Pod chạy):"
echo "    kubectl get svc frontend-external -n app"
