"""
render.py — Dựng báo cáo Markdown theo đúng cấu trúc 5 mục ở mục 4.4 file 02.

Nguyên tắc thiết kế:
- Mục 1 (Kết quả cổng chặn), Mục 2 (Thống kê), Mục 3 (Top N), Mục 5 (Ghi chú) đều do CODE tính và dựng.
- Mục 4 (Phân tích & đề xuất khắc phục) do AI viết; nếu chạy --no-llm hoặc AI lỗi thì ghi rõ lý do.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from parsers import Finding, QualityGateStatus

# Múi giờ Việt Nam (UTC+7)
VN_TZ = timezone(timedelta(hours=7))

# Các cột mức độ trong bảng thống kê Mục 2
TABLE_SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")

# Nhãn hiển thị tiếng Việt cho từng nguồn
SOURCE_LABELS: list[tuple[str, str]] = [
    ("trivy", "Trivy"),
    ("sonar-issue", "Sonar Issue"),
    ("sonar-hotspot", "Sonar Hotspot"),
]


def _escape_md_cell(text: str) -> str:
    """Tránh ký tự `|` và xuống dòng làm vỡ bảng Markdown."""
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _format_commit(commit_sha: str | None) -> str:
    """Lấy 7 ký tự đầu của GITHUB_SHA; nếu chạy local không có SHA thì ghi 'local'."""
    sha = (commit_sha or "").strip()
    return sha[:7] if sha else "local"


def _render_gate_section(
    quality_gate: QualityGateStatus,
    all_findings: list[Finding],
    trivy_files_found: int,
) -> list[str]:
    """Dựng Mục 1: Kết quả cổng chặn (SonarCloud Quality Gate + Trivy)."""
    lines = ["## 1. Kết quả cổng chặn"]

    if quality_gate.status == "OK":
        lines.append("- SonarCloud Quality Gate: ✅ OK")
    elif quality_gate.status == "ERROR":
        lines.append("- SonarCloud Quality Gate: ❌ ERROR")
    else:
        lines.append("- SonarCloud Quality Gate: ⚪ không có dữ liệu")

    if trivy_files_found <= 0:
        lines.append("- Trivy: ⚪ không có dữ liệu")
    else:
        # Đếm số lỗ hổng Trivy mức HIGH/CRITICAL đã có bản vá (đúng điều kiện chặn của TV1)
        blocking_count = sum(
            1
            for f in all_findings
            if f.source == "trivy" and f.severity in {"HIGH", "CRITICAL"} and f.fix
        )
        if blocking_count > 0:
            lines.append(
                f"- Trivy: ❌ có {blocking_count} lỗ hổng HIGH/CRITICAL đã có bản vá → sẽ bị chặn"
            )
        else:
            lines.append("- Trivy: ✅ không có lỗ hổng HIGH/CRITICAL đã có bản vá")

    return lines


def _render_stats_section(all_findings: list[Finding]) -> list[str]:
    """Dựng Mục 2: Bảng thống kê số lượng theo nguồn và mức độ."""
    counts: dict[str, dict[str, int]] = {
        src: {sev: 0 for sev in TABLE_SEVERITIES} for src, _ in SOURCE_LABELS
    }

    for f in all_findings:
        if f.source in counts and f.severity in counts[f.source]:
            counts[f.source][f.severity] += 1

    lines = [
        "## 2. Thống kê",
        "| Nguồn | CRITICAL | HIGH | MEDIUM | LOW |",
        "|---|---:|---:|---:|---:|",
    ]

    totals = {sev: 0 for sev in TABLE_SEVERITIES}
    for src, label in SOURCE_LABELS:
        row = counts[src]
        for sev in TABLE_SEVERITIES:
            totals[sev] += row[sev]
        lines.append(
            f"| {label} | {row['CRITICAL']} | {row['HIGH']} | {row['MEDIUM']} | {row['LOW']} |"
        )

    lines.append(
        f"| **Tổng** | **{totals['CRITICAL']}** | **{totals['HIGH']}** | **{totals['MEDIUM']}** | **{totals['LOW']}** |"
    )
    return lines


def _render_top_section(top_findings: list[Finding]) -> list[str]:
    """Dựng Mục 3: Bảng Top N vấn đề cần xử lý trước."""
    n = len(top_findings)
    lines = [f"## 3. Top {n} vấn đề cần xử lý trước"]

    if not top_findings:
        lines.append("Không phát hiện vấn đề bảo mật nào.")
        return lines

    lines.append("| # | Mức độ | ID | Vị trí | Bản vá |")
    lines.append("|---:|---|---|---|---|")

    for idx, f in enumerate(top_findings, start=1):
        fix_text = _escape_md_cell(f.fix) if f.fix else "—"
        lines.append(
            f"| {idx} | {f.severity} | `{_escape_md_cell(f.id)}` | {_escape_md_cell(f.location)} | {fix_text} |"
        )

    return lines


def render_report(
    all_findings: list[Finding],
    top_findings: list[Finding],
    quality_gate: QualityGateStatus,
    trivy_files_found: int = 0,
    commit_sha: str | None = None,
    ai_analysis: str | None = None,
    ai_unavailable_reason: str | None = None,
    model_name: str | None = None,
    generated_at: datetime | None = None,
) -> str:
    """Dựng toàn bộ nội dung file ai-security-report.md theo cấu trúc mục 4.4."""
    short_sha = _format_commit(commit_sha)
    now_vn = (generated_at or datetime.now(VN_TZ)).astimezone(VN_TZ)
    time_str = now_vn.strftime("%Y-%m-%d %H:%M:%S (UTC+7)")

    sections: list[str] = [
        f"# Báo cáo bảo mật (AI hỗ trợ) — commit {short_sha}",
        "\n".join(_render_gate_section(quality_gate, all_findings, trivy_files_found)),
        "\n".join(_render_stats_section(all_findings)),
        "\n".join(_render_top_section(top_findings)),
    ]

    # Mục 4: Phần AI viết (hoặc thông báo rõ lý do khi không dùng LLM)
    if ai_analysis and ai_analysis.strip():
        section4 = f"## 4. Phân tích và đề xuất khắc phục\n{ai_analysis.strip()}"
        ai_note = (
            f"- Phần 4 do AI ({model_name or 'Gemini'}) tạo, chỉ mang tính tham khảo, "
            "cần người kiểm tra lại."
        )
    else:
        reason = ai_unavailable_reason or "chế độ không dùng LLM"
        section4 = f"## 4. Phân tích và đề xuất khắc phục\nPhần AI không khả dụng: {reason}."
        ai_note = (
            f"- Phần 4 không sử dụng AI ({reason}); toàn bộ số liệu ở mục 1–3 được tính bằng code."
        )
    sections.append(section4)

    # Mục 5: Ghi chú
    section5 = "\n".join(
        [
            "## 5. Ghi chú",
            ai_note,
            "- Quyết định chặn phát hành do SonarCloud Quality Gate và Trivy thực hiện.",
            f"- Thời điểm tạo: {time_str}",
        ]
    )
    sections.append(section5)

    return "\n\n".join(sections) + "\n"
