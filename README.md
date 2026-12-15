# DevOps-technology-and-its-applications---NT548.R11

**Đồ án môn NT548.R11 – Công nghệ DevOps và Ứng dụng (UIT)**
Xây dựng quy trình DevSecOps tích hợp AI và phân phối tự động GitOps cho ứng dụng Microservices trên AWS EKS.

> 📌 **Thành viên nhóm đọc `docs/00-tong-quan.md` trước tiên.** Phần việc của từng người nằm trong `docs/team/`.

## Kiến trúc tổng quan

```
Dev push/PR ─► GitHub Actions: test → SonarCloud → build (multi-stage) → Trivy → AI (Gemini) → push ECR
                                                                                       │
                     repo nt548-gitops (image tag) ◄──────── cập nhật tag ─────────────┘
                              │ ArgoCD (pull, tự đồng bộ)
                              ▼
          Amazon EKS (3 node private subnet): Online Boutique (11 microservice + Redis)
                              │
                    Prometheus + Grafana giám sát
Hạ tầng: AWS CloudFormation (network / iam / eks / ecr) · Region ap-southeast-1
```

## Công nghệ

| Lớp | Công cụ |
|---|---|
| IaC | AWS CloudFormation (+ cfn-lint, Checkov) |
| CI | GitHub Actions, đăng nhập AWS bằng OIDC |
| Bảo mật | SonarCloud (SAST), Trivy (quét image) |
| AI | Google Gemini API: tổng hợp, xếp ưu tiên, đề xuất khắc phục |
| Registry | Amazon ECR |
| CD / GitOps | ArgoCD + Kustomize |
| Runtime | Amazon EKS |
| Giám sát | Prometheus + Grafana (kube-prometheus-stack) |

## Cấu trúc repo

```
services/            mã nguồn frontend (Go) + recommendationservice (Python) của Online Boutique
infra/cloudformation network.yaml, iam.yaml, eks.yaml, ecr.yaml
scripts/             deploy-infra.sh, destroy-infra.sh, bootstrap-argocd.sh
ai-analyzer/         thành phần AI phân tích kết quả bảo mật
.github/workflows/   ci.yml, iac-lint.yml
docs/                tổng quan, phân công, báo cáo, ảnh
```

## Ứng dụng: Online Boutique

Nhóm dùng **[Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo)** v0.10.7 của Google (Apache License 2.0): cửa hàng trực tuyến gồm 11 microservice + Redis. Trọng tâm đồ án là quy trình DevSecOps, GitOps và hạ tầng, không phải phát triển ứng dụng. Chi tiết: `services/README.md`.

| Thành phần | Cách triển khai |
|---|---|
| `frontend` (Go), `recommendationservice` (Python) | Build từ mã nguồn trong `services/` → test → (quét bảo mật) → ECR → GitOps |
| 9 service còn lại + Redis | Image gốc đã ghim phiên bản v0.10.7, khai báo trong repo `nt548-gitops` |
| Truy cập | Service `frontend-external` (LoadBalancer): `kubectl get svc frontend-external -n app` |

### Chạy test ở máy
```bash
cd services/frontend && go test ./...                                   # cần Go
cd services/recommendationservice && pip install -r requirements.txt && python -m compileall -q .
```

## Quy tắc làm việc
- Không push thẳng vào `main`. Làm trên nhánh `feat/<người>-<việc>` rồi mở Pull Request.
- Không commit `.env`, access key, kubeconfig, token.
- Chi tiết: `docs/00-tong-quan.md` mục 5.6.

## Thành viên

| Thành viên | Phần phụ trách |
|---|---|
| Nguyễn Ngọc Thuận | Hạ tầng (CloudFormation, EKS), CI, GitOps, tích hợp |
| TV1 | DevSecOps (SonarCloud, Trivy), ghép báo cáo |
| Trần Gia Bảo | AI Security Analyzer, slide |
| Đào Quốc Huy | Giám sát (Prometheus/Grafana), quét IaC, vận hành demo |

## License
MIT
