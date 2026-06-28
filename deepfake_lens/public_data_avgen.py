from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from . import public_data_fetching as fetching
from .public_data_avgen_metadata import (
    _avgen_provider,
    _avgen_source_family,
    _avgen_source_label,
    _avgen_tree_request_url,
    _avgen_video_candidates,
    _clean_selector,
    _hf_dataset_resolve_url,
)
from .public_data_manifest import _write_manifest_csv, write_public_sample_summary
from .public_data_types import (
    AVGEN_DATASET,
    AVGEN_DATASET_URL,
    DEFAULT_AVGEN_CATEGORIES,
    DEFAULT_AVGEN_MODELS,
    HF_DATASET_API_URL,
    PUBLIC_AVGEN_CSV_NAME,
    PUBLIC_AVGEN_SOURCE_NAME,
    AvgenVideoSummary,
    PublicDataError,
    PublicDataJsonObject,
    PublicDataSummary,
)
from .public_data_values import _optional_int, _safe_path_part, _video_extension


def download_public_avgen_video_sample(
    output_root: Path | str,
    *,
    models: list[str] | tuple[str, ...] | None = None,
    categories: list[str] | tuple[str, ...] | None = None,
    per_model: int = 1,
    split: str = "test",
    api_url: str = HF_DATASET_API_URL,
    timeout_seconds: float = 120.0,
    max_video_bytes: int = 16 * 1024 * 1024,
    allow_local_urls: bool = False,
) -> AvgenVideoSummary:
    if per_model < 1:
        raise ValueError("per_model must be at least 1")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be greater than zero")
    if max_video_bytes < 1:
        raise ValueError("max_video_bytes must be at least 1")

    root = Path(output_root)
    root.mkdir(parents=True, exist_ok=True)
    selected_models = [_clean_selector(value) for value in (models or DEFAULT_AVGEN_MODELS)]
    selected_categories = [_clean_selector(value) for value in (categories or DEFAULT_AVGEN_CATEGORIES)]
    selected_models = [value for value in selected_models if value]
    selected_categories = [value for value in selected_categories if value]
    if not selected_models:
        raise ValueError("at least one model is required")
    if not selected_categories:
        raise ValueError("at least one category is required")

    manifest_rows: list[PublicDataJsonObject] = []
    errors: list[PublicDataError] = []
    models_counter: Counter[str] = Counter()
    categories_counter: Counter[str] = Counter()
    bytes_downloaded = 0

    for model in selected_models:
        model_downloaded = 0
        category_candidates: list[tuple[str, list[PublicDataJsonObject]]] = []
        for category in selected_categories:
            try:
                tree = fetching._read_json_url(_avgen_tree_request_url(api_url, model=model, category=category), timeout_seconds, allow_local_urls=allow_local_urls)
            except OSError as exc:
                errors.append({"model": model, "category": category, "error": str(exc), "stage": "api_request"})
                continue
            candidates = _avgen_video_candidates(tree, model=model, category=category, max_video_bytes=max_video_bytes)
            if not candidates:
                errors.append({"model": model, "category": category, "error": "no mp4 candidates under max_video_bytes", "stage": "candidate_selection"})
                continue
            category_candidates.append((category, candidates))
        candidate_index = 0
        while model_downloaded < per_model and any(candidate_index < len(candidates) for _, candidates in category_candidates):
            for category, candidates in category_candidates:
                if model_downloaded >= per_model:
                    break
                if candidate_index >= len(candidates):
                    continue
                candidate = candidates[candidate_index]
                hf_path = str(candidate.get("path") or "")
                download_url = str(candidate.get("download_url") or _hf_dataset_resolve_url(AVGEN_DATASET, hf_path))
                try:
                    video_bytes, content_type = fetching._download_bytes(download_url, timeout_seconds, allow_local_urls=allow_local_urls)
                except OSError as exc:
                    errors.append({"model": model, "category": category, "path": hf_path, "error": str(exc), "stage": "video_download"})
                    continue
                expected_size = _optional_int(candidate.get("size"))
                if len(video_bytes) > max_video_bytes:
                    errors.append({"model": model, "category": category, "path": hf_path, "error": "downloaded file exceeds max_video_bytes", "stage": "video_download"})
                    continue
                extension = _video_extension(hf_path, content_type)
                filename = f"{_safe_path_part(Path(hf_path).stem)}{extension}"
                video_path = root / split / "ai" / _safe_path_part(model) / _safe_path_part(category) / filename
                video_path.parent.mkdir(parents=True, exist_ok=True)
                video_path.write_bytes(video_bytes)
                sha256 = hashlib.sha256(video_bytes).hexdigest()
                sidecar_path = video_path.with_suffix(video_path.suffix + ".source.json")
                sidecar_path.write_text(
                    json.dumps(
                        {
                            "dataset": PUBLIC_AVGEN_SOURCE_NAME,
                            "dataset_url": AVGEN_DATASET_URL,
                            "tool": model,
                            "provider": _avgen_provider(model),
                            "model": model,
                            "category": category,
                            "hf_path": hf_path,
                            "hf_url": download_url,
                            "sha256": sha256,
                            "source_label": _avgen_source_label(model),
                            "source_family": _avgen_source_family(model),
                            "note": "Downloaded as a bounded Deepfake Lens public video smoke sample.",
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )

                relative_path = video_path.relative_to(root)
                manifest_rows.append(
                    {
                        "path": str(relative_path),
                        "video_name": str(relative_path),
                        "label": "ai",
                        "split": split,
                        "source": PUBLIC_AVGEN_SOURCE_NAME,
                        "generator": model,
                        "source_label": _avgen_source_label(model),
                        "source_family": _avgen_source_family(model),
                        "source_confidence": "high",
                        "category": category,
                        "size_bytes": len(video_bytes),
                        "expected_size_bytes": expected_size or "",
                        "sha256": sha256,
                        "license": AVGEN_DATASET_URL,
                        "hf_path": hf_path,
                        "hf_video_url": download_url,
                    }
                )
                models_counter[model] += 1
                categories_counter[category] += 1
                bytes_downloaded += len(video_bytes)
                model_downloaded += 1
            candidate_index += 1

    csv_path = root / PUBLIC_AVGEN_CSV_NAME
    _write_manifest_csv(csv_path, manifest_rows)
    source_path = root / "SOURCE.txt"
    source_path.write_text(
        "\n".join(
            [
                f"Dataset: {AVGEN_DATASET_URL}",
                f"API: {api_url}",
                f"Models: {', '.join(selected_models)}",
                f"Categories: {', '.join(selected_categories)}",
                f"Downloaded videos: {len(manifest_rows)}",
                "Use only according to the upstream dataset card and license/terms.",
                "AVGen-Bench is intended for benchmarking generated audio-video systems, not model training.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return {
        "version": "deepfake-lens-public-avgen-video-fetch-v1",
        "dataset": AVGEN_DATASET,
        "dataset_url": AVGEN_DATASET_URL,
        "root": str(root),
        "csv": str(csv_path),
        "source_note": str(source_path),
        "requested_models": selected_models,
        "requested_categories": selected_categories,
        "per_model": per_model,
        "split": split,
        "max_video_bytes": max_video_bytes,
        "downloaded": len(manifest_rows),
        "bytes_downloaded": bytes_downloaded,
        "errors": errors,
        "models": dict(sorted(models_counter.items())),
        "categories": dict(sorted(categories_counter.items())),
        "commands": {
            "plan_frames": f"python -m deepfake_lens video {root} --out artifacts/avgen-video-plan.json --frame-root artifacts/avgen-frames",
            "extract_eval_report": f"python -m deepfake_lens video {root} --out artifacts/avgen-video-plan.json --frame-root artifacts/avgen-frames --extract --manifest-out artifacts/avgen-video-frame-manifest.json --eval-out artifacts/avgen-video-frame-eval.json --video-report-out artifacts/avgen-video-report.json --temporal-out artifacts/avgen-temporal.json --pixel deep",
            "case_report": f"python -m deepfake_lens report {root} --artifact-root artifacts/avgen-case --out artifacts/avgen-case/case.json --md-out artifacts/avgen-case/case.md --html-out artifacts/avgen-case/case.html --pixel deep",
        },
    }


def write_public_avgen_video_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    write_public_sample_summary(path, payload)
