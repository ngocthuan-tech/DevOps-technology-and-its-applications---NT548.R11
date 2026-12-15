"""
parsers.py — Đọc và chuẩn hóa báo cáo JSON từ Trivy và SonarCloud về định dạng Finding chung.

Nguyên tắc thiết kế:
- File đầu vào nào cũng có thể thiếu, rỗng, hoặc chứa trường null (ví dụ khi job trước fail sớm).
- Parser KHÔNG BAO GIỜ crash vì thiếu file hay dữ liệu rỗng; trả về danh sách rỗng hoặc trạng thái mặc định.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

# Thứ tự mức độ từ thấp đến cao để chọn mức cao nhất khi Sonar có nhiều impacts
SEVERITY_RANK: dict[str, int] = {
    "INFO": 0,
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
    "CRITICAL": 4,
}

# Quy đổi severity cho Sonar kiểu mới (trường impacts[].severity)
SONAR_IMPACT_MAP: dict[str, str] = {
    "BLOCKER": "CRITICAL",
    "HIGH": "HIGH",
    "MEDIUM": "MEDIUM",
    "LOW": "LOW",
    "INFO": "INFO",
}

# Quy đổi severity cho Sonar kiểu cũ (trường severity khi không có impacts)
SONAR_LEGACY_MAP: dict[str, str] = {
    "BLOCKER": "CRITICAL",
    "CRITICAL": "HIGH",
    "MAJOR": "MEDIUM",
    "MINOR": "LOW",
    "INFO": "INFO",
}

# Các mức độ hợp lệ của Trivy (UNKNOWN được đổi thành LOW theo mục 4.3)
TRIVY_SEVERITY_MAP: dict[str, str] = {
    "CRITICAL": "CRITICAL",
    "HIGH": "HIGH",
    "MEDIUM": "MEDIUM",
    "LOW": "LOW",
    "INFO": "INFO",
    "UNKNOWN": "LOW",
}


@dataclass
class Finding:
    """Định dạng chuẩn hóa chung cho mọi vấn đề bảo mật từ Trivy và SonarCloud."""

    source: str  # "trivy" | "sonar-issue" | "sonar-hotspot"
    id: str  # CVE-2021-33503 | python:S5332 ...
    severity: str  # CRITICAL | HIGH | MEDIUM | LOW | INFO
    title: str
    location: str  # "image recommendationservice · urllib3 1.26.4" | "services/frontend/handlers.go:42"
    fix: str | None  # phiên bản đã vá (Trivy) hoặc None
    category: str  # "dependency" | "code" | "hotspot"
    services: list[str]  # ["recommendationservice"], ["frontend", "recommendationservice"] nếu trùng CVE
    score: int = 0  # do prioritize.py tính
    issue_type: str | None = None  # loại issue của Sonar: VULNERABILITY | BUG | CODE_SMELL (dùng để cộng +10 điểm)


@dataclass
class QualityGateStatus:
    """Trạng thái SonarCloud Quality Gate đọc từ sonar-qualitygate.json."""

    status: str = "NONE"  # "OK" | "ERROR" | "NONE"
    conditions: list[dict] = field(default_factory=list)


@dataclass
class ParsedReports:
    """Gói toàn bộ kết quả đọc được từ thư mục --reports-dir."""

    findings: list[Finding] = field(default_factory=list)
    quality_gate: QualityGateStatus = field(default_factory=QualityGateStatus)
    trivy_files_found: int = 0


def _load_json(path: Path) -> dict | None:
    """Đọc file JSON an toàn. Trả về None nếu file thiếu, rỗng, hỏng cú pháp hoặc không phải dict."""
    if not path.is_file():
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _clean_sonar_component(component: str | None) -> str:
    """Bỏ tiền tố project key trong component của Sonar (vd: 'proj:services/frontend/a.go' -> 'services/frontend/a.go')."""
    if not component:
        return "unknown"
    if ":" in component:
        return component.split(":", 1)[1]
    return component


def _extract_service_from_path(file_path: str) -> list[str]:
    """Suy ra tên service từ đường dẫn file kiểu 'services/<tên-service>/...'."""
    normalized = file_path.replace("\\", "/").lstrip("/")
    parts = normalized.split("/")
    if len(parts) >= 2 and parts[0] == "services" and parts[1]:
        return [parts[1]]
    return []


def _format_sonar_location(component: str | None, line: int | None) -> tuple[str, list[str]]:
    """Tạo chuỗi location chuẩn 'path:line' (hoặc 'path' nếu không có số dòng) và danh sách service liên quan."""
    rel_path = _clean_sonar_component(component)
    services = _extract_service_from_path(rel_path)
    if line is not None:
        return f"{rel_path}:{line}", services
    return rel_path, services


def _map_sonar_issue_severity(issue: dict) -> str:
    """
    Quy đổi mức độ của Sonar issue theo đúng mục 4.3:
    1. Ưu tiên impacts[].severity (kiểu mới). Nếu có nhiều impact thì lấy mức cao nhất.
    2. Nếu không có impacts thì fallback sang trường severity kiểu cũ.
    """
    impacts = issue.get("impacts") or []
    if isinstance(impacts, list) and impacts:
        mapped_levels: list[str] = []
        for impact in impacts:
            if not isinstance(impact, dict):
                continue
            raw_sev = str(impact.get("severity", "")).upper()
            if raw_sev in SONAR_IMPACT_MAP:
                mapped_levels.append(SONAR_IMPACT_MAP[raw_sev])
        if mapped_levels:
            return max(mapped_levels, key=lambda s: SEVERITY_RANK.get(s, 0))

    legacy = str(issue.get("severity", "")).upper()
    return SONAR_LEGACY_MAP.get(legacy, "LOW")


def parse_trivy(path: Path, service_name: str | None = None) -> list[Finding]:
    """Đọc một file trivy-<service>.json và trả về danh sách Finding."""
    data = _load_json(path)
    if not data:
        return []

    # Nếu không truyền tên service, tự tách từ tên file: trivy-frontend.json -> frontend
    if not service_name:
        stem = path.stem  # vd: "trivy-frontend"
        service_name = stem[len("trivy-") :] if stem.startswith("trivy-") else stem

    findings: list[Finding] = []
    results = data.get("Results") or []
    if not isinstance(results, list):
        return []

    for result in results:
        if not isinstance(result, dict):
            continue
        # Bẫy hay gặp: Trivy trả về "Vulnerabilities": null khi layer sạch → phải dùng `or []`
        vulns = result.get("Vulnerabilities") or []
        if not isinstance(vulns, list):
            continue

        for vuln in vulns:
            if not isinstance(vuln, dict):
                continue
            vuln_id = str(vuln.get("VulnerabilityID") or "").strip()
            if not vuln_id:
                continue

            pkg_name = str(vuln.get("PkgName") or "unknown").strip()
            installed = str(vuln.get("InstalledVersion") or "").strip()
            raw_fix = str(vuln.get("FixedVersion") or "").strip()
            fix = raw_fix if raw_fix else None

            raw_sev = str(vuln.get("Severity") or "UNKNOWN").upper()
            severity = TRIVY_SEVERITY_MAP.get(raw_sev, "LOW")

            title = str(vuln.get("Title") or vuln.get("Description") or vuln_id).strip()
            pkg_info = f"{pkg_name} {installed}".strip()
            location = f"image {service_name} · {pkg_info}"

            findings.append(
                Finding(
                    source="trivy",
                    id=vuln_id,
                    severity=severity,
                    title=title,
                    location=location,
                    fix=fix,
                    category="dependency",
                    services=[service_name],
                )
            )

    return findings


def parse_sonar_issues(path: Path) -> list[Finding]:
    """Đọc sonar-issues.json (kết quả API /api/issues/search) thành danh sách Finding."""
    data = _load_json(path)
    if not data:
        return []

    issues = data.get("issues") or []
    if not isinstance(issues, list):
        return []

    findings: list[Finding] = []
    for issue in issues:
        if not isinstance(issue, dict):
            continue
        rule = str(issue.get("rule") or "unknown-rule").strip()
        severity = _map_sonar_issue_severity(issue)
        message = str(issue.get("message") or rule).strip()
        location, services = _format_sonar_location(issue.get("component"), issue.get("line"))
        issue_type = str(issue.get("type") or "").upper() or None

        findings.append(
            Finding(
                source="sonar-issue",
                id=rule,
                severity=severity,
                title=message,
                location=location,
                fix=None,
                category="code",
                services=services,
                issue_type=issue_type,
            )
        )

    return findings


def parse_sonar_hotspots(path: Path) -> list[Finding]:
    """Đọc sonar-hotspots.json (kết quả API /api/hotspots/search) thành danh sách Finding."""
    data = _load_json(path)
    if not data:
        return []

    hotspots = data.get("hotspots") or []
    if not isinstance(hotspots, list):
        return []

    findings: list[Finding] = []
    for hotspot in hotspots:
        if not isinstance(hotspot, dict):
            continue
        rule_key = str(hotspot.get("ruleKey") or hotspot.get("key") or "unknown-hotspot").strip()
        raw_prob = str(hotspot.get("vulnerabilityProbability") or "LOW").upper()
        severity = raw_prob if raw_prob in {"HIGH", "MEDIUM", "LOW"} else "LOW"
        message = str(hotspot.get("message") or rule_key).strip()
        location, services = _format_sonar_location(hotspot.get("component"), hotspot.get("line"))

        findings.append(
            Finding(
                source="sonar-hotspot",
                id=rule_key,
                severity=severity,
                title=message,
                location=location,
                fix=None,
                category="hotspot",
                services=services,
            )
        )

    return findings


def parse_sonar_qualitygate(path: Path) -> QualityGateStatus:
    """Đọc sonar-qualitygate.json (API /api/qualitygates/project_status)."""
    data = _load_json(path)
    if not data:
        return QualityGateStatus(status="NONE", conditions=[])

    project_status = data.get("projectStatus")
    if not isinstance(project_status, dict):
        return QualityGateStatus(status="NONE", conditions=[])

    raw_status = str(project_status.get("status") or "NONE").upper()
    status = raw_status if raw_status in {"OK", "ERROR", "NONE"} else "NONE"
    conditions = project_status.get("conditions") or []
    if not isinstance(conditions, list):
        conditions = []

    return QualityGateStatus(status=status, conditions=conditions)


def load_all_reports(reports_dir: str | Path) -> ParsedReports:
    """
    Quét toàn bộ thư mục --reports-dir:
    - Mọi file trivy-*.json (trivy-frontend.json, trivy-recommendationservice.json, ...)
    - sonar-issues.json
    - sonar-hotspots.json
    - sonar-qualitygate.json
    """
    directory = Path(reports_dir)
    if not directory.is_dir():
        return ParsedReports()

    all_findings: list[Finding] = []

    # Đọc mọi file trivy-*.json theo thứ tự tên file để kết quả luôn xác định (deterministic)
    trivy_files = sorted(directory.glob("trivy-*.json"))
    for trivy_file in trivy_files:
        all_findings.extend(parse_trivy(trivy_file))

    all_findings.extend(parse_sonar_issues(directory / "sonar-issues.json"))
    all_findings.extend(parse_sonar_hotspots(directory / "sonar-hotspots.json"))
    quality_gate = parse_sonar_qualitygate(directory / "sonar-qualitygate.json")

    return ParsedReports(
        findings=all_findings,
        quality_gate=quality_gate,
        trivy_files_found=len(trivy_files),
    )
