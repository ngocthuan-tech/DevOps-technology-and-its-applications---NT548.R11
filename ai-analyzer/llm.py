"""
llm.py — Gọi Google Gemini API (SDK google-genai) để giải thích và đề xuất khắc phục cho Top N vấn đề.

Nguyên tắc thiết kế (mục 1 & Bước 3 file 02):
- Ẩn thông tin nhạy cảm (key, token, password) trước khi gửi dữ liệu lên Gemini free tier.
- Đặt temperature thấp (0.2) để kết quả ổn định, hạn chế bịa thông tin.
- Xử lý lỗi mạng / 429 / 5xx: thử lại 1 lần sau vài giây; nếu vẫn lỗi thì trả về None (không crash pipeline).
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

from google import genai
from google.genai import types

from parsers import Finding

# Tên model Flash mặc định (hỗ trợ free tier; có thể đổi bằng biến môi trường GEMINI_MODEL)
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

# Đường dẫn mặc định tới system prompt
DEFAULT_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "system_prompt.md"

# Các mẫu regex để che thông tin nhạy cảm trước khi gửi cho LLM
_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # AWS Access Key ID (ví dụ: AKIAIOSFODNN7EXAMPLE)
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    # Google API key (ví dụ: AIzaSy...)
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"), "[REDACTED_GOOGLE_KEY]"),
    # GitHub personal access token / fine-grained token
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"), "[REDACTED_GH_TOKEN]"),
    # Bearer token trong header/log
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer [REDACTED]"),
    # Các cặp key=value hoặc key: value như password=..., api_key=..., secret=..., token=...
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|token)\s*([=:])\s*(['\"]?)[^\s,'\";]{3,}\3"
        ),
        r"\1\2[REDACTED]",
    ),
]


def redact_sensitive(text: str) -> str:
    """Che các chuỗi trông giống secret/key/password trước khi gửi dữ liệu ra ngoài."""
    sanitized = text
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def load_system_prompt(path: Path | None = None) -> str:
    """Đọc nội dung system_prompt.md. Nếu file thiếu thì dùng prompt tối thiểu an toàn."""
    prompt_path = path or DEFAULT_PROMPT_PATH
    if prompt_path.is_file():
        return prompt_path.read_text(encoding="utf-8").strip()
    return (
        "Bạn là chuyên gia bảo mật ứng dụng. Viết tiếng Việt ngắn gọn, chỉ dùng dữ liệu được cung cấp, "
        "không bịa CVE hay phiên bản vá, giữ nguyên thứ tự đã cho."
    )


def format_findings_for_llm(top_findings: list[Finding]) -> str:
    """
    Chuyển Top N Finding thành danh sách gọn để tiết kiệm token,
    đồng thời ẩn thông tin nhạy cảm trước khi gửi cho Gemini.
    """
    lines = [
        "Danh sách Top vấn đề bảo mật đã được xếp hạng sẵn (giữ nguyên thứ tự, không tự xếp hạng lại):"
    ]
    for idx, f in enumerate(top_findings, start=1):
        services_str = ", ".join(f.services) if f.services else "không rõ"
        fix_str = f.fix if f.fix else "chưa có bản vá"
        extra_type = f" ({f.issue_type})" if f.issue_type else ""
        lines.append(
            f"{idx}. [{f.severity}] {f.id} | Nguồn: {f.source}{extra_type} | "
            f"Vị trí: {f.location} | Service: {services_str} | Bản vá: {fix_str} | "
            f"Điểm ưu tiên: {f.score} | Mô tả: {f.title}"
        )
    return redact_sensitive("\n".join(lines))


def get_gemini_model() -> str:
    """Lấy tên model từ biến môi trường GEMINI_MODEL hoặc dùng model mặc định."""
    env_model = (os.getenv("GEMINI_MODEL") or "").strip()
    return env_model if env_model else DEFAULT_GEMINI_MODEL


def _is_retryable_error(exc: Exception) -> bool:
    """Kiểm tra lỗi có thuộc nhóm nên thử lại (429 hạn mức, 5xx máy chủ, timeout/mạng) không."""
    msg = str(exc).lower()
    retry_signals = (
        "429",
        "resource_exhausted",
        "rate limit",
        "500",
        "502",
        "503",
        "504",
        "unavailable",
        "timeout",
        "temporarily",
        "connection",
    )
    return any(sig in msg for sig in retry_signals)


def explain(
    findings_text: str,
    system_prompt: str,
    *,
    retry_delay: float = 3.0,
) -> str | None:
    """
    Gửi danh sách finding (đã rút gọn & redact) cho Gemini.
    - Thiếu GEMINI_API_KEY → trả về None.
    - Lỗi 429/5xx/mạng → thử lại đúng 1 lần sau `retry_delay` giây; vẫn lỗi → trả về None.
    """
    text, _reason, _model = explain_with_details(
        findings_text,
        system_prompt,
        retry_delay=retry_delay,
    )
    return text


def explain_with_details(
    findings_text: str,
    system_prompt: str,
    *,
    retry_delay: float = 3.0,
) -> tuple[str | None, str | None, str]:
    """
    Phiên bản trả thêm lý do lỗi (nếu có) và tên model đã dùng để render.py ghi rõ vào báo cáo.

    Trả về:
        (ai_text, error_reason, model_name)
    """
    model = get_gemini_model()
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        return None, "không tìm thấy biến môi trường GEMINI_API_KEY", model

    sanitized_input = redact_sensitive(findings_text)
    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0.2,  # thấp → ổn định, ít bịa
        max_output_tokens=2048,
    )

    last_error: Exception | None = None
    # Tối đa 2 lần thử: lần đầu + thử lại 1 lần nếu gặp lỗi 429/5xx/mạng
    for attempt in range(2):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=sanitized_input,
                config=config,
            )
            result_text = (resp.text or "").strip()
            if result_text:
                return result_text, None, model
            return None, "Gemini trả về nội dung rỗng", model
        except Exception as exc:  # noqa: BLE001 — AI không bao giờ được làm crash pipeline
            last_error = exc
            safe_msg = redact_sensitive(str(exc))
            print(
                f"[ai-analyzer] Cảnh báo (lần {attempt + 1}/2): gọi Gemini ({model}) lỗi: {safe_msg}",
                file=sys.stderr,
            )
            if attempt == 0 and _is_retryable_error(exc):
                if retry_delay > 0:
                    time.sleep(retry_delay)
                continue
            break

    if last_error:
        status_code = getattr(last_error, "code", None)
        code_part = f" {status_code}" if status_code else ""
        err_summary = f"lỗi gọi Gemini API ({type(last_error).__name__}{code_part})"
    else:
        err_summary = "lỗi không xác định"
    return None, err_summary, model
