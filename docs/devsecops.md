# DevSecOps: SonarCloud và Trivy

## Mục tiêu

Pipeline đặt hai cổng kiểm tra trước khi cập nhật ứng dụng lên EKS:

```text
test → SonarCloud scan + Quality Gate → build image → Trivy report + gate → push ECR → cập nhật GitOps
```

SonarCloud phân tích mã nguồn (SAST). Trivy quét các gói hệ điều hành và thư viện trong image đã build. AI nhận JSON báo cáo để tư vấn; AI không quyết định cho phép phát hành.

## SonarCloud

Job `sonar` chạy sau job `test` trên PR vào `main` và push vào `main`. Job tải coverage Go của `frontend`, chạy test và thu coverage cho `ai-analyzer` khi TV2 đã bổ sung requirements cùng tests, rồi chạy SonarCloud scan và chờ Quality Gate. Lịch sử Git đầy đủ được tải để Sonar phân biệt code mới.

Quality Gate fail sẽ làm job `sonar` fail. Vì `build-scan-push` phụ thuộc vào `sonar`, image sẽ không được build hoặc phát hành. Báo cáo issue, security hotspots và trạng thái Quality Gate được xuất thành JSON để TV2 dùng.

Sonar quét `services/` và `ai-analyzer/`; loại trừ mã protobuf sinh tự động, static assets, mẫu JSON và test khỏi source. Coverage của mã Go/Python được nhận từ file XML/profile đặt tại thư mục gốc.

## Trivy

Trong mỗi nhánh của matrix `build-scan-push`, Trivy chạy sau khi build image và trước khi xác thực AWS hoặc push. Nó quét chính image local vừa build, sau đó bước push dùng lại image đó.

Action tạo JSON đầy đủ cho mọi mức độ, gồm cả CVE chưa có bản vá, tại `reports/trivy-<service>.json`. Cổng chặn chỉ fail với CVE `HIGH` hoặc `CRITICAL` đã có bản vá (`ignore-unfixed: true`). JSON được upload trong bước `if: always()` để vẫn có thể phân tích khi gate fail.

File `.trivyignore` không bỏ qua CVE nào mặc định. Nếu nhóm duyệt ngoại lệ, thêm CVE ID cùng chú thích lý do, người duyệt và ngày.

Các ngoại lệ chỉ áp dụng ở cổng chặn. JSON cho AI vẫn chứa cả CVE trong danh sách ngoại lệ. Nếu Trivy không tải được cơ sở dữ liệu hoặc không quét được image, job vẫn fail; lỗi vận hành không được xem như quét thành công.

## Báo cáo và cấu hình GitHub

Artifacts được tạo:

- `report-sonar`: `sonar-issues.json`, `sonar-hotspots.json`, `sonar-qualitygate.json`.
- `report-trivy-frontend`: `trivy-frontend.json`.
- `report-trivy-recommendationservice`: `trivy-recommendationservice.json`.

Nếu không gọi được API SonarCloud, bước xuất báo cáo ghi cảnh báo và để thiếu file tương ứng, theo hợp đồng với TV2. Không tạo JSON giả báo không có issue. Quality Gate và lỗi cấu hình vẫn làm job `sonar` fail.

Cần cấu hình trong **Settings → Secrets and variables → Actions** của repo:

- Secret `SONAR_TOKEN`.
- Variables `SONAR_ORGANIZATION` và `SONAR_PROJECT_KEY`.

Trong SonarCloud, tắt Automatic Analysis để chỉ dùng phân tích do CI khởi chạy. Không đặt token hoặc giá trị nhạy cảm vào file trong repo.

## Xử lý kết quả

- **Sonar issue:** xem rule, vị trí và đường dẫn sửa. Không sửa mã nguồn upstream tùy tiện; ghi nhận vấn đề nếu nằm trong code Online Boutique gốc.
- **Security hotspot:** review trong SonarCloud và đánh dấu an toàn hoặc sửa theo ngữ cảnh.
- **Trivy CVE có bản vá:** nâng dependency hoặc cập nhật image nền; không thêm ngoại lệ chỉ để làm pipeline xanh.
- **False positive/ngoại lệ:** xác minh package, phiên bản và khả năng ảnh hưởng trước khi thêm vào `.trivyignore`; ghi lý do, người duyệt và ngày để có thể rà soát lại.

## Demo cổng Trivy

Trên nhánh demo riêng, thay một dependency bằng phiên bản có CVE `HIGH`/`CRITICAL` đã có bản vá. Xác nhận pipeline dừng ở `Trivy vulnerability gate` và không chạy bước push ECR. Sau đó khôi phục dependency an toàn, chạy lại pipeline và lưu ảnh minh chứng cho cả hai trạng thái.
