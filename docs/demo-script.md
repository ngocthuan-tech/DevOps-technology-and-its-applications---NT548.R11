# Kịch bản Demo End-to-End (~10 phút) — Đồ án NT548

> **Ứng dụng:** Online Boutique v0.10.7 (11 microservice + Redis trên AWS EKS `nt548-eks`, 3 node `t3.medium` ở private subnet; cửa vào qua Service `frontend-external`).
> **Tổng thời lượng:** 10 phút · **Cả nhóm diễn tập trước trên phiên EKS chung.**

---

## 0. Chuẩn bị trước giờ trình bày (mở sẵn trước 10 phút)

### Các tab trình duyệt cần mở sẵn
1. **Tab 1 — Sơ đồ kiến trúc:** Mở 2 ảnh `docs/images/03-kien-truc-aws.png` và `docs/images/03-kien-truc-devsecops.png`.
2. **Tab 2 — AWS Console (`ap-southeast-1`):** CloudFormation → danh sách 4 stack (`nt548-network`, `nt548-iam`, `nt548-eks`, `nt548-ecr`).
3. **Tab 3 — GitHub `nt548-app`:**
   - Tab Actions của workflow `iac-lint` (lần chạy xanh gần nhất).
   - PR demo bị chặn (nhánh `demo/vulnerable` đã mở sẵn, thấy rõ Sonar/Trivy đỏ và comment báo cáo AI trên PR).
4. **Tab 4 — GitHub `nt548-gitops`:** Mở sẵn file `microservices/kustomization.yaml`.
5. **Tab 5 — ArgoCD UI:** Đã chạy `kubectl port-forward svc/argocd-server -n argocd 8080:443` → mở `https://localhost:8080`.
6. **Tab 6 — Online Boutique (Web App):** Mở URL LoadBalancer của Service `frontend-external` (lấy bằng `kubectl get svc frontend-external -n app`).
7. **Tab 7 — Grafana Dashboard:** Đã chạy `kubectl port-forward svc/kube-prometheus-stack-grafana -n monitoring 3000:80` → mở `http://localhost:3000`.

### Các cửa sổ Terminal cần mở sẵn
- **Terminal 1 (Thuận):** Đang ở repo `nt548-app` nhánh mới tạo để sửa `services/frontend/templates/header.html`, đã đăng nhập AWS/EKS (`kubectl get nodes` sẵn sàng).
- **Terminal 2 (TV3):** Đã cấu hình `kubectl` tới `nt548-eks`, sẵn sàng chạy lệnh xóa Pod và tạo tải.

---

## 1. Diễn biến chi tiết từng phút

### Phút 0–1: Kiến trúc tổng thể & luồng DevSecOps + GitOps *(TV2 trình bày)*
- **Màn hình:** Tab 1 (2 sơ đồ kiến trúc).
- **Nội dung nói nhanh:**
  - Hạ tầng AWS vùng Singapore (`ap-southeast-1`): VPC `10.0.0.0/16` trên 2 AZ, 3 node EKS ở private subnet (không có IP public), 1 NAT Gateway + S3 Gateway Endpoint, cửa vào duy nhất qua LoadBalancer `frontend-external`.
  - Luồng CI/CD: `test` → `sonar` (SAST) → `build-scan-push` (Trivy + push ECR bằng OIDC) → `ai-report` (Gemini tư vấn, không chặn pipeline) → `update-gitops` (ghi SHA vào `nt548-gitops`) → ArgoCD tự kéo về EKS (mô hình pull).

### Phút 1–2: Hạ tầng IaC (CloudFormation) & Quét IaC *(Thuận + TV3 trình bày)*
- **Màn hình:** Tab 2 (AWS CloudFormation) → Tab 3 (`iac-lint`).
- **Thao tác:**
  - Thuận chỉ 4 stack CloudFormation (`nt548-network`, `nt548-iam`, `nt548-eks`, `nt548-ecr`) đang ở trạng thái `CREATE_COMPLETE` và chạy nhanh trên Terminal 1:
    ```bash
    kubectl get nodes -o wide
    kubectl get pods -n app
    ```
    → Chứng minh 3 node `Ready` chỉ có Private IP và 12 Pod Online Boutique đang `Running`.
  - TV3 chiếu workflow `iac-lint` (cfn-lint + Checkov) chạy tự động khi sửa `infra/` để phát hiện lỗi cấu hình bảo mật IaC sớm.

### Phút 2–5: DevSecOps chặn PR lỗi & Báo cáo AI Security Analyzer *(TV1 + TV2 trình bày)*
- **Màn hình:** Tab 3 (PR nhánh `demo/vulnerable`).
- **Thao tác:**
  - **TV1:** Mở PR demo có thư viện/code chứa lỗ hổng `HIGH`/`CRITICAL` đã có bản vá. Chỉ rõ job `sonar` / `build-scan-push` (Trivy) báo **đỏ (FAIL)** và chặn không cho push ECR hay deploy.
  - **TV2:** Kéo xuống phần **PR Comment** và **GitHub Actions Step Summary** của job `ai-report`:
    - Nhấn mạnh job `ai-report` vẫn chạy thành công (`if: always()`, `continue-on-error: true`) ngay cả khi Sonar/Trivy fail.
    - Chỉ rõ Mục 1–3 (kết quả cổng chặn, thống kê, Top N) do **code tính**, Mục 4 do **Gemini (`gemini-3.5-flash-lite`)** giải thích tiếng Việt đúng CVE bị chặn và đề xuất đúng phiên bản vá.
    - Nhắc nhanh chế độ dự phòng `--no-llm`: nếu thiếu key hoặc hết quota vẫn ra báo cáo Mục 1–3 và exit code 0.

### Phút 5–8: Triển khai GitOps tự động lên Online Boutique *(Thuận trình bày)*
- **Màn hình:** Terminal 1 → GitHub Actions → Tab 4 (`nt548-gitops`) → Tab 5 (ArgoCD) → Tab 6 (Online Boutique).
- **Thao tác:**
  1. Sửa 1 dòng chữ dễ thấy trên thanh tiêu đề trong `services/frontend/templates/header.html` (ví dụ đổi tiêu đề banner sang `Online Boutique — NT548 Demo`).
  2. Commit, push và merge PR vào `main`:
     ```bash
     git add services/frontend/templates/header.html
     git commit -m "feat: update storefront banner for NT548 demo"
     git push
     ```
  3. Mở GitHub Actions: chỉ rõ các job chạy xanh: `test` → `sonar` → `build-scan-push` (đăng nhập AWS bằng OIDC, push image tag full commit SHA lên ECR) → `update-gitops`.
  4. Mở Tab 4 (`nt548-gitops/microservices/kustomization.yaml`): thấy commit tự động từ bot cập nhật `newTag` thành commit SHA mới (không dùng `latest`).
  5. Mở Tab 5 (ArgoCD UI): thấy Application `microservices` chuyển `OutOfSync` → `Syncing` → `Synced / Healthy`.
  6. Chạy kiểm chứng trên Terminal 1 và F5 Tab 6 (Online Boutique):
     ```bash
     kubectl get deploy frontend -n app -o wide
     ```
     → Image tag hiển thị đúng commit SHA mới và trang web Online Boutique đổi chữ ngay lập tức.

### Phút 8–10: Giám sát Prometheus/Grafana & Tự phục hồi Pod *(TV3 trình bày)*
- **Màn hình:** Tab 7 (Grafana) + Terminal 2.
- **Thao tác:**
  1. Giới thiệu dashboard Grafana theo dõi CPU, Memory, trạng thái Pod của namespace `app`.
  2. Xóa 1 Pod `frontend` trên Terminal 2 để chứng minh khả năng tự phục hồi (*self-healing*) của Kubernetes:
     ```bash
     kubectl get pods -n app -l app=frontend
     kubectl delete pod -n app -l app=frontend --wait=false
     kubectl get pods -n app -l app=frontend -w
     ```
     → Kubernetes tự tạo Pod mới lên `Running` trong vài giây.
  3. Tạo tải nhẹ vào `frontend-external` (hoặc dùng `loadgenerator` có sẵn của Online Boutique) và chỉ biểu đồ CPU/request trên Grafana tăng lên theo thời gian thực.

---

## 2. Phương án dự phòng khi gặp sự cố trong buổi chấm

| Tình huống sự cố | Phương án xử lý ngay lập tức |
|---|---|
| GitHub Actions chạy chậm hơn dự kiến (> 3 phút ở phút 5–8) | Không chờ đợi trong im lặng: chuyển sang trình bày **Phút 8–10 (Grafana)** trước, rồi quay lại F5 Online Boutique và ArgoCD khi CI vừa xong |
| Gemini API bị giới hạn quota (`429`) hoặc mất mạng lúc demo | Mở sẵn ảnh chụp PR Comment và Step Summary trong `docs/images/07-ai-*.png`; đồng thời nhấn mạnh đây chính là minh chứng thực tế cho cơ chế fallback của AI Analyzer |
| Mất kết nối AWS / EKS gặp sự cố | Chuyển ngay sang **video demo dự phòng end-to-end** (do TV3 quay trong phiên EKS chung ngày 30/11) và thuyết minh trực tiếp theo đúng kịch bản từng phút |
| Quên mở `port-forward` cho ArgoCD/Grafana | Chạy lại nhanh 2 lệnh dự phòng: `kubectl port-forward svc/argocd-server -n argocd 8080:443` và `kubectl port-forward svc/kube-prometheus-stack-grafana -n monitoring 3000:80` |
