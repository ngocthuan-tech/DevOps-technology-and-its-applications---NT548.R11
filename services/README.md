# Mã nguồn ứng dụng

Ứng dụng của đồ án là **[Online Boutique](https://github.com/GoogleCloudPlatform/microservices-demo)** (Google), phiên bản **v0.10.7**, giấy phép **Apache License 2.0** (bản sao: `LICENSE-online-boutique`). Nhóm không tự phát triển ứng dụng; trọng tâm của đồ án là quy trình DevSecOps, GitOps và hạ tầng.

Online Boutique là cửa hàng trực tuyến gồm 11 microservice (Go, Python, Node.js, C#, Java) + Redis.

| Service | Ngôn ngữ | Cách triển khai |
|---|---|---|
| `frontend/` | Go | **Nhóm build từ mã nguồn** trong repo này → CI (test, quét bảo mật) → ECR `nt548/frontend` |
| `recommendationservice/` | Python | **Nhóm build từ mã nguồn** trong repo này → CI → ECR `nt548/recommendationservice` |
| 9 service còn lại + Redis | nhiều ngôn ngữ | Dùng image gốc đã ghim phiên bản v0.10.7 (khai báo trong repo `nt548-gitops`) |

Hai service được chọn để build vì: `frontend` là giao diện người dùng (thay đổi nhìn thấy ngay khi demo GitOps), `recommendationservice` là service Python (dễ demo quét lỗ hổng thư viện bằng Trivy). Mã nguồn hai service giữ nguyên như bản gốc, kể cả phần ghi bản quyền ở đầu mỗi file.

Thêm service khác vào pipeline: chép thư mục `src/<service>` từ repo gốc vào đây, thêm tên vào `matrix` trong `.github/workflows/ci.yml` và thêm repo ECR trong `infra/cloudformation/ecr.yaml`.
