"""Unit test cho prioritize.py — kiểm tra công thức chấm điểm, gộp trùng CVE và sắp xếp Top N."""

from __future__ import annotations

import sys
from pathlib import Path

ANALYZER_DIR = Path(__file__).resolve().parent.parent
if str(ANALYZER_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYZER_DIR))

from parsers import Finding  # noqa: E402
from prioritize import calculate_score, deduplicate_findings, prioritize_findings  # noqa: E402


def _make_finding(**overrides) -> Finding:
    base = {
        "source": "trivy",
        "id": "CVE-2024-0001",
        "severity": "HIGH",
        "title": "Sample issue",
        "location": "image frontend · pkg 1.0",
        "fix": None,
        "category": "dependency",
        "services": ["frontend"],
        "issue_type": None,
    }
    base.update(overrides)
    return Finding(**base)


def test_calculate_score_formula() -> None:
    """Kiểm tra đúng từng thành phần công thức điểm ở mục 4.3."""
    # CRITICAL (100) + có bản vá (15) + nhiều service (5) = 120
    f_crit = _make_finding(
        severity="CRITICAL",
        fix="1.2.3",
        services=["frontend", "recommendationservice"],
    )
    assert calculate_score(f_crit) == 120

    # HIGH (70) + không bản vá (0) + 1 service (0) = 70
    f_high_unfixed = _make_finding(severity="HIGH", fix=None, services=["frontend"])
    assert calculate_score(f_high_unfixed) == 70

    # Sonar VULNERABILITY HIGH (70) + Sonar VULN bonus (10) = 80
    f_sonar_vuln = _make_finding(
        source="sonar-issue",
        id="python:S5332",
        severity="HIGH",
        category="code",
        issue_type="VULNERABILITY",
    )
    assert calculate_score(f_sonar_vuln) == 80

    # Sonar CODE_SMELL MEDIUM (40) + không cộng bonus = 40
    f_sonar_smell = _make_finding(
        source="sonar-issue",
        id="go:S3776",
        severity="MEDIUM",
        category="code",
        issue_type="CODE_SMELL",
    )
    assert calculate_score(f_sonar_smell) == 40

    # LOW (10) và INFO (0)
    assert calculate_score(_make_finding(severity="LOW")) == 10
    assert calculate_score(_make_finding(severity="INFO")) == 0


def test_deduplicate_shared_cve_across_two_services() -> None:
    """CVE trùng giữa 2 image phải được gộp thành 1 mục với services chứa cả hai."""
    f1 = _make_finding(
        id="CVE-2024-3094",
        severity="CRITICAL",
        location="image frontend · openssl 3.1.4-r5",
        fix="3.1.4-r6",
        services=["frontend"],
    )
    f2 = _make_finding(
        id="CVE-2024-3094",
        severity="HIGH",  # thấp hơn → giữ CRITICAL
        location="image recommendationservice · openssl 3.0.11-1~deb12u2",
        fix="3.0.11-1~deb12u3",
        services=["recommendationservice"],
    )

    deduped = deduplicate_findings([f1, f2])
    assert len(deduped) == 1

    merged = deduped[0]
    assert merged.id == "CVE-2024-3094"
    assert merged.severity == "CRITICAL"
    assert merged.services == ["frontend", "recommendationservice"]
    assert "frontend" in merged.location and "recommendationservice" in merged.location
    assert "3.1.4-r6" in (merged.fix or "") and "3.0.11-1~deb12u3" in (merged.fix or "")


def test_prioritize_sorting_and_top_n() -> None:
    """Sắp xếp giảm dần theo điểm và cắt đúng Top N."""
    findings = [
        _make_finding(id="CVE-LOW", severity="LOW", fix=None),  # 10
        _make_finding(
            id="CVE-SHARED",
            severity="CRITICAL",
            fix="2.0",
            services=["frontend"],
        ),
        _make_finding(
            id="CVE-SHARED",
            severity="CRITICAL",
            fix="2.0",
            services=["recommendationservice"],
        ),  # gộp thành 120
        _make_finding(
            source="sonar-issue",
            id="go:S2068",
            severity="CRITICAL",
            fix=None,
            category="code",
            issue_type="VULNERABILITY",
        ),  # 110
    ]

    all_scored, top_2 = prioritize_findings(findings, max_findings=2)
    assert len(all_scored) == 3  # 4 bản ghi gốc → 3 sau gộp trùng
    assert [f.id for f in all_scored] == ["CVE-SHARED", "go:S2068", "CVE-LOW"]
    assert [f.score for f in all_scored] == [120, 110, 10]
    assert len(top_2) == 2
    assert [f.id for f in top_2] == ["CVE-SHARED", "go:S2068"]
