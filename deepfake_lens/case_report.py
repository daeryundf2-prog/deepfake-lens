from __future__ import annotations

import mimetypes
from datetime import datetime, timezone
from pathlib import Path

from .case_report_artifacts import build_case_report_artifact_paths
from .case_report_core_values import _artifact_map, _audio_limitations, _audio_next_checks, _bounded_threshold, _case_contract, _compact_audio, _compact_scan, _compact_video, _dedupe, _dict_value, _display_path, _media_kind, _redaction_policy, _scan_limitations, _scan_next_checks, _should_scan_target, _stable_case_hash, _string_list, _video_limitations, _video_next_checks, _write_json
from .case_report_evidence_basis import build_evidence_basis_summary
from .case_report_evidence_cards import _case_verdict, _evidence_cards
from .case_report_explanation import attach_case_explanation
from .case_report_honesty import build_claim_honesty
from .case_report_media import _audio_case_payload, _scan_target, _video_case_payload
from . import case_report_render as _case_report_render
from .case_report_source_media import _copy_original_media, _reproduce_command
from .claims import build_claim_policy_report
from .core import DEFAULT_MAX_FILES, scan_to_json
from .evaluate import evaluate_dataset as _evaluate_dataset
from .pixel import DEFAULT_PIXEL_MAX_SIDE
from .report_consistency_w10 import attach_claim_consistency
from .reproducibility import build_path_fingerprint, write_reproducibility_package

CASE_REPORT_VERSION = "deepfake-lens-case-report-v1"
DEFAULT_REPORT_THRESHOLD = 67

__all__ = ["build_case_report", "write_case_report_html", "write_case_report_json", "write_case_report_markdown"]

write_case_report_html = _case_report_render.write_case_report_html
write_case_report_json = _case_report_render.write_case_report_json
write_case_report_markdown = _case_report_render.write_case_report_markdown

evaluate_dataset = _evaluate_dataset

def build_case_report(
    target: Path | str,
    *,
    artifact_root: Path | str,
    pixel_mode: str = "deep",
    pixel_max_side: int = DEFAULT_PIXEL_MAX_SIDE,
    model_path: Path | str | None = None,
    video_sample_seconds: float = 2.0,
    threshold: int = DEFAULT_REPORT_THRESHOLD,
    workers: int = 1,
    max_files: int = DEFAULT_MAX_FILES,
    extract_videos: bool = True,
    redact_paths: bool = False,
    strict_redaction: bool = False,
    include_original_media: bool = False,
) -> dict[str, object]:
    target_path = Path(target)
    artifact_path = Path(artifact_root)
    bounded_threshold = _bounded_threshold(threshold)
    artifact_path.mkdir(parents=True, exist_ok=True)
    target_fingerprint = build_path_fingerprint(target_path)
    case_id = f"dfl-case-{_stable_case_hash(target_fingerprint)[:12]}"
    report_paths = build_case_report_artifact_paths(artifact_path)

    scan_payload: dict[str, object] = {}
    scan_error = ""
    if _should_scan_target(target_path):
        try:
            summary, items = _scan_target(
                target_path,
                pixel_mode=pixel_mode,
                pixel_max_side=pixel_max_side,
                model_path=Path(model_path) if model_path else None,
                heatmap_root=report_paths.heatmap_root,
                workers=workers,
                max_files=max_files,
            )
            scan_payload = scan_to_json(summary, items)
            _write_json(report_paths.scan, scan_payload)
        except OSError as exc:
            scan_error = str(exc)

    video_payload = _video_case_payload(
        target_path,
        frame_root=report_paths.frame_root,
        plan_path=report_paths.video_plan,
        manifest_path=report_paths.video_manifest,
        scan_path=report_paths.video_scan,
        eval_path=report_paths.video_eval,
        report_path=report_paths.video_report,
        pixel_mode=pixel_mode,
        pixel_max_side=pixel_max_side,
        model_path=Path(model_path) if model_path else None,
        sample_every_seconds=video_sample_seconds,
        threshold=bounded_threshold,
        workers=workers,
        max_files=max_files,
        extract_videos=extract_videos,
    )
    audio_payload = _audio_case_payload(
        target_path,
        artifact_root=artifact_path / "audio",
        report_path=report_paths.audio_report,
        model_path=Path(model_path) if model_path else None,
        segment_seconds=video_sample_seconds,
        threshold=bounded_threshold,
        extract_video_audio_tracks=extract_videos,
    )
    copied_originals = _copy_original_media(target_path, report_paths.original_media_root) if include_original_media else []
    source_media_policy: dict[str, object] = {
        "include_original_media": include_original_media,
        "mode": "copied_to_artifact_root" if include_original_media else "hashes_only",
        "copied_originals": copied_originals,
        "notes": [
            "Default shareable reports record source hashes and derived artifacts without copying original media.",
            "Original files are copied only when include_original_media is explicitly enabled.",
        ],
    }

    evidence_cards = _evidence_cards(scan_payload, video_payload, audio_payload, threshold=bounded_threshold)
    claim_policy = build_claim_policy_report(
        scan_path=report_paths.scan if scan_payload else report_paths.video_scan if video_payload.get("scan") else None,
        eval_path=report_paths.video_eval if video_payload.get("eval") else None,
    )
    verdict = _case_verdict(evidence_cards, claim_policy, threshold=bounded_threshold)
    claim_strength = _dict_value(claim_policy.get("claim_strength"))
    claim_level = str(claim_strength.get("level", claim_policy.get("max_allowed_level", "none")))
    claim_evidence_basis = _dict_value(claim_policy.get("evidence_basis"))
    claim_limitations = _string_list(claim_policy.get("limitations"))
    claim_recommended_wording = _string_list(claim_policy.get("recommended_wording"))
    artifacts = _artifact_map(
        scan_artifact=report_paths.scan if scan_payload else None,
        video_plan_artifact=report_paths.video_plan if video_payload.get("plan") else None,
        video_manifest_artifact=report_paths.video_manifest if video_payload.get("manifest") else None,
        video_scan_artifact=report_paths.video_scan if video_payload.get("scan") else None,
        video_eval_artifact=report_paths.video_eval if video_payload.get("eval") else None,
        video_report_artifact=report_paths.video_report if video_payload.get("report") else None,
        audio_report_artifact=report_paths.audio_report if audio_payload else None,
        repro_artifact=report_paths.repro,
        frame_root=report_paths.frame_root if video_payload.get("plan") else None,
        heatmap_root=report_paths.heatmap_root if report_paths.heatmap_root.exists() else None,
        original_media_root=report_paths.original_media_root if copied_originals else None,
    )
    limitations = _dedupe(
        [
            "이 보고서는 로컬 triage 결과이며 법적 확정 판정이 아닙니다.",
            "메타데이터는 위조 또는 제거될 수 있습니다.",
            "영상 분석은 추출 프레임 기반이며 샘플 간격 밖의 조작 구간을 놓칠 수 있습니다.",
            *_scan_limitations(scan_payload),
            *_video_limitations(video_payload),
            *_audio_limitations(audio_payload),
            *claim_limitations,
        ]
    )
    next_checks = _dedupe(
        [
            *_scan_next_checks(scan_payload),
            *_video_next_checks(video_payload),
            *_audio_next_checks(audio_payload),
            "원본 파일, 생성/편집 이력, 공식 C2PA/SynthID verifier 산출물을 함께 확보하세요.",
        ]
    )
    reproduce_command = _reproduce_command(
        target_path,
        artifact_path,
        pixel_mode,
        model_path,
        video_sample_seconds,
        bounded_threshold,
        include_original_media=include_original_media,
    )
    threshold_basis: dict[str, object] = {
        "threshold": bounded_threshold,
        "source": "case_report_parameter",
        "pixel_mode": pixel_mode,
        "model_path": str(model_path) if model_path else "",
    }
    payload: dict[str, object] = {
        "version": CASE_REPORT_VERSION,
        "schema": _case_contract("build_case_report_schema"),
        "case_id": case_id,
        "redact_paths": redact_paths,
        "strict_redaction": strict_redaction,
        "redaction_policy": _redaction_policy(redact_paths=redact_paths, strict_redaction=strict_redaction),
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "target": {
            **target_fingerprint,
            "display_path": _display_path(target_path, redact=redact_paths, strict=strict_redaction),
            "media_kind": _media_kind(target_path),
            "mime_type": mimetypes.guess_type(str(target_path))[0] or "",
        },
        "analysis": {
            "pixel_mode": pixel_mode,
            "pixel_max_side": pixel_max_side,
            "model_path": str(model_path) if model_path else "",
            "video_sample_seconds": video_sample_seconds,
            "threshold": bounded_threshold,
            "scan_error": scan_error,
        },
        "verdict": verdict,
        "evidence_cards": evidence_cards,
        "file_evidence": _case_contract(
            "build_case_file_evidence",
            target_path,
            scan_payload=scan_payload,
            video_payload=video_payload,
            audio_payload=audio_payload,
            claim_level=claim_level,
            threshold_basis=threshold_basis,
            model_profile_version=Path(model_path).name if model_path else "local-default",
            limitations=limitations,
            reproduce_command=reproduce_command,
            redact_paths=redact_paths,
            strict_redaction=strict_redaction,
        ),
        "artifacts": artifacts,
        "evidence_package_manifest": _case_contract(
            "build_evidence_package_manifest",
            artifact_path,
            artifacts=artifacts,
            target=target_path,
            source_media_policy=source_media_policy,
        ),
        "scan": _compact_scan(scan_payload),
        "video": _compact_video(video_payload),
        "audio": _compact_audio(audio_payload),
        "claim_policy": claim_policy,
        "claim_strength": claim_strength,
        "claim_level": claim_level,
        "evidence_basis": claim_evidence_basis,
        "recommended_wording": claim_recommended_wording,
        "source_media_policy": source_media_policy,
        "limitations": limitations,
        "next_checks": next_checks,
    }
    payload["claim_honesty"] = build_claim_honesty(payload)
    attach_case_explanation(payload)
    payload["evidence_basis_summary"] = build_evidence_basis_summary(payload)
    artifact_paths = [Path(value) for value in artifacts.values() if isinstance(value, str) and value and value != str(report_paths.repro)]
    repro = write_reproducibility_package(
        report_paths.repro,
        command=reproduce_command,
        inputs=[target_path, *([Path(model_path)] if model_path else [])],
        artifacts=artifact_paths,
    )
    payload["reproducibility"] = {
        "path": str(report_paths.repro),
        "run_id": repro.get("run_id", ""),
        "hashes": repro.get("hashes", {}),
        "git": repro.get("git", {}),
    }
    payload["evidence_package_manifest"] = _case_contract(
        "build_evidence_package_manifest",
        artifact_path,
        artifacts=artifacts,
        target=target_path,
        source_media_policy=source_media_policy,
    )
    attach_claim_consistency(payload)
    return payload
