"""Unit test cho render.py — kiểm tra đúng cấu trúc 5 mục Markdown theo mục 4.4."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

ANALYZER_DIR = Path(__file__).resolve().parent.parent
if str(ANALYZER_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYZER_DIR))

from parsers import Finding, QualityGateStatus  # noqa: E402
from render import render_report  # noqa: E402


def test_render_report_no_llm_structure() -> None:
    """Báo cáo ở chế độ không dùng LLM phải có đủ 5 mục, số liệu đúng và giờ UTC+7."""
    findings = [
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
            source="trivy",
            id="CVE-2023-45853",
            severity="HIGH",
            title="zlib unfixed",
            location="image frontend · zlib 1.3.0",
            fix=None,  # chưa có bản vá → không tính vào số bị chặn
            category="dependency",
            services=["frontend"],
            score=70,
        ),
        Finding(
            source="sonar-issue",
            id="python:S5332",
            severity="HIGH",
            title="Cleartext protocol",
            location="services/recommendationservice/client.py:31",
            fix=None,
            category="code",
            services=["recommendationservice"],
            score=80,
            issue_type="VULNERABILITY",
        ),
    ]
    qg = QualityGateStatus(status="ERROR", conditions=[])
    fixed_time = datetime(2026, 11, 23, 10, 0, 0, tzinfo=timezone.utc)  # 17:00:00 UTC+7

    md = render_report(
        all_findings=findings,
        top_findings=findings[:2],
        quality_gate=qg,
        trivy_files_found=1,
        commit_sha="abc1234567890",
        ai_analysis=None,
        ai_unavailable_reason="đã bật cờ --no-llm",
        generated_at=fixed_time,
    )

    assert "# Báo cáo bảo mật (AI hỗ trợ) — commit abc1234" in md
    assert "## 1. Kết quả cổng chặn" in md
    assert "- SonarCloud Quality Gate: ❌ ERROR" in md
    # Chỉ có 1 lỗ hổng Trivy HIGH/CRITICAL đã có bản vá (CVE-2024-3094)
    assert "- Trivy: ❌ có 1 lỗ hổng HIGH/CRITICAL đã có bản vá → sẽ bị chặn" in md
    assert "## 2. Thống kê" in md
    assert "| Trivy | 1 | 1 | 0 | 0 |" in md
    assert "| Sonar Issue | 0 | 1 | 0 | 0 |" in md
    assert "| **Tổng** | **1** | **2** | **0** | **0** |" in md
    assert "## 3. Top 2 vấn đề cần xử lý trước" in md
    assert "`CVE-2024-3094`" in md
    assert "## 4. Phân tích và đề xuất khắc phục" in md
    assert "Phần AI không khả dụng: đã bật cờ --no-llm." in md
    assert "## 5. Ghi chú" in md
    assert "2026-11-23 17:00:00 (UTC+7)" in md


def test_render_report_with_ai_and_missing_data() -> None:
    """Khi không có dữ liệu đầu vào nhưng có nội dung AI hoặc Trivy sạch, render vẫn hợp lệ."""
    md = render_report(
        all_findings=[],
        top_findings=[],
        quality_gate=QualityGateStatus(status="NONE"),
        trivy_files_found=0,
        commit_sha=None,
        ai_analysis="### Phân tích mẫu\nKhông có vấn đề nghiêm trọng.",
        model_name="gemini-2.5-flash",
    )

    assert "commit local" in md
    assert "- SonarCloud Quality Gate: ⚪ không có dữ liệu" in md
    assert "- Trivy: ⚪ không có dữ liệu" in md
    assert "Không phát hiện vấn đề bảo mật nào." in md
    assert "Phần 4 do AI (gemini-2.5-flash) tạo" in md
