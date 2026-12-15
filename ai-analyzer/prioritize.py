"""
prioritize.py — Gộp trùng CVE giữa các service, chấm điểm ưu tiên bằng quy tắc cố định và chọn Top N.

Nguyên tắc thiết kế (mục 1 & 4.3 file 02):
- Việc xếp hạng do CODE thực hiện bằng công thức xác định (deterministic), KHÔNG giao cho AI.
- Công thức điểm ưu tiên cố định:
    điểm = trọng số mức độ (CRITICAL 100, HIGH 70, MEDIUM 40, LOW 10, INFO 0)
         + 15 nếu đã có bản vá (sửa được ngay)
         + 10 nếu là Sonar issue loại VULNERABILITY
         + 5  nếu xuất hiện ở nhiều service
- Gộp các CVE trùng nhau giữa 2 image thành 1 mục, `services` chứa danh sách cả hai.
"""

from __future__ import annotations

from dataclasses import replace

from parsers import SEVERITY_RANK, Finding

# Trọng số điểm theo mức độ nghiêm trọng (cố định theo hợp đồng mục 4.3)
SEVERITY_WEIGHTS: dict[str, int] = {
    "CRITICAL": 100,
    "HIGH": 70,
    "MEDIUM": 40,
    "LOW": 10,
    "INFO": 0,
}

BONUS_HAS_FIX = 15
BONUS_SONAR_VULNERABILITY = 10
BONUS_MULTI_SERVICE = 5


def _merge_unique(items: list[str], extra: list[str]) -> list[str]:
    """Gộp 2 danh sách chuỗi, giữ nguyên thứ tự xuất hiện và loại trùng."""
    seen = set(items)
    merged = list(items)
    for item in extra:
        if item and item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


def _merge_trivy_findings(existing: Finding, incoming: Finding) -> Finding:
    """Gộp 2 finding Trivy có cùng CVE ID (ví dụ xuất hiện trên cả frontend và recommendationservice)."""
    # Chọn mức độ nghiêm trọng cao hơn nếu 2 nguồn báo khác nhau
    severity = (
        incoming.severity
        if SEVERITY_RANK.get(incoming.severity, 0) > SEVERITY_RANK.get(existing.severity, 0)
        else existing.severity
    )

    services = _merge_unique(existing.services, incoming.services)

    # Gộp location nếu khác nhau để dev thấy đủ cả 2 image/gói bị ảnh hưởng
    locations = _merge_unique(
        [loc.strip() for loc in existing.location.split(";")],
        [loc.strip() for loc in incoming.location.split(";")],
    )
    location = "; ".join(locations)

    # Gộp phiên bản vá nếu cả hai đều có bản vá khác nhau (vd: alpine vs debian)
    fixes = _merge_unique(
        [f.strip() for f in (existing.fix or "").split(",") if f.strip()],
        [f.strip() for f in (incoming.fix or "").split(",") if f.strip()],
    )
    fix = ", ".join(fixes) if fixes else None

    title = existing.title or incoming.title

    return replace(
        existing,
        severity=severity,
        title=title,
        location=location,
        fix=fix,
        services=services,
    )


def deduplicate_findings(findings: list[Finding]) -> list[Finding]:
    """
    Gộp trùng các CVE từ Trivy theo `id` (CVE ID).
    Với Sonar issue / hotspot, giữ nguyên từng vị trí (chỉ bỏ bản sao y hệt source+id+location).
    """
    trivy_by_id: dict[str, Finding] = {}
    others_by_key: dict[tuple[str, str, str], Finding] = {}
    result_order: list[tuple[str, str | tuple[str, str, str]]] = []

    for f in findings:
        if f.source == "trivy":
            if f.id in trivy_by_id:
                trivy_by_id[f.id] = _merge_trivy_findings(trivy_by_id[f.id], f)
            else:
                trivy_by_id[f.id] = replace(f, services=list(f.services))
                result_order.append(("trivy", f.id))
        else:
            key = (f.source, f.id, f.location)
            if key not in others_by_key:
                others_by_key[key] = replace(f, services=list(f.services))
                result_order.append(("other", key))

    deduped: list[Finding] = []
    for kind, key in result_order:
        if kind == "trivy":
            deduped.append(trivy_by_id[key])  # type: ignore[index]
        else:
            deduped.append(others_by_key[key])  # type: ignore[index]
    return deduped


def calculate_score(finding: Finding) -> int:
    """Tính điểm ưu tiên cho một Finding theo đúng công thức mục 4.3."""
    score = SEVERITY_WEIGHTS.get(finding.severity.upper(), 0)

    if finding.fix:
        score += BONUS_HAS_FIX

    if finding.source == "sonar-issue" and finding.issue_type == "VULNERABILITY":
        score += BONUS_SONAR_VULNERABILITY

    if len(finding.services) > 1:
        score += BONUS_MULTI_SERVICE

    return score


def prioritize_findings(
    findings: list[Finding],
    max_findings: int = 20,
) -> tuple[list[Finding], list[Finding]]:
    """
    Gộp trùng → chấm điểm → sắp xếp giảm dần theo điểm ưu tiên → cắt Top N.

    Trả về:
        (all_scored, top_n):
        - all_scored: toàn bộ finding sau khi gộp trùng và chấm điểm (dùng để thống kê Mục 1 & 2)
        - top_n: danh sách tối đa `max_findings` vấn đề ưu tiên nhất (dùng cho Mục 3 và gửi AI)
    """
    deduped = deduplicate_findings(findings)

    scored: list[Finding] = []
    for f in deduped:
        scored.append(replace(f, score=calculate_score(f)))

    # Sắp xếp giảm dần theo score, sau đó theo severity, rồi cố định theo id + location
    scored.sort(
        key=lambda f: (
            -f.score,
            -SEVERITY_RANK.get(f.severity, 0),
            f.id,
            f.location,
        )
    )

    limit = max(0, max_findings)
    return scored, scored[:limit]
