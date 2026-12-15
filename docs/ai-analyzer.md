# Tài liệu kỹ thuật: Thành phần AI Security Analyzer (TV2)

## 1. Vị trí trong pipeline CI/CD

Job `ai-report` nằm ở cuối nhánh kiểm tra bảo mật trong [.github/workflows/ci.yml](../.github/workflows/ci.yml):

```text
sonar (TV1) ──► artifact report-sonar ───────────────────────────┐
build-scan-push (Thuận + TV1)                                    ├─► [ai-report] (TV2)
  ├── artifact report-trivy-frontend                             │     ├── GitHub Step Summary
  └── artifact report-trivy-recommendationservice ───────────────┘     ├── Comment trên PR
                                                                       └── Artifact ai-security-report
```

- `needs: [sonar, build-scan-push]` và `if: always()`: luôn chạy kể cả khi SonarCloud Quality Gate hoặc Trivy chặn pipeline.
- `continue-on-error: true`: kết hợp với việc CLI luôn trả `exit code 0`, đảm bảo AI không bao giờ làm đỏ pipeline.
- `permissions`: chỉ xin `contents: read` và `pull-requests: write` (đặc quyền tối thiểu để đọc mã nguồn và comment vào PR).

## 2. Hợp đồng dữ liệu đầu vào / đầu ra

### 2.1. Dữ liệu đầu vào (tải bằng `pattern: report-*`, `merge-multiple: true` vào `reports/`)
| File | Nguồn | Xử lý trường hợp biên |
|---|---|---|
| `trivy-*.json` (`trivy-frontend.json`, `trivy-recommendationservice.json`) | Trivy `--format json` | Xử lý `Vulnerabilities: null` (`or []`), `FixedVersion: ""` → `None`, `UNKNOWN` → `LOW` |
| `sonar-issues.json` | SonarCloud `/api/issues/search` | Ưu tiên `impacts[].severity`; thiếu thì fallback sang `severity` kiểu cũ; chịu được thiếu `line` |
| `sonar-hotspots.json` | SonarCloud `/api/hotspots/search` | Dùng `vulnerabilityProbability` (`HIGH` / `MEDIUM` / `LOW`) |
| `sonar-qualitygate.json` | SonarCloud `/api/qualitygates/project_status` | Thiếu hoặc rỗng → trạng thái `NONE` (`⚪ không có dữ liệu`) |

### 2.2. Chuẩn hóa dữ liệu (`Finding`)
Mọi vấn đề từ cả Trivy và Sonar đều được chuyển về dataclass `Finding` trong [parsers.py](../ai-analyzer/parsers.py):
- `source`: `"trivy"` | `"sonar-issue"` | `"sonar-hotspot"`
- `id`: mã CVE hoặc rule key của Sonar
- `severity`: `CRITICAL` | `HIGH` | `MEDIUM` | `LOW` | `INFO`
- `title`, `location`, `fix`, `category`, `services`, `score`, `issue_type`

### 2.3. Quy đổi mức độ nghiêm trọng
| Nguồn | Quy tắc quy đổi |
|---|---|
| Trivy | Giữ nguyên `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `INFO`; đổi `UNKNOWN` → `LOW` |
| Sonar issue (có `impacts[]`) | `BLOCKER → CRITICAL`, `HIGH → HIGH`, `MEDIUM → MEDIUM`, `LOW → LOW`, `INFO → INFO` (lấy mức cao nhất nếu có nhiều impact) |
| Sonar issue (không có `impacts[]`) | `BLOCKER → CRITICAL`, `CRITICAL → HIGH`, `MAJOR → MEDIUM`, `MINOR → LOW`, `INFO → INFO` |
| Sonar hotspot | Giữ nguyên `vulnerabilityProbability` (`HIGH` / `MEDIUM` / `LOW`) |

### 2.4. Cấu trúc báo cáo đầu ra (`reports/ai-security-report.md`)
1. **Kết quả cổng chặn** *(code tính)*: trạng thái SonarCloud Quality Gate và số lỗ hổng Trivy `HIGH`/`CRITICAL` đã có bản vá.
2. **Thống kê** *(code tính)*: bảng đếm theo nguồn (`Trivy`, `Sonar Issue`, `Sonar Hotspot`, `Tổng`) và 4 mức độ (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`).
3. **Top N vấn đề cần xử lý trước** *(code xếp hạng)*: bảng gồm `#`, `Mức độ`, `ID`, `Vị trí`, `Bản vá`.
4. **Phân tích và đề xuất khắc phục** *(AI viết hoặc thông báo fallback)*: giải thích ngắn gọn bằng tiếng Việt theo 3 ý (*Vì sao nguy hiểm · Cách sửa cụ thể · Lý do ưu tiên*).
5. **Ghi chú** *(code tính)*: tên model AI đã dùng, cảnh báo chỉ mang tính tham khảo và thời điểm tạo theo giờ Việt Nam (`UTC+7`).

## 3. Bảo mật, chống bịa và khả năng chịu lỗi

- **Chống bịa (Anti-hallucination):**
  - Toàn bộ số liệu thống kê, đếm cổng chặn và thứ tự xếp hạng do code tính; AI chỉ diễn giải danh sách Top N đã được xếp sẵn.
  - Đặt `temperature=0.2` và `max_output_tokens=2048` trong `GenerateContentConfig`.
  - [system_prompt.md](../ai-analyzer/prompts/system_prompt.md) cấm bịa CVE/CVSS/phiên bản vá, yêu cầu ghi *"cần kiểm tra thêm"* khi thiếu dữ liệu.
- **Bảo vệ thông tin nhạy cảm (`redact_sensitive`):**
  - Trước khi gửi văn bản lên Gemini free tier, `llm.py` lọc và che các mẫu trông giống AWS Access Key (`AKIA...`), Google API key (`AIza...`), GitHub token (`ghp_...`, `github_pat_...`), `Bearer ...`, và các cặp `password=...`, `secret=...`, `api_key=...`, `token=...`.
- **Chịu lỗi (Graceful degradation):**
  - Thiếu `GEMINI_API_KEY` hoặc bật `--no-llm` → bỏ qua gọi API, xuất báo cáo đầy đủ Mục 1–3 và 5.
  - Lỗi `429 RESOURCE_EXHAUSTED`, `5xx` hoặc lỗi mạng → tự thử lại 1 lần sau 3 giây; vẫn lỗi → ghi cảnh báo đã che key ra `stderr`, trả `None` để render fallback và vẫn trả `exit code 0`.

## 4. Xử lý sự cố thường gặp

| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| `404 NOT_FOUND` từ Gemini | Tên model trong `GEMINI_MODEL` đã ngừng hỗ trợ hoặc gõ sai | Cập nhật Variable `GEMINI_MODEL` trên GitHub (ví dụ `gemini-3.5-flash-lite`) mà không cần sửa code |
| `429 RESOURCE_EXHAUSTED` | Vượt hạn mức free tier (RPM/RPD) | Tool tự retry 1 lần rồi fallback sang không dùng LLM; có thể giảm `--max-findings` |
| Comment PR báo `403` | Thiếu `pull-requests: write` hoặc PR mở từ fork | Đảm bảo mở PR từ nhánh trong repo gốc và giữ nguyên khối `permissions` của job `ai-report` |
| Không thấy file trong `reports/` | Sai `pattern` tải artifact hoặc job trước không sinh artifact | Kiểm tra `pattern: report-*` và `merge-multiple: true`; trường hợp job trước fail sớm, báo cáo vẫn xuất bình thường với `⚪ không có dữ liệu` |
