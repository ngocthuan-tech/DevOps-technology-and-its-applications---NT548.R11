"""Unit test cho parsers.py — kiểm tra đủ các trường hợp biên bắt buộc ở Bước 1."""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Thêm thư mục ai-analyzer vào sys.path để import trực tiếp parsers
ANALYZER_DIR = Path(__file__).resolve().parent.parent
if str(ANALYZER_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYZER_DIR))

from parsers import (  # noqa: E402
    load_all_reports,
    parse_sonar_hotspots,
    parse_sonar_issues,
    parse_sonar_qualitygate,
    parse_trivy,
)


def test_missing_files_do_not_crash(tmp_path: Path) -> None:
    """File thiếu hoàn toàn phải trả về rỗng / NONE, không văng exception."""
    assert parse_trivy(tmp_path / "trivy-missing.json") == []
    assert parse_sonar_issues(tmp_path / "sonar-issues.json") == []
    assert parse_sonar_hotspots(tmp_path / "sonar-hotspots.json") == []
    qg = parse_sonar_qualitygate(tmp_path / "sonar-qualitygate.json")
    assert qg.status == "NONE"
    assert qg.conditions == []

    # Thư mục không tồn tại cũng phải an toàn
    parsed = load_all_reports(tmp_path / "khong-ton-tai")
    assert parsed.findings == []
    assert parsed.quality_gate.status == "NONE"
    assert parsed.trivy_files_found == 0


def test_empty_json_and_invalid_json(tmp_path: Path) -> None:
    """File rỗng {}, file trắng hoặc JSON lỗi cú pháp đều phải chịu được."""
    empty_obj = tmp_path / "trivy-empty.json"
    empty_obj.write_text("{}", encoding="utf-8")
    assert parse_trivy(empty_obj) == []

    blank_file = tmp_path / "sonar-issues.json"
    blank_file.write_text("   ", encoding="utf-8")
    assert parse_sonar_issues(blank_file) == []

    broken_json = tmp_path / "sonar-hotspots.json"
    broken_json.write_text("{not valid json", encoding="utf-8")
    assert parse_sonar_hotspots(broken_json) == []

    empty_qg = tmp_path / "sonar-qualitygate.json"
    empty_qg.write_text("{}", encoding="utf-8")
    assert parse_sonar_qualitygate(empty_qg).status == "NONE"


def test_trivy_vulnerabilities_null_and_severity_mapping(tmp_path: Path) -> None:
    """Kiểm tra Vulnerabilities: null, UNKNOWN -> LOW và FixedVersion rỗng -> None."""
    trivy_file = tmp_path / "trivy-recommendationservice.json"
    payload = {
        "Results": [
            {"Target": "clean-layer", "Vulnerabilities": None},
            {
                "Target": "requirements.txt",
                "Vulnerabilities": [
                    {
                        "VulnerabilityID": "CVE-2021-33503",
                        "PkgName": "urllib3",
                        "InstalledVersion": "1.26.4",
                        "FixedVersion": "1.26.5",
                        "Severity": "HIGH",
                        "Title": "ReDoS in urllib3",
                    },
                    {
                        "VulnerabilityID": "CVE-2024-9999",
                        "PkgName": "foo",
                        "InstalledVersion": "1.0.0",
                        "FixedVersion": "",
                        "Severity": "UNKNOWN",
                        "Title": "Unknown severity issue",
                    },
                ],
            },
        ]
    }
    trivy_file.write_text(json.dumps(payload), encoding="utf-8")

    findings = parse_trivy(trivy_file)
    assert len(findings) == 2

    f1 = findings[0]
    assert f1.source == "trivy"
    assert f1.id == "CVE-2021-33503"
    assert f1.severity == "HIGH"
    assert f1.location == "image recommendationservice · urllib3 1.26.4"
    assert f1.fix == "1.26.5"
    assert f1.category == "dependency"
    assert f1.services == ["recommendationservice"]

    f2 = findings[1]
    assert f2.severity == "LOW"  # UNKNOWN -> LOW
    assert f2.fix is None  # chuỗi rỗng -> None


def test_sonar_issues_with_and_without_impacts(tmp_path: Path) -> None:
    """Kiểm tra quy đổi severity của Sonar: ưu tiên impacts[], fallback sang severity kiểu cũ."""
    issues_file = tmp_path / "sonar-issues.json"
    payload = {
        "issues": [
            # Có impacts: BLOCKER -> CRITICAL (ưu tiên impacts thay vì legacy MINOR)
            {
                "rule": "go:S2068",
                "type": "VULNERABILITY",
                "severity": "MINOR",
                "impacts": [{"softwareQuality": "SECURITY", "severity": "BLOCKER"}],
                "component": "proj:services/frontend/handlers.go",
                "line": 42,
                "message": "Hard-coded password",
            },
            # Không có impacts: fallback legacy CRITICAL -> HIGH
            {
                "rule": "python:S5332",
                "type": "VULNERABILITY",
                "severity": "CRITICAL",
                "component": "proj:services/recommendationservice/client.py",
                "line": 10,
                "message": "Cleartext protocol",
            },
            # Không có impacts và thiếu line: MAJOR -> MEDIUM
            {
                "rule": "go:S3776",
                "type": "CODE_SMELL",
                "severity": "MAJOR",
                "component": "proj:services/frontend/rpc.go",
                "message": "High cognitive complexity",
            },
            # Không có impacts: MINOR -> LOW
            {
                "rule": "python:S1481",
                "type": "BUG",
                "severity": "MINOR",
                "component": "proj:services/recommendationservice/server.py",
                "line": 5,
                "message": "Unused variable",
            },
        ]
    }
    issues_file.write_text(json.dumps(payload), encoding="utf-8")

    findings = parse_sonar_issues(issues_file)
    assert len(findings) == 4

    assert findings[0].severity == "CRITICAL"
    assert findings[0].location == "services/frontend/handlers.go:42"
    assert findings[0].services == ["frontend"]
    assert findings[0].issue_type == "VULNERABILITY"

    assert findings[1].severity == "HIGH"  # legacy CRITICAL -> HIGH
    assert findings[1].services == ["recommendationservice"]

    assert findings[2].severity == "MEDIUM"  # legacy MAJOR -> MEDIUM
    assert findings[2].location == "services/frontend/rpc.go"  # không có line

    assert findings[3].severity == "LOW"  # legacy MINOR -> LOW
    assert findings[3].issue_type == "BUG"


def test_sonar_hotspots_and_qualitygate(tmp_path: Path) -> None:
    """Kiểm tra đọc sonar-hotspots.json và sonar-qualitygate.json."""
    hotspots_file = tmp_path / "sonar-hotspots.json"
    hotspots_file.write_text(
        json.dumps(
            {
                "hotspots": [
                    {
                        "ruleKey": "python:S4507",
                        "vulnerabilityProbability": "HIGH",
                        "component": "proj:services/recommendationservice/server.py",
                        "line": 55,
                        "message": "Debug feature enabled",
                        "status": "TO_REVIEW",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    hotspots = parse_sonar_hotspots(hotspots_file)
    assert len(hotspots) == 1
    assert hotspots[0].source == "sonar-hotspot"
    assert hotspots[0].category == "hotspot"
    assert hotspots[0].severity == "HIGH"
    assert hotspots[0].location == "services/recommendationservice/server.py:55"

    qg_file = tmp_path / "sonar-qualitygate.json"
    qg_file.write_text(
        json.dumps({"projectStatus": {"status": "ERROR", "conditions": [{"metricKey": "new_security_rating"}]}}),
        encoding="utf-8",
    )
    qg = parse_sonar_qualitygate(qg_file)
    assert qg.status == "ERROR"
    assert len(qg.conditions) == 1


def test_load_all_reports_on_samples_dir() -> None:
    """Đọc thử toàn bộ bộ dữ liệu mẫu trong ai-analyzer/samples/."""
    samples_dir = ANALYZER_DIR / "samples"
    parsed = load_all_reports(samples_dir)

    assert parsed.trivy_files_found == 2
    assert parsed.quality_gate.status == "ERROR"
    # 5 vuln (frontend) + 5 vuln (recommendationservice) + 4 sonar issues + 2 hotspots = 16 findings
    assert len(parsed.findings) == 16
