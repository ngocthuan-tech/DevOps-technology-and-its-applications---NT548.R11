"""Unit test cho llm.py và luồng fallback trong analyze.py (dùng mock, không tốn quota API)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ANALYZER_DIR = Path(__file__).resolve().parent.parent
if str(ANALYZER_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYZER_DIR))

import analyze  # noqa: E402
import llm  # noqa: E402
from parsers import Finding  # noqa: E402


def test_redact_sensitive_masks_keys_and_passwords() -> None:
    """Chuỗi giống AWS key, password, token phải bị che; mã CVE và đường dẫn giữ nguyên."""
    raw = (
        "CVE-2024-3094 in services/frontend/handlers.go:42 "
        "AKIAIOSFODNN7EXAMPLE "
        "password=super_secret_123 "
        "api_key: my_api_secret_value "
        "Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
    )
    cleaned = llm.redact_sensitive(raw)

    assert "CVE-2024-3094" in cleaned
    assert "services/frontend/handlers.go:42" in cleaned
    assert "AKIAIOSFODNN7EXAMPLE" not in cleaned
    assert "[REDACTED_AWS_KEY]" in cleaned
    assert "super_secret_123" not in cleaned
    assert "my_api_secret_value" not in cleaned
    assert "eyJhbGciOiJIUzI1NiJ9" not in cleaned


def test_format_findings_for_llm_preserves_order_and_redacts() -> None:
    """format_findings_for_llm phải giữ đúng thứ tự Top N và ẩn thông tin nhạy cảm."""
    items = [
        Finding(
            source="trivy",
            id="CVE-2024-3094",
            severity="CRITICAL",
            title="OpenSSL overflow",
            location="image frontend · openssl 3.1.4",
            fix="3.1.4-r6",
            category="dependency",
            services=["frontend"],
            score=115,
        ),
        Finding(
            source="sonar-issue",
            id="go:S2068",
            severity="CRITICAL",
            title="Hard-coded password=Admin12345 detected",
            location="services/frontend/handlers.go:42",
            fix=None,
            category="code",
            services=["frontend"],
            score=110,
            issue_type="VULNERABILITY",
        ),
    ]

    text = llm.format_findings_for_llm(items)
    assert text.index("1. [CRITICAL] CVE-2024-3094") < text.index("2. [CRITICAL] go:S2068")
    assert "Admin12345" not in text
    assert "password=[REDACTED]" in text


def test_explain_without_api_key_returns_none(monkeypatch) -> None:
    """Không có GEMINI_API_KEY thì trả về None, không gọi SDK."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert llm.explain("sample findings", "system prompt") is None


def test_explain_success_with_mock_client(monkeypatch) -> None:
    """Gọi thành công Gemini với đúng model, temperature=0.2 và max_output_tokens=2048."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text="### 1. CVE-2024-3094\nNâng cấp openssl lên 3.1.4-r6."
    )

    with patch("llm.genai.Client", return_value=mock_client):
        result = llm.explain("1. CVE-2024-3094", "system prompt", retry_delay=0)

    assert result is not None
    assert "CVE-2024-3094" in result

    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-2.5-flash"
    assert call_kwargs["config"].temperature == 0.2
    assert call_kwargs["config"].max_output_tokens == 2048
    assert call_kwargs["config"].system_instruction == "system prompt"


def test_explain_retries_once_on_429_then_succeeds(monkeypatch) -> None:
    """Gặp lỗi 429 RESOURCE_EXHAUSTED lần đầu thì thử lại 1 lần và thành công ở lần 2."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"),
        SimpleNamespace(text="### Phân tích sau khi retry\nOK."),
    ]

    with patch("llm.genai.Client", return_value=mock_client):
        result = llm.explain("1. CVE-2024-3094", "system prompt", retry_delay=0)

    assert result == "### Phân tích sau khi retry\nOK."
    assert mock_client.models.generate_content.call_count == 2


def test_explain_returns_none_after_two_failures(monkeypatch) -> None:
    """Nếu cả 2 lần đều lỗi 503 thì trả về None an toàn, không văng exception."""
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("503 Service Unavailable")

    with patch("llm.genai.Client", return_value=mock_client):
        text, reason, _model = llm.explain_with_details(
            "1. CVE-2024-3094", "system prompt", retry_delay=0
        )

    assert text is None
    assert reason is not None
    assert "Gemini" in reason
    assert mock_client.models.generate_content.call_count == 2


def test_analyze_cli_fallback_without_key(monkeypatch, tmp_path: Path) -> None:
    """Chạy analyze.py không có GEMINI_API_KEY (và không bật --no-llm) vẫn trả exit code 0."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    out_file = tmp_path / "ai-security-report.md"

    exit_code = analyze.main(
        [
            "--reports-dir",
            str(ANALYZER_DIR / "samples"),
            "--output",
            str(out_file),
        ]
    )

    assert exit_code == 0
    content = out_file.read_text(encoding="utf-8")
    assert "Phần AI không khả dụng: không tìm thấy biến môi trường GEMINI_API_KEY." in content
