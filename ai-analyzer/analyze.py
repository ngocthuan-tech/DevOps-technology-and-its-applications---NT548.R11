"""
analyze.py — Điểm vào CLI của AI Security Analyzer.

Cách chạy (đúng hợp đồng mục 4.1 file 02):
    python ai-analyzer/analyze.py \
        --reports-dir reports \
        --output reports/ai-security-report.md \
        [--max-findings 20] \
        [--no-llm]

Quy tắc:
- Luôn trả về exit code 0 (trừ khi tham số dòng lệnh sai).
- Thiếu GEMINI_API_KEY hoặc bật --no-llm → tự chuyển sang chế độ không dùng LLM, vẫn xuất báo cáo đầy đủ mục 1–3 và 5.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Đảm bảo import được các module cùng thư mục ai-analyzer dù chạy lệnh từ thư mục gốc repo
ANALYZER_DIR = Path(__file__).resolve().parent
if str(ANALYZER_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYZER_DIR))

from llm import (  # noqa: E402
    explain_with_details,
    format_findings_for_llm,
    get_gemini_model,
    load_system_prompt,
)
from parsers import load_all_reports  # noqa: E402
from prioritize import prioritize_findings  # noqa: E402
from render import render_report  # noqa: E402


def build_arg_parser() -> argparse.ArgumentParser:
    """Định nghĩa các tham số dòng lệnh theo hợp đồng mục 4.1."""
    parser = argparse.ArgumentParser(
        description="Tổng hợp báo cáo Trivy & SonarCloud và tạo báo cáo bảo mật Markdown (AI hỗ trợ)."
    )
    parser.add_argument(
        "--reports-dir",
        required=True,
        help="Thư mục chứa các file JSON từ Trivy (trivy-*.json) và SonarCloud (sonar-*.json).",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Đường dẫn file Markdown đầu ra (vd: reports/ai-security-report.md).",
    )
    parser.add_argument(
        "--max-findings",
        type=int,
        default=20,
        help="Số lượng vấn đề ưu tiên tối đa hiển thị ở Top N và gửi cho AI (mặc định: 20).",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Chạy chế độ không gọi Gemini API (chỉ xuất số liệu và bảng xếp hạng từ code).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    # 1. Đọc toàn bộ báo cáo JSON (chịu được file thiếu, rỗng, null)
    parsed = load_all_reports(args.reports_dir)

    # 2. Gộp trùng, chấm điểm ưu tiên và lấy Top N
    all_scored, top_findings = prioritize_findings(
        parsed.findings,
        max_findings=args.max_findings,
    )

    # 3. Gọi Gemini API (nếu không bật --no-llm và có dữ liệu cần phân tích)
    ai_analysis: str | None = None
    ai_reason: str | None = None
    model_name = get_gemini_model()

    if args.no_llm:
        ai_reason = "đã bật cờ --no-llm"
    elif not top_findings:
        ai_reason = "không có vấn đề bảo mật nào cần phân tích"
    elif not (os.getenv("GEMINI_API_KEY") or "").strip():
        ai_reason = "không tìm thấy biến môi trường GEMINI_API_KEY"
    else:
        findings_text = format_findings_for_llm(top_findings)
        system_prompt = load_system_prompt()
        ai_analysis, ai_reason, model_name = explain_with_details(
            findings_text,
            system_prompt,
        )

    # 4. Dựng báo cáo Markdown
    markdown = render_report(
        all_findings=all_scored,
        top_findings=top_findings,
        quality_gate=parsed.quality_gate,
        trivy_files_found=parsed.trivy_files_found,
        commit_sha=os.getenv("GITHUB_SHA"),
        ai_analysis=ai_analysis,
        ai_unavailable_reason=ai_reason,
        model_name=model_name,
    )

    # 5. Ghi ra file đầu ra (tự tạo thư mục cha nếu chưa có)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")

    print(
        f"[ai-analyzer] Đã tạo báo cáo: {output_path} "
        f"(tổng {len(all_scored)} vấn đề sau gộp trùng, Top {len(top_findings)})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
