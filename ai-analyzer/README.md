# AI Security Analyzer (`ai-analyzer`)

Công cụ dòng lệnh (CLI) bằng Python thuộc phần việc **Thành viên 2 (TV2)** trong đồ án môn **NT548 – DevOps và Ứng dụng**.

Công cụ đọc các báo cáo JSON từ **Trivy** và **SonarCloud**, chuẩn hóa dữ liệu, gộp trùng và xếp hạng ưu tiên bằng quy tắc cố định trong code, sau đó gọi **Google Gemini API** để giải thích bằng tiếng Việt và đề xuất hướng khắc phục, cuối cùng xuất báo cáo Markdown phục vụ **GitHub Actions Step Summary** và **PR Comment**.

> **Nguyên tắc bắt buộc:** AI chỉ đóng vai trò tư vấn, **không bao giờ chặn pipeline**. Việc chặn phát hành do SonarCloud Quality Gate và Trivy thực hiện. Công cụ luôn trả về `exit code 0` (trừ khi sai tham số CLI).

## 1. Cấu trúc thư mục

```text
ai-analyzer/
├── analyze.py            # CLI chính: đọc tham số → parsers → prioritize → llm → render
├── parsers.py            # Đọc JSON Trivy/Sonar → list[Finding] (chịu được file thiếu, rỗng, null)
├── prioritize.py         # Gộp trùng CVE giữa các service, chấm điểm cố định, chọn Top N
├── llm.py                # Ẩn thông tin nhạy cảm, gọi Gemini (google-genai), retry 1 lần, lỗi trả None
├── render.py             # Dựng báo cáo Markdown 5 mục theo hợp đồng
├── prompts/
│   └── system_prompt.md  # System prompt tiếng Việt chống bịa thông tin
├── samples/              # Bộ 5 file JSON mẫu chuẩn để chạy và kiểm thử local
├── tests/                # Unit test bằng pytest (parsers, prioritize, render, llm)
├── requirements.txt      # Thư viện đã ghim phiên bản (google-genai, pytest)
└── README.md
```

## 2. Cài đặt và chạy local

### Cài môi trường ảo (Python 3.12+)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r ai-analyzer/requirements.txt
```

### Chạy chế độ không dùng LLM (`--no-llm`)
```powershell
python ai-analyzer/analyze.py `
  --reports-dir ai-analyzer/samples `
  --output reports/ai-security-report.md `
  --no-llm
```

### Chạy đầy đủ với Google Gemini API (free tier)
```powershell
$env:GEMINI_API_KEY="your-gemini-api-key"
$env:GEMINI_MODEL="gemini-3.5-flash-lite"
python ai-analyzer/analyze.py `
  --reports-dir ai-analyzer/samples `
  --output reports/ai-security-report.md `
  --max-findings 20
```

## 3. Tham số CLI và biến môi trường

### Tham số dòng lệnh
| Tham số | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| `--reports-dir` | Có | — | Thư mục chứa `trivy-*.json`, `sonar-issues.json`, `sonar-hotspots.json`, `sonar-qualitygate.json` |
| `--output` | Có | — | Đường dẫn file Markdown đầu ra (tự tạo thư mục cha nếu chưa có) |
| `--max-findings` | Không | `20` | Số lượng vấn đề ưu tiên tối đa hiển thị ở Top N và gửi cho Gemini |
| `--no-llm` | Không | `False` | Tắt gọi Gemini, chỉ xuất số liệu và bảng xếp hạng từ code |

### Biến môi trường
| Biến | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|
| `GEMINI_API_KEY` | Không | — | API key lấy từ Google AI Studio (free tier, không bật billing). Thiếu key → tự chạy chế độ không LLM |
| `GEMINI_MODEL` | Không | `gemini-3.5-flash-lite` | Tên model Flash sử dụng; giúp đổi model không cần sửa code |
| `GITHUB_SHA` | Không | `local` | Full commit SHA do GitHub Actions cấp (hiển thị 7 ký tự đầu ở tiêu đề báo cáo) |

## 4. Công thức tính điểm ưu tiên

Điểm ưu tiên được tính cố định trong [prioritize.py](prioritize.py):

```text
điểm = trọng số mức độ (CRITICAL: 100, HIGH: 70, MEDIUM: 40, LOW: 10, INFO: 0)
     + 15  nếu đã có bản vá (fix khác None — có thể sửa ngay)
     + 10  nếu là Sonar issue loại VULNERABILITY
     + 5   nếu xuất hiện ở nhiều service (len(services) > 1)
```

- Các CVE trùng mã giữa nhiều container image (ví dụ cùng có trên `frontend` và `recommendationservice`) được **gộp thành 1 mục duy nhất** với danh sách `services` chứa cả hai.
- Thứ tự sắp xếp giảm dần theo `score`, sau đó theo mức độ nghiêm trọng, mã ID và vị trí để đảm bảo kết quả luôn xác định (*deterministic*).

## 5. Chạy kiểm thử (Unit Tests)

```powershell
pytest -v ai-analyzer/tests
```

Bộ test bao phủ đầy đủ các trường hợp biên: file thiếu/rỗng/hỏng JSON, `Vulnerabilities: null`, quy đổi mức độ Sonar kiểu mới (`impacts`) và kiểu cũ (`severity`), gộp trùng CVE 2 service, công thức điểm, định dạng báo cáo UTC+7, ẩn thông tin nhạy cảm (`redact_sensitive`), retry 1 lần khi gặp `429`/`5xx` và fallback an toàn.
