from __future__ import annotations

import json
from pathlib import Path


def build_video_dataset_manifest_catalog() -> dict[str, object]:
    sources = [
        _source(
            "dfdc",
            "DFDC",
            "manual-gated",
            "face-swap-video",
            "https://ai.facebook.com/datasets/dfdc/",
            "Terms-gated face manipulation video benchmark; local manifests must be supplied by the operator.",
        ),
        _source(
            "faceforensics-plus-plus",
            "FaceForensics++",
            "manual-gated",
            "face-swap-video",
            "https://github.com/ondyari/FaceForensics",
            "Access-controlled face manipulation benchmark; keep method labels separate from generated-video labels.",
        ),
        _source(
            "deepfakebench",
            "DeepfakeBench-compatible video data",
            "manual-gated",
            "face-swap-video",
            "https://github.com/SCLBD/DeepfakeBench",
            "Use only locally installed benchmark splits and report dataset-specific limits.",
        ),
        _source(
            "genvidbench",
            "GenVidBench",
            "dry-run-only",
            "generated-video",
            "https://github.com/genvidbench/GenVidBench",
            "Generated-video catalog metadata only until the large public mirror is locally installed and licensed.",
        ),
    ]
    return {
        "version": "deepfake-lens-video-dataset-manifest-catalog-v1",
        "media_type": "video",
        "claim_ceiling_without_local_heldout": "sample-only",
        "required_local_fields": [
            "path",
            "media_type",
            "label",
            "split",
            "sha256",
            "source_dataset",
            "license",
            "citation_url",
            "manipulation_scope",
        ],
        "sources": sources,
        "notes": [
            "Face-swap video and generated-video evidence must stay separated in reports and readiness gates.",
            "Manual-gated and dry-run-only sources cannot raise claim strength until local held-out manifests and metrics exist.",
        ],
    }


def write_video_dataset_manifest_catalog(path: Path | str) -> dict[str, object]:
    payload = build_video_dataset_manifest_catalog()
    output = Path(path)
    _ = output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _source(
    key: str,
    name: str,
    availability: str,
    manipulation_scope: str,
    url: str,
    limitation: str,
) -> dict[str, object]:
    return {
        "key": key,
        "name": name,
        "media_type": "video",
        "availability": availability,
        "manipulation_scope": manipulation_scope,
        "url": url,
        "redistribution": "not_bundled",
        "training_allowed_by_default": False,
        "claim_contribution": "none_until_local_heldout_metrics",
        "manifest_mode": "operator_local_manifest",
        "limitations": [limitation],
    }
