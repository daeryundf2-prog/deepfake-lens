from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Final

from deepfake_lens.benchmark_matrix import (
    attach_benchmark_matrix,
    lane_claim_ceiling,
    matrix_lane,
    model_coverage_summary,
    quality_gate_with_issue,
    row_limitations,
    signal_contributions,
)
from .evaluate import evaluate_dataset, evaluate_robustness_dataset
from .fusion_types import FusionProfile
from .image_detector_candidate_claims import ImageClaimEvidenceBoundaries, ImageMetricValue
from .image_detector_candidates import image_claim_evidence_boundaries
from .performance_metrics import (
    files_per_second,
    media_duration_from_eval_rows,
    media_duration_per_second,
    skipped_count_from_eval_rows,
    timeout_count_from_eval_rows,
)


WEAK_FAMILY_RECALL_LABELS: Final[tuple[str, ...]] = (
    "CycleGAN",
    "GLIDE",
    "WhichFaceIsReal",
    "DALL-E 3",
    "ADM",
    "StarGAN",
    "VQDM",
    "StyleGAN2",
    "DALL-E 2",
    "BigGAN",
)


def run_benchmark(
    root: Path | str,
    *,
    pixel_modes: list[str],
    model_paths: list[Path | None],
    fusion_profile: FusionProfile | None = None,
    manifest_path: Path | None = None,
    calibration_path: Path | None = None,
    robustness: bool = False,
    localization: bool = False,
    max_files: int | None = None,
    auto_threshold: bool = False,
    target_false_positive_rate: float = 0.05,
    split: str | None = None,
) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    evaluator = evaluate_robustness_dataset if robustness else evaluate_dataset
    manifest_metadata = _manifest_record_metadata(Path(root), manifest_path)
    for pixel_mode in pixel_modes:
        for model_path in model_paths or [None]:
            started = time.perf_counter()
            payload = evaluator(
                root,
                pixel_mode=pixel_mode,
                calibration_path=calibration_path,
                model_path=model_path,
                manifest_path=manifest_path,
                fusion_profile=fusion_profile,
                localization=localization,
                max_files=max_files,
                auto_threshold=auto_threshold,
                calibration_target_false_positive_rate=target_false_positive_rate,
                split=split,
            )
            elapsed = max(0.000001, time.perf_counter() - started)
            metrics = _dict_value(payload.get("metrics"))
            eval_rows = [row for row in _list_value(payload.get("items")) if isinstance(row, dict)]
            media_duration = media_duration_from_eval_rows(eval_rows)
            precision = _float_value(metrics.get("precision"))
            recall = _float_value(metrics.get("recall"))
            f1 = 2 * precision * recall / max(1e-12, precision + recall)
            equal_error_rate = _equal_error_rate(payload)
            quality_gate = _quality_gate(
                metrics,
                external_model_coverage=payload.get("external_model_coverage", {}),
                model_path=model_path,
                pixel_mode=pixel_mode,
                threshold=payload.get("threshold"),
                threshold_source=str(payload.get("threshold_source", "")),
                calibration_status=payload.get("calibration_status", {}),
                target_false_positive_rate=target_false_positive_rate,
            )
            model_coverage = model_coverage_summary(payload.get("external_model_coverage", {}), model_path=model_path)
            row_lane = matrix_lane(pixel_mode, model_path, fusion_profile=fusion_profile)
            row_claim_ceiling = lane_claim_ceiling(
                pixel_mode,
                model_path,
                fusion_profile=fusion_profile,
                model_coverage=model_coverage,
            )
            rank_eligible = row_claim_ceiling != "unsupported"
            if not rank_eligible:
                quality_gate = quality_gate_with_issue(quality_gate, "unsupported_model_profile", status="unsupported")
            row = {
                "name": _benchmark_name(pixel_mode, model_path),
                "profile_id": _profile_id(model_path),
                "matrix_lane": row_lane,
                "ensemble_lane": _ensemble_lane(pixel_mode, model_path, fusion_profile=fusion_profile, auto_threshold=auto_threshold),
                "claim_level": _claim_level(quality_gate),
                "lane_claim_ceiling": row_claim_ceiling,
                "rank_eligible": rank_eligible,
                "pixel_mode": pixel_mode,
                "model_path": str(model_path) if model_path else "",
                "external_model_coverage": payload.get("external_model_coverage", {}),
                "model_coverage": model_coverage,
                "benchmark_profile": "robustness" if robustness else "clean",
                "split_filter": split or "",
                "threshold": payload.get("threshold"),
                "active_threshold": payload.get("threshold"),
                "threshold_source": payload.get("threshold_source", ""),
                "target_false_positive_rate": target_false_positive_rate,
                "calibration_path": str(calibration_path) if calibration_path else "",
                "calibration_contract": payload.get("calibration_contract", {}),
                "calibration_status": payload.get("calibration_status", {}),
                "initial_threshold": payload.get("initial_threshold"),
                "calibration_operating_point": payload.get("calibration_operating_point", {}),
                "confidence_intervals": payload.get("confidence_intervals", {}),
                "manual_review": payload.get("manual_review", {}),
                "auto_threshold": auto_threshold,
                "calibration_readiness": payload.get("calibration_readiness", {}),
                "samples": metrics.get("samples", 0),
                "elapsed_seconds": elapsed,
                "files_per_second": files_per_second(_int_value(metrics.get("samples")), elapsed),
                "media_duration_seconds": media_duration,
                "media_duration_per_second": media_duration_per_second(media_duration, elapsed),
                "timeout_count": timeout_count_from_eval_rows(eval_rows),
                "skipped_count": skipped_count_from_eval_rows(eval_rows),
                "accuracy": metrics.get("accuracy", 0.0),
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "false_positive_rate": metrics.get("false_positive_rate", 0.0),
                "false_negative_rate": metrics.get("false_negative_rate", 0.0),
                "auroc": metrics.get("auroc"),
                "average_precision": metrics.get("average_precision"),
                "tpr_at_fpr_1pct": metrics.get("tpr_at_fpr_1pct"),
                "tpr_at_fpr_5pct": metrics.get("tpr_at_fpr_5pct"),
                "tpr_at_fpr_10pct": metrics.get("tpr_at_fpr_10pct"),
                "expected_calibration_error": metrics.get("expected_calibration_error"),
                "equal_error_rate": equal_error_rate,
                "threshold_operating_points": payload.get("threshold_operating_points", []),
                "spoof_metrics": _spoof_metrics(metrics, equal_error_rate),
                "audio_summary": _audio_summary(payload),
                "confusion": payload.get("confusion", {}),
                "localization": payload.get("localization", {}),
                "robustness": payload.get("robustness", {}),
                "robustness_transforms": payload.get("robustness_transforms", []),
                "hard_examples": _hard_examples(payload, manifest_metadata=manifest_metadata),
                "per_source": payload.get("per_source", {}),
                "per_source_label": payload.get("per_source_label", {}),
                "per_generator_calibration": payload.get("per_generator_calibration", {}),
                "source_attribution": payload.get("source_attribution", {}),
                "signal_contributions": signal_contributions(
                    pixel_mode,
                    model_path,
                    fusion_profile=fusion_profile,
                    model_coverage=model_coverage,
                ),
                "limitations": row_limitations(
                    payload,
                    row_lane=row_lane,
                    row_claim_ceiling=row_claim_ceiling,
                    model_coverage=model_coverage,
                    fusion_profile=fusion_profile,
                ),
                "quality_gate": quality_gate,
            }
            rows.append(row)
    sorted_rows = sorted(rows, key=_rank_row)
    payload: dict[str, object] = {
        "version": "benchmark-v1",
        "root": str(Path(root)),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "calibration_path": str(calibration_path) if calibration_path else "",
        "split": split or "",
        "robustness": robustness,
        "localization": localization,
        "fusion_profile": fusion_profile.to_json() if fusion_profile else None,
        "protocol": {
            "profile": "robustness" if robustness else "clean",
            "auto_threshold": auto_threshold,
            "target_false_positive_rate": target_false_positive_rate,
            "ranking": ["auroc", "f1", "false_positive_rate"],
            "required_claim_fields": ["samples", "threshold", "auroc", "average_precision", "tpr_at_fpr_5pct"],
            "notes": [
                "Tiny fixtures are smoke tests only; use held-out clean and transformed datasets for quality claims.",
                "Rows separate local heuristic, external model, and fusion evidence through pixel_mode/model_path/fusion_profile.",
            ],
        },
        "rows": sorted_rows,
        "best": _best(rows),
    }
    attach_benchmark_matrix(payload)
    _attach_image_ensemble_contract(payload)
    return payload


def attach_manifest_validation(payload: dict[str, object], validation: dict[str, object]) -> dict[str, object]:
    claim_ceiling = str(validation.get("claim_ceiling") or "unsupported")
    citations = [str(item) for item in _list_value(validation.get("citation_urls"))]
    source_datasets = _dict_value(validation.get("source_datasets"))
    payload["manifest_validation"] = validation
    payload["claim_ceiling"] = claim_ceiling
    payload["dataset_citations"] = citations
    payload["source_datasets"] = source_datasets
    payload["split_leakage_status"] = str(validation.get("split_leakage_status") or "")
    payload["sample_counts"] = validation.get("sample_counts", {})
    payload["supported_generator_families"] = _supported_generator_families(payload)
    for value in _list_value(payload.get("rows")):
        if not isinstance(value, dict):
            continue
        value["claim_ceiling"] = claim_ceiling
        value["dataset_citations"] = citations
        value["source_datasets"] = source_datasets
        value["split_leakage_status"] = payload["split_leakage_status"]
        value["supported_generator_families"] = payload["supported_generator_families"]
        _downgrade_row_for_manifest_claim(value, claim_ceiling)
    payload["best"] = _best([row for row in _list_value(payload.get("rows")) if isinstance(row, dict)])
    attach_benchmark_matrix(payload)
    _attach_image_ensemble_contract(payload)
    return payload


def write_benchmark(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_benchmark_markdown(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = _list_value(payload.get("rows"))
    lines = [
        "# Deepfake Lens Benchmark",
        "",
        "| name | profile | threshold | source | samples | files/sec | media duration/sec | timeouts | skipped | accuracy | precision | recall | f1 | fpr | auroc | ap | tpr@5%fpr | ece | model coverage | gate |",
        "| --- | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        if not isinstance(row, dict):
            continue
        lines.append(
            "| {name} | {profile} | {threshold} | {threshold_source} | {samples} | {files:.2f} | {media:.2f} | {timeouts} | {skipped} | {accuracy:.4f} | {precision:.4f} | {recall:.4f} | {f1:.4f} | {fpr:.4f} | {auroc} | {ap} | {tpr5} | {ece} | {model_coverage} | {gate} |".format(
                name=row.get("name", ""),
                profile=row.get("benchmark_profile", ""),
                threshold=_int_value(row.get("threshold")),
                threshold_source=row.get("threshold_source", ""),
                samples=_int_value(row.get("samples")),
                files=_float_value(row.get("files_per_second")),
                media=_float_value(row.get("media_duration_per_second")),
                timeouts=_int_value(row.get("timeout_count")),
                skipped=_int_value(row.get("skipped_count")),
                accuracy=_float_value(row.get("accuracy")),
                precision=_float_value(row.get("precision")),
                recall=_float_value(row.get("recall")),
                f1=_float_value(row.get("f1")),
                fpr=_float_value(row.get("false_positive_rate")),
                auroc=_fmt_optional(row.get("auroc")),
                ap=_fmt_optional(row.get("average_precision")),
                tpr5=_fmt_optional(row.get("tpr_at_fpr_5pct")),
                ece=_fmt_optional(row.get("expected_calibration_error")),
                model_coverage=_fmt_coverage(row.get("external_model_coverage")),
                gate=_dict_value(row.get("quality_gate")).get("status", ""),
            )
        )
    _append_per_generator_markdown(lines, rows)
    _append_weak_family_markdown(lines, payload)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _append_per_generator_markdown(lines: list[str], rows: list[object]) -> None:
    entries = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_name = str(row.get("name", ""))
        for label, metrics_value in sorted(_dict_value(row.get("per_source_label")).items()):
            metrics = _dict_value(metrics_value)
            entries.append((row_name, label, metrics))
    if not entries:
        return
    lines.extend(
        [
            "",
            "## Per-Generator Metrics",
            "",
            "| row | source_label | samples | accuracy | recall | fpr | auroc | ap |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row_name, label, metrics in entries:
        lines.append(
            "| {row} | {label} | {samples} | {accuracy:.4f} | {recall:.4f} | {fpr:.4f} | {auroc} | {ap} |".format(
                row=row_name,
                label=label,
                samples=_int_value(metrics.get("samples")),
                accuracy=_float_value(metrics.get("accuracy")),
                recall=_float_value(metrics.get("recall")),
                fpr=_float_value(metrics.get("false_positive_rate")),
                auroc=_fmt_optional(metrics.get("auroc")),
                ap=_fmt_optional(metrics.get("average_precision")),
            )
        )


def _append_weak_family_markdown(lines: list[str], payload: dict[str, object]) -> None:
    weak_family = _dict_value(payload.get("weak_family_recall"))
    entries = [row for row in _list_value(weak_family.get("rows")) if isinstance(row, dict)]
    if not entries:
        return
    lines.extend(
        [
            "",
            "## Weak-Family Recall",
            "",
            "| row | family | source_label | samples | recall | false negatives |",
            "| --- | --- | --- | ---: | ---: | ---: |",
        ]
    )
    for row in entries:
        lines.append(
            "| {row_name} | {family} | {source_label} | {samples} | {recall:.4f} | {false_negative} |".format(
                row_name=row.get("row", ""),
                family=row.get("family", ""),
                source_label=row.get("source_label", ""),
                samples=_int_value(row.get("samples")),
                recall=_float_value(row.get("recall")),
                false_negative=_int_value(row.get("false_negative")),
            )
        )


def write_benchmark_html(path: Path | str, payload: dict[str, object]) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = _list_value(payload.get("rows"))
    table_rows = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        loc = _dict_value(row.get("localization"))
        mean_iou = "-" if loc.get("mean_iou") is None else f"{_float_value(loc.get('mean_iou')):.4f}"
        gate = _dict_value(row.get("quality_gate"))
        model_coverage = _fmt_coverage(row.get("external_model_coverage"))
        table_rows.append(
            "<tr>"
            f"<td>{_escape(str(row.get('name', '')))}</td>"
            f"<td>{_escape(str(row.get('benchmark_profile', '')))}</td>"
            f"<td>{_int_value(row.get('threshold'))}</td>"
            f"<td>{_escape(str(row.get('threshold_source', '')))}</td>"
            f"<td>{_int_value(row.get('samples'))}</td>"
            f"<td>{_float_value(row.get('files_per_second')):.2f}</td>"
            f"<td>{_float_value(row.get('media_duration_per_second')):.2f}</td>"
            f"<td>{_int_value(row.get('timeout_count'))}</td>"
            f"<td>{_int_value(row.get('skipped_count'))}</td>"
            f"<td>{_float_value(row.get('accuracy')):.4f}</td>"
            f"<td>{_float_value(row.get('precision')):.4f}</td>"
            f"<td>{_float_value(row.get('recall')):.4f}</td>"
            f"<td>{_float_value(row.get('f1')):.4f}</td>"
            f"<td>{_fmt_optional(row.get('auroc'))}</td>"
            f"<td>{_fmt_optional(row.get('average_precision'))}</td>"
            f"<td>{_fmt_optional(row.get('tpr_at_fpr_5pct'))}</td>"
            f"<td>{_fmt_optional(row.get('expected_calibration_error'))}</td>"
            f"<td>{mean_iou}</td>"
            f"<td>{model_coverage}</td>"
            f"<td>{_escape(str(gate.get('status', '')))}</td>"
            "</tr>"
        )
    html = """<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <title>Deepfake Lens Benchmark Matrix</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 32px; color: #1f2933; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 16px; }}
    th, td {{ border-bottom: 1px solid #d8dee9; padding: 8px; text-align: left; }}
    th {{ background: #f5f7fa; }}
  </style>
</head>
<body>
  <h1>Deepfake Lens Benchmark Matrix</h1>
  <p>Root: {root}</p>
  <table>
    <thead><tr><th>name</th><th>profile</th><th>threshold</th><th>source</th><th>samples</th><th>files/sec</th><th>media duration/sec</th><th>timeouts</th><th>skipped</th><th>accuracy</th><th>precision</th><th>recall</th><th>f1</th><th>auroc</th><th>AP</th><th>TPR@5%FPR</th><th>ECE</th><th>mean IoU</th><th>model coverage</th><th>gate</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</body>
</html>
""".format(root=_escape(str(payload.get("root", ""))), rows="\n".join(table_rows))
    output.write_text(html, encoding="utf-8")


def _escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _fmt_optional(value: object) -> str:
    return "-" if value is None else f"{_float_value(value):.4f}"


def _fmt_coverage(value: object) -> str:
    if not isinstance(value, dict) or not bool(value.get("requested")):
        return "-"
    return f"{_float_value(value.get('coverage')):.4f}"


def _profile_id(model_path: Path | None) -> str:
    if model_path is None:
        return "local"
    try:
        payload = json.loads(model_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return model_path.stem
    if not isinstance(payload, dict):
        return model_path.stem
    return str(payload.get("candidate_key") or payload.get("profile_id") or payload.get("name") or model_path.stem)


def _equal_error_rate(payload: dict[str, object]) -> float | None:
    rows = payload.get("items", [])
    if not isinstance(rows, list):
        return None
    pairs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        label = str(row.get("label") or "")
        if label not in {"ai", "fake", "synthetic", "generated", "edited", "aigc", "real", "human", "camera", "authentic", "original"}:
            continue
        pairs.append((_int_value(row.get("score")), label not in {"real", "human", "camera", "authentic", "original"}))
    positives = [score for score, positive in pairs if positive]
    negatives = [score for score, positive in pairs if not positive]
    if not positives or not negatives:
        return None
    best_gap = 1.0
    best_eer = 1.0
    for threshold in range(0, 102):
        false_reject_rate = sum(1 for score in positives if score < threshold) / len(positives)
        false_accept_rate = sum(1 for score in negatives if score >= threshold) / len(negatives)
        gap = abs(false_reject_rate - false_accept_rate)
        if gap < best_gap:
            best_gap = gap
            best_eer = (false_reject_rate + false_accept_rate) / 2.0
    return best_eer


def _spoof_metrics(metrics: dict[str, object], equal_error_rate: float | None) -> dict[str, object]:
    return {
        "version": "audio-spoof-metrics-v1",
        "metric_name": "equal_error_rate",
        "equal_error_rate": equal_error_rate,
        "false_accept_rate": metrics.get("false_positive_rate"),
        "false_reject_rate": metrics.get("false_negative_rate"),
        "calibrated_operating_point": {
            "threshold_metric": "score",
            "notes": "EER is computed from the current benchmark score distribution; use held-out ASVspoof/MLAAD/WaveFake-style manifests for claims.",
        },
    }


def _audio_summary(payload: dict[str, object]) -> dict[str, object]:
    rows = payload.get("items", [])
    if not isinstance(rows, list):
        return {"samples": 0}
    classes: dict[str, int] = {}
    claim_ceilings: dict[str, int] = {}
    sample_rates: dict[str, int] = {}
    codecs: dict[str, int] = {}
    limitations: dict[str, int] = {}
    samples = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        audio = _dict_value(row.get("audio_analysis"))
        if not audio:
            continue
        samples += 1
        audio_class = str(audio.get("evidence_class") or row.get("audio_evidence_class") or "unknown")
        classes[audio_class] = classes.get(audio_class, 0) + 1
        claim_ceiling = str(audio.get("claim_ceiling") or "sample-only")
        claim_ceilings[claim_ceiling] = claim_ceilings.get(claim_ceiling, 0) + 1
        codec = _dict_value(audio.get("codec"))
        codec_name = str(codec.get("codec_name") or "unknown")
        sample_rate = str(codec.get("sample_rate") or "unknown")
        codecs[codec_name] = codecs.get(codec_name, 0) + 1
        sample_rates[sample_rate] = sample_rates.get(sample_rate, 0) + 1
        for limitation in _list_value(audio.get("limitations")):
            limitation_text = str(limitation)
            limitations[limitation_text] = limitations.get(limitation_text, 0) + 1
    return {
        "version": "audio-benchmark-summary-v1",
        "samples": samples,
        "claim_ceiling": _audio_claim_ceiling(samples, claim_ceilings),
        "sample_counts": {
            "total": samples,
            "positive": sum(classes.get(key, 0) for key in ("generated_speech", "voice_conversion", "replay_spoof", "edited_transcoded")),
            "negative": classes.get("bonafide_or_inconclusive", 0),
            "unsupported": classes.get("unsupported", 0),
        },
        "classes": dict(sorted(classes.items())),
        "codecs": dict(sorted(codecs.items())),
        "sample_rates": dict(sorted(sample_rates.items())),
        "claim_ceilings": dict(sorted(claim_ceilings.items())),
        "codec_notes": {
            "codecs": dict(sorted(codecs.items())),
            "sample_rates": dict(sorted(sample_rates.items())),
        },
        "limitations": dict(sorted(limitations.items())),
    }


def _audio_claim_ceiling(samples: int, claim_ceilings: dict[str, int]) -> str:
    if samples == 0:
        return "unsupported"
    if claim_ceilings.get("unsupported") == samples:
        return "unsupported"
    return "sample-only"


def _claim_level(quality_gate: dict[str, object]) -> str:
    return "L2_benchmark_candidate" if quality_gate.get("status") == "claimable" else "L1_smoke_only"


def _hard_examples(
    payload: dict[str, object],
    *,
    manifest_metadata: dict[str, dict[str, object]],
    limit: int = 10,
) -> list[dict[str, object]]:
    case_summary = _dict_value(payload.get("case_summary"))
    dataset_root = _dataset_root(payload)
    rows = []
    for key, reason in (("false_positives", "false_positive"), ("false_negatives", "false_negative")):
        examples = _list_value(case_summary.get(key))
        for example in examples[:limit]:
            if not isinstance(example, dict):
                continue
            score = example.get("score")
            threshold = payload.get("threshold")
            label = str(example.get("label", ""))
            predicted = str(example.get("predicted", ""))
            manifest_row = _manifest_metadata_for_path(str(example.get("path", "")), dataset_root=dataset_root, manifest_metadata=manifest_metadata)
            rows.append(
                {
                    "type": reason,
                    "path": str(example.get("path", "")),
                    "label": label,
                    "predicted": predicted,
                    "score": score,
                    "threshold": threshold,
                    "sha256": _first_text(manifest_row, ("sha256", "file_sha256", "fingerprint", "checksum_sha256"))
                    or _file_sha256(str(example.get("path", "")), root=dataset_root),
                    "source_dataset": _first_text((example, manifest_row), ("source_dataset", "dataset", "source")),
                    "dataset": _first_text((example, manifest_row), ("source_dataset", "dataset", "source")),
                    "split": _first_text((example, manifest_row), ("split", "dataset_split")),
                    "generator": _first_text((example, manifest_row), ("generator", "source_label", "source_guess")),
                    "source": _first_text((example, manifest_row), ("source", "source_dataset")),
                    "source_family": _first_text((example, manifest_row), ("source_family", "source_label", "source")),
                    "license": _first_text((example, manifest_row), ("license", "license_name")),
                    "citation_url": _first_text((example, manifest_row), ("citation_url", "source_citation", "citation")),
                    "failure_reason": _failure_reason(reason, label=label, predicted=predicted, score=score),
                }
            )
    return rows[:limit]


def _benchmark_name(pixel_mode: str, model_path: Path | None) -> str:
    return f"{pixel_mode}+{model_path.name if model_path else 'local'}"


def _ensemble_lane(
    pixel_mode: str,
    model_path: Path | None,
    *,
    fusion_profile: FusionProfile | None,
    auto_threshold: bool,
) -> str:
    if fusion_profile is not None and model_path is not None and auto_threshold:
        return "calibrated_fusion_profile"
    if fusion_profile is not None and model_path is not None:
        return "fusion_profile"
    if model_path is not None:
        return "external_model_profile"
    if pixel_mode != "off":
        return "pixel"
    return "metadata_core_heuristic"


def _rank_row(row: dict[str, object]) -> tuple[int, float, float, float]:
    quality_gate = _dict_value(row.get("quality_gate"))
    gate_penalty = 0 if quality_gate.get("status") == "claimable" else 1
    if row.get("rank_eligible") is False or str(row.get("lane_claim_ceiling") or "") == "unsupported":
        gate_penalty = max(gate_penalty, 2)
    auroc = _float_value(row.get("auroc"))
    f1 = _float_value(row.get("f1"))
    false_positive_rate = row.get("false_positive_rate")
    fpr = float(false_positive_rate) if isinstance(false_positive_rate, (int, float)) else 1.0
    return (gate_penalty, -auroc, -f1, fpr)


def _best(rows: list[dict[str, object]]) -> dict[str, object] | None:
    if not rows:
        return None
    return sorted(rows, key=_rank_row)[0]


def _attach_image_ensemble_contract(payload: dict[str, object]) -> None:
    rows = [row for row in _list_value(payload.get("rows")) if isinstance(row, dict)]
    baseline = _row_for_lane(rows, "metadata_core_heuristic") or (rows[0] if rows else {})
    candidate = _row_for_lane(rows, "calibrated_fusion_profile") or _dict_value(payload.get("best"))
    payload["image_detector_ensemble"] = _image_detector_ensemble(rows, payload)
    payload["metric_delta"] = _metric_delta(baseline, candidate, payload)
    payload["per_generator_confusion"] = _per_generator_confusion(candidate)
    payload["hard_misses"] = _hard_misses_by_type(rows)
    payload["claim_evidence_boundaries"] = _claim_evidence_boundaries(candidate)
    payload["weak_family_recall"] = _weak_family_recall(rows, payload)


def _image_detector_ensemble(rows: list[dict[str, object]], payload: dict[str, object]) -> dict[str, object]:
    claim_ceiling = str(payload.get("claim_ceiling") or "")
    best = _dict_value(payload.get("best"))
    gate = _dict_value(best.get("quality_gate"))
    claimable = gate.get("status") == "claimable" and claim_ceiling not in {"sample-only", "not-claimable", "unsupported"}
    return {
        "version": "image-detector-ensemble-v1",
        "default_candidate_lane": "calibrated_fusion_profile",
        "heuristic_lane_role": "weak_supporting_lane",
        "claimable_without_manifest_gate": claimable,
        "abstention_policy": "fail_closed_on_missing_or_disagreement",
        "claimable_when_models_missing_or_disagree": False,
        "promotion_blockers": [
            "missing model coverage blocks claim promotion",
            "model disagreement blocks claim promotion and requires abstention/manual review",
            "sample-only or missing held-out metrics block L3/L4 promotion",
        ],
        "available_lanes": _lane_summaries(rows),
        "limitations": [
            "The metadata/core heuristic remains a supporting lane and cannot raise image claims by itself.",
            "The calibrated fusion candidate remains sample-only until manifest sample-count and metric gates pass.",
            "Missing model outputs or detector disagreement must abstain rather than promote a stronger claim.",
        ],
    }


def _claim_evidence_boundaries(row: dict[str, object]) -> ImageClaimEvidenceBoundaries:
    confusion = _dict_value(row.get("confusion"))
    positive_count = _int_value(confusion.get("true_positive")) + _int_value(confusion.get("false_negative"))
    negative_count = _int_value(confusion.get("true_negative")) + _int_value(confusion.get("false_positive"))
    return image_claim_evidence_boundaries(
        positive_count,
        negative_count,
        auroc=_image_metric_value(row.get("auroc")),
        average_precision=_image_metric_value(row.get("average_precision")),
        false_positive_rate=_image_metric_value(row.get("false_positive_rate")),
        false_negative_rate=_image_metric_value(row.get("false_negative_rate")),
        expected_calibration_error=_image_metric_value(row.get("expected_calibration_error")),
    )


def _lane_summaries(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    grouped: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        lane = str(row.get("ensemble_lane") or "unknown")
        grouped.setdefault(lane, []).append(row)
    summaries: list[dict[str, object]] = []
    for lane in sorted(grouped):
        best = _best(grouped[lane]) or {}
        summaries.append(
            {
                "lane": lane,
                "rows": len(grouped[lane]),
                "best_profile_id": str(best.get("profile_id") or ""),
                "best_recall": _float_value(best.get("recall")),
                "best_false_positive_rate": _float_value(best.get("false_positive_rate"), 1.0),
                "best_average_precision": best.get("average_precision"),
            }
        )
    return summaries


def _metric_delta(baseline: dict[str, object], candidate: dict[str, object], payload: dict[str, object]) -> dict[str, object]:
    claim_ceiling = str(payload.get("claim_ceiling") or "")
    candidate_gate = _dict_value(candidate.get("quality_gate"))
    claimable = candidate_gate.get("status") == "claimable" and claim_ceiling not in {"sample-only", "not-claimable", "unsupported"}
    return {
        "version": "image-metric-delta-v1",
        "baseline_lane": str(baseline.get("ensemble_lane") or "metadata_core_heuristic"),
        "candidate_lane": str(candidate.get("ensemble_lane") or "calibrated_fusion_profile"),
        "baseline_profile_id": str(baseline.get("profile_id") or ""),
        "candidate_profile_id": str(candidate.get("profile_id") or ""),
        "recall_delta": _delta(candidate.get("recall"), baseline.get("recall")),
        "false_positive_rate_delta": _delta(candidate.get("false_positive_rate"), baseline.get("false_positive_rate")),
        "false_negative_rate_delta": _delta(candidate.get("false_negative_rate"), baseline.get("false_negative_rate")),
        "auroc_delta": _delta(candidate.get("auroc"), baseline.get("auroc")),
        "average_precision_delta": _delta(candidate.get("average_precision"), baseline.get("average_precision")),
        "claimable_metric_delta": claimable,
        "status": "claimable" if claimable else "sample_only_or_gate_blocked",
    }


def _per_generator_confusion(row: dict[str, object]) -> dict[str, dict[str, object]]:
    matrices: dict[str, dict[str, object]] = {}
    for label, metrics_value in sorted(_dict_value(row.get("per_source_label")).items()):
        metrics = _dict_value(metrics_value)
        matrices[str(label)] = {
            "samples": _int_value(metrics.get("samples")),
            "true_positive": _int_value(metrics.get("true_positive")),
            "false_positive": _int_value(metrics.get("false_positive")),
            "true_negative": _int_value(metrics.get("true_negative")),
            "false_negative": _int_value(metrics.get("false_negative")),
            "recall": _float_value(metrics.get("recall")),
            "false_positive_rate": _float_value(metrics.get("false_positive_rate")),
        }
    return matrices


def _hard_misses_by_type(rows: list[dict[str, object]]) -> dict[str, list[dict[str, object]]]:
    grouped: dict[str, list[dict[str, object]]] = {"false_negative": [], "false_positive": []}
    seen: set[tuple[str, str, str]] = set()
    for row in rows:
        row_name = str(row.get("name") or "")
        lane = str(row.get("ensemble_lane") or "")
        for example in _list_value(row.get("hard_examples")):
            if not isinstance(example, dict):
                continue
            miss_type = str(example.get("type") or "")
            if miss_type not in grouped:
                continue
            key = (miss_type, str(example.get("sha256") or ""), row_name)
            if key in seen:
                continue
            seen.add(key)
            grouped[miss_type].append({**example, "row": row_name, "ensemble_lane": lane})
    return grouped


def _weak_family_recall(rows: list[dict[str, object]], payload: dict[str, object]) -> dict[str, object]:
    entries: list[dict[str, object]] = []
    for row in rows:
        row_name = str(row.get("name") or "")
        lane = str(row.get("ensemble_lane") or "")
        for source_label, metrics_value in sorted(_dict_value(row.get("per_source_label")).items()):
            family = _weak_family_name(str(source_label))
            if family is None:
                continue
            metrics = _dict_value(metrics_value)
            entries.append(
                {
                    "row": row_name,
                    "ensemble_lane": lane,
                    "family": family,
                    "source_label": str(source_label),
                    "samples": _int_value(metrics.get("samples")),
                    "recall": _float_value(metrics.get("recall")),
                    "false_negative": _int_value(metrics.get("false_negative")),
                    "true_positive": _int_value(metrics.get("true_positive")),
                    "average_precision": metrics.get("average_precision"),
                }
            )
    boundaries = _dict_value(payload.get("claim_evidence_boundaries"))
    l4 = _dict_value(boundaries.get("l4"))
    return {
        "version": "image-weak-family-recall-v1",
        "required_families": list(WEAK_FAMILY_RECALL_LABELS),
        "rows": entries,
        "families_present": sorted({str(row["family"]) for row in entries}),
        "claimable_l4_candidate": l4.get("status") == "eligible_for_review",
        "notes": [
            "Rows are emitted only for weak-family labels present in the evaluated manifest.",
            "Weak-family recall is regression evidence and cannot override the L4 500/500 plus metric gates.",
        ],
    }


def _weak_family_name(source_label: str) -> str | None:
    normalized = _normalize_family_label(source_label)
    for family in WEAK_FAMILY_RECALL_LABELS:
        if normalized == _normalize_family_label(family):
            return family
    return None


def _normalize_family_label(value: str) -> str:
    return "".join(character for character in value.lower() if character.isalnum())


def _row_for_lane(rows: list[dict[str, object]], lane: str) -> dict[str, object] | None:
    matches = [row for row in rows if row.get("ensemble_lane") == lane]
    return _best(matches) if matches else None


def _delta(left: object, right: object) -> float | None:
    if left is None or right is None:
        return None
    return _float_value(left) - _float_value(right)


def _supported_generator_families(payload: dict[str, object]) -> list[str]:
    families: set[str] = set()
    for row in _list_value(payload.get("rows")):
        if not isinstance(row, dict):
            continue
        for key in _dict_value(row.get("per_source_label")):
            if key:
                families.add(str(key))
        for key in _dict_value(row.get("per_generator_calibration")):
            if key:
                families.add(str(key))
    return sorted(families)


def _downgrade_row_for_manifest_claim(row: dict[str, object], claim_ceiling: str) -> None:
    if claim_ceiling not in {"sample-only", "not-claimable", "unsupported"}:
        return
    quality_gate = _dict_value(row.get("quality_gate"))
    issues = [str(item) for item in _list_value(quality_gate.get("issues"))]
    issue = f"manifest_claim_ceiling_{claim_ceiling}"
    if issue not in issues:
        issues.append(issue)
    quality_gate["issues"] = issues
    quality_gate["claim_ceiling"] = claim_ceiling
    quality_gate["status"] = "blocked" if claim_ceiling in {"not-claimable", "unsupported"} else "smoke_only"
    row["quality_gate"] = quality_gate
    row["claim_level"] = "L1_smoke_only"


def _dataset_root(payload: dict[str, object]) -> Path | None:
    dataset = _dict_value(payload.get("dataset"))
    root_text = str(dataset.get("root") or "").strip()
    return Path(root_text) if root_text else None


def _manifest_record_metadata(root: Path, manifest_path: Path | None) -> dict[str, dict[str, object]]:
    if manifest_path is None:
        return {}
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = _list_value(_dict_value(payload).get("records"))
    metadata: dict[str, dict[str, object]] = {}
    for value in rows:
        if not isinstance(value, dict):
            continue
        row = _dict_value(value)
        path_text = str(row.get("path", "")).strip()
        if not path_text:
            continue
        metadata[path_text] = row
        path = Path(path_text)
        if not path.is_absolute():
            metadata[str(root / path)] = row
    return metadata


def _manifest_metadata_for_path(
    path_text: str,
    *,
    dataset_root: Path | None,
    manifest_metadata: dict[str, dict[str, object]],
) -> dict[str, object]:
    if not path_text:
        return {}
    direct = manifest_metadata.get(path_text)
    if direct is not None:
        return direct
    path = Path(path_text)
    if dataset_root is not None and not path.is_absolute():
        rooted = manifest_metadata.get(str(dataset_root / path))
        if rooted is not None:
            return rooted
    return {}


def _first_text(rows: dict[str, object] | tuple[dict[str, object], ...], keys: tuple[str, ...]) -> str:
    row_values = (rows,) if isinstance(rows, dict) else rows
    for row in row_values:
        for key in keys:
            value = row.get(key, "")
            text = str(value or "").strip()
            if text:
                return text
    return ""


def _file_sha256(path_text: str, *, root: Path | None = None) -> str:
    if not path_text:
        return ""
    path = Path(path_text)
    candidates = [path]
    if root is not None and not path.is_absolute():
        candidates.append(root / path)
    resolved = next((candidate for candidate in candidates if candidate.is_file()), None)
    if resolved is None:
        return ""
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _failure_reason(failure_type: str, *, label: str, predicted: str, score: object) -> str:
    if failure_type == "false_negative":
        return f"expected {label or 'ai'} but predicted {predicted or 'non-ai'} at score {score}"
    return f"expected {label or 'real'} but predicted {predicted or 'ai'} at score {score}"


def _quality_gate(
    metrics: dict[str, object],
    *,
    external_model_coverage: object = None,
    model_path: Path | None = None,
    pixel_mode: str = "off",
    threshold: object = None,
    threshold_source: str = "",
    calibration_status: object = None,
    target_false_positive_rate: float = 0.05,
) -> dict[str, object]:
    samples = _int_value(metrics.get("samples"))
    issues = []
    if samples < 20:
        issues.append("sample_count_below_quality_claim_minimum")
    if pixel_mode == "off" and model_path is None:
        issues.append("pixel_and_model_evidence_absent")
    if isinstance(threshold, (int, float)) and int(threshold) < 10:
        issues.append("calibrated_threshold_below_10")
    false_positive_rate = metrics.get("false_positive_rate")
    if isinstance(false_positive_rate, (int, float)) and float(false_positive_rate) > target_false_positive_rate:
        issues.append("false_positive_rate_above_target")
    if threshold_source in {"calibration", "holdout_calibration"}:
        status = calibration_status if isinstance(calibration_status, dict) else {}
        if status.get("status") != "current":
            issues.append(f"calibration_status_{status.get('status', 'missing')}")
    if metrics.get("auroc") is not None and _float_value(metrics.get("auroc")) < 0.70:
        issues.append("auroc_below_0_70")
    if metrics.get("average_precision") is not None and _float_value(metrics.get("average_precision")) < 0.70:
        issues.append("average_precision_below_0_70")
    if _float_value(metrics.get("recall")) < 0.50:
        issues.append("recall_below_0_50")
    if metrics.get("auroc") is None:
        issues.append("missing_positive_or_negative_class_for_auroc")
    if metrics.get("average_precision") is None:
        issues.append("missing_positive_class_for_average_precision")
    if model_path is not None and isinstance(external_model_coverage, dict):
        requested = bool(external_model_coverage.get("requested"))
        available = _int_value(external_model_coverage.get("available"))
        coverage = _float_value(external_model_coverage.get("coverage"))
        if requested and available == 0:
            issues.append("external_model_unavailable")
        elif requested and coverage < 0.95:
            issues.append("external_model_coverage_below_95pct")
    return {
        "status": "claimable" if not issues else "smoke_only",
        "issues": issues,
    }


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _list_value(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _float_value(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return float(value)
    except ValueError:
        return default


def _image_metric_value(value: object) -> ImageMetricValue:
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return value
    return None


def _int_value(value: object, default: int = 0) -> int:
    return int(round(_float_value(value, float(default))))
