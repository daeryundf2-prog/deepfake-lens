from __future__ import annotations

from .cli_shared import *
from .cli_value_parsers import _pixel_score_text, _pixel_top_experts

def _print_table(summary, items: list[ScanItem], *, include_low: bool) -> None:
    cap_note = " (cap reached)" if summary.capped else ""
    print(
        f"Scanned {summary.total} files{cap_note}: "
        f"high={summary.high}, medium={summary.medium}, unknown={summary.unknown}, "
        f"low={summary.low}, unsupported/failed={summary.unsupported_or_failed}, "
        f"duplicates={summary.duplicates}, skipped={summary.skipped}, cached={summary.cached}"
    )
    print("참고용 선별 결과입니다. 메타데이터가 없으면 '출처 단서 없음'으로 남깁니다.")
    print()
    print(f"{'risk':<12} {'score':>5} {'pixel':>5} {'source':<28} {'kind':<6} file")
    print("-" * 100)
    visible = [item for item in items if include_low or _is_priority_row(item)]
    if not visible:
        print("우선 검토할 후보가 없습니다. --include-low 로 전체 행을 볼 수 있습니다.")
        return
    for item in visible:
        if item.result:
            risk = item.result.band_label
            score = str(item.result.score)
            pixel = _pixel_score_text(item)
            source = item.result.source_guess.label[:27]
            reason = item.result.signals[0].title if item.result.signals else "강한 의심 신호 없음"
        else:
            risk = item.status
            score = "-"
            pixel = "-"
            source = "-"
            reason = item.error or ""
        print(f"{risk:<12} {score:>5} {pixel:>5} {source:<28} {item.kind:<6} {item.path}  # {reason}")


def _print_dataset_sources(payload: dict[str, object]) -> None:
    sources = payload.get("sources", [])
    print(f"Dataset sources: {payload.get('count', 0)} researched_at={payload.get('researched_at', '')}")
    print("대용량/라이선스 이슈 때문에 자동 다운로드하지 않습니다. 출처별 약관 수락, checksum, manifest를 먼저 남기세요.")
    verification = payload.get("verification")
    if isinstance(verification, dict):
        summary = verification.get("summary", {})
        if isinstance(summary, dict):
            print(
                "verification: "
                f"reachable={summary.get('reachable', 0)}, gated={summary.get('gated', 0)}, "
                f"missing={summary.get('missing', 0)}, warning={summary.get('warning', 0)}, "
                f"timeout={summary.get('timeout', 0)}, error={summary.get('error', 0)}, "
                f"source_health_passed={summary.get('source_health_passed', 0)}, "
                f"claimable={summary.get('claimable', 0)}, "
                f"acquisition_required={summary.get('acquisition_required', 0)}"
            )
    acquisition = payload.get("acquisition_plan")
    if isinstance(acquisition, dict):
        print(
            "acquisition-plan: "
            f"sources={acquisition.get('source_count', 0)}, "
            "gates=terms/license/checksums/manifest/audit/splits/benchmark"
        )
    scaffold = payload.get("benchmark_scaffold")
    if isinstance(scaffold, dict):
        support = scaffold.get("support_summary", {})
        if isinstance(support, dict):
            print(
                "benchmark-scaffold: "
                f"comes_out={support.get('comes_out_count', 0)}, "
                f"does_not_come_out={support.get('does_not_come_out_count', 0)}"
            )
    print()
    print(f"{'priority':<15} {'modalities':<18} {'access':<22} key")
    print("-" * 92)
    for row in sources if isinstance(sources, list) else []:
        if not isinstance(row, dict):
            continue
        modalities = ",".join(str(value) for value in row.get("modalities", []))
        print(f"{str(row.get('priority', '')):<15} {modalities:<18} {str(row.get('access', '')):<22} {row.get('key', '')}")
        print(f"  {row.get('name', '')}")
        print(f"  {row.get('url', '')}")


def _print_ai_source_profiles(payload: AISourceAttributionMethodsReport | AISourceProfilesReport) -> None:
    profiles = payload.get("profiles", [])
    print(f"AI source profiles: {payload.get('count', 0)}")
    print("메타데이터/사이드카/직접 언급 단서로 사용 AI를 추정합니다. 단서 없이는 특정 AI로 확정하지 않습니다.")
    print()
    print(f"{'media':<16} {'family':<28} key")
    print("-" * 92)
    for row in profiles if isinstance(profiles, list) else []:
        if not isinstance(row, dict):
            continue
        media = ",".join(str(value) for value in row.get("media", []))
        print(f"{media:<16} {str(row.get('family', '')):<28} {row.get('key', '')}")
        print(f"  {row.get('label', '')}")
        checks = row.get("provenance_checks", [])
        if isinstance(checks, list) and checks:
            print(f"  checks: {', '.join(str(item) for item in checks[:3])}")


def _print_ai_source_attribution_methods(payload: AISourceAttributionMethodsReport | AISourceProfilesReport) -> None:
    methods = payload.get("methods", [])
    print(f"AI source attribution methods: {payload.get('count', 0)}")
    print("생성 모델/서비스를 찾는 증거 경로입니다. claim은 provenance와 검증 품질에 맞춰 제한합니다.")
    print()
    print(f"{'media':<16} {'evidence':<30} key")
    print("-" * 96)
    for row in methods if isinstance(methods, list) else []:
        if not isinstance(row, dict):
            continue
        media = ",".join(str(value) for value in row.get("media", []))
        print(f"{media:<16} {str(row.get('evidence_type', '')):<30} {row.get('key', '')}")
        print(f"  {row.get('label', '')}")
        print(f"  confidence: {row.get('confidence_band', '')}")
        print(f"  boundary: {row.get('claim_boundary', '')}")


def _is_priority_row(item: ScanItem) -> bool:
    if item.status != "analyzed" or not item.result:
        return False
    return item.result.band in {RiskBand.HIGH, RiskBand.MEDIUM, RiskBand.UNKNOWN}


def _write_csv(path: Path, items: list[ScanItem]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "path",
                "kind",
                "status",
                "score",
                "risk",
                "pixel_score",
                "pixel_confidence",
                "pixel_model",
                "pixel_fusion",
                "pixel_top_experts",
                "external_model",
                "external_model_score",
                "heatmap_path",
                "source_attribution",
                "content_class",
                "content_provenance_status",
                "evidence_panel",
                "timeline_status",
                "software_trace_count",
                "sha256",
                "video_metadata_available",
                "source",
                "source_confidence",
                "top_signal",
                "error",
            ]
        )
        for item in items:
            result = item.result
            pixel = result.pixel_analysis if result else None
            model = result.model_analysis if result else None
            writer.writerow(
                [
                    item.path,
                    item.kind,
                    item.status,
                    result.score if result else "",
                    result.band_label if result else "",
                    pixel.score if pixel and pixel.available else "",
                    pixel.confidence if pixel and pixel.available else "",
                    pixel.model if pixel and pixel.available else "",
                    pixel.fusion if pixel and pixel.available else "",
                    _pixel_top_experts(pixel) if pixel and pixel.available else "",
                    model.model if model and model.available else "",
                    model.score if model and model.available else "",
                    pixel.heatmap_path if pixel and pixel.heatmap_path else "",
                    result.source_attribution_label if result else "",
                    result.content_class if result else "",
                    result.content_provenance.get("status", "") if result else "",
                    result.evidence_panel.get("overall", "") if result else "",
                    result.timeline_consistency.get("status", "") if result else "",
                    result.software_traces.get("trace_count", "") if result else "",
                    result.file_integrity.get("sha256", "") if result else "",
                    result.video_metadata.get("available", "") if result else "",
                    result.source_guess.label if result else "",
                    result.source_guess.confidence.value if result else "",
                    result.signals[0].title if result and result.signals else "",
                    item.error or "",
                ]
            )
