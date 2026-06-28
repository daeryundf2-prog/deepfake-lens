from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .image_detector_candidates import w3_candidate_metadata


ProfileSpec = tuple[str, str, str, str, str, str, str, str]


def build_model_profile_inventory() -> dict[str, object]:
    profiles = [_profile(*spec) for spec in _PROFILE_SPECS]
    class_counts = Counter(str(profile["candidate_class"]) for profile in profiles)
    return {
        "version": "deepfake-lens-model-profile-inventory-v1",
        "generated_at": _utc_now(),
        "selection_policy": {
            "winner_selected": False,
            "requires_local_heldout_evaluation": True,
            "readme_claims_allowed_to_select_winner": False,
            "minimum_evidence": [
                "local checkpoint or trusted command exists",
                "license and allowed usage are recorded",
                "checkpoint checksum is recorded",
                "profile-check passes on fixture media",
                "held-out benchmark and calibration metrics are recorded",
            ],
        },
        "candidate_class_counts": dict(sorted(class_counts.items())),
        "profiles": profiles,
        "summary": {
            "profile_count": len(profiles),
            "score_contribution_allowed_count": 0,
            "readiness_contribution_allowed_count": 0,
            "claim_ceiling": "unsupported",
        },
    }


def write_model_profile_inventory(path: Path | str) -> dict[str, object]:
    payload = build_model_profile_inventory()
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    _ = output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _profile(
    key: str,
    name: str,
    candidate_class: str,
    modality: str,
    runtime: str,
    source_url: str,
    hardware_class: str,
    limitation: str,
) -> dict[str, object]:
    template = _CLASS_TEMPLATES[candidate_class]
    w3_metadata = w3_candidate_metadata(key)
    license_status = str(w3_metadata.get("license_status") or "must_review_upstream_terms")
    raw_limitations = w3_metadata.get("limitations", [])
    limitations = [str(item) for item in raw_limitations] if isinstance(raw_limitations, list) else [limitation]
    return {
        "key": key,
        "name": name,
        "candidate_class": candidate_class,
        "source_url": source_url,
        "license": {
            "status": license_status,
            "source_url": source_url,
            "commercial_use": "unknown",
        },
        "weight_source": source_url,
        "checksum_sha256": "",
        "weight_hash_status": "missing",
        "runtime": runtime,
        "cpu_support": "unknown_until_local_profile_check",
        "gpu_support": "optional_unknown_until_local_profile_check",
        "hardware_class": hardware_class,
        "expected_modality": modality,
        "supported_input": template["supported_input"],
        "preprocessing": template["preprocessing"],
        "expected_output": template["expected_output"],
        "threshold_profile": _threshold_profile(),
        "allowed_usage": "inventory_only_until_license_checksum_and_holdout_validation",
        "status": "unavailable",
        "failure_mode": "unavailable",
        "claim_ceiling": "unsupported",
        "score_contribution_allowed": False,
        "readiness_contribution_allowed": False,
        "claim_strength_contribution": "none_until_validated",
        "local_heldout_metrics": {
            "status": "missing",
            "claimable": False,
            "minimum_required": "Wave gate metrics plus hidden-final exclusion before claim use",
        },
        "known_limitations": [*limitations, "No README-only claims can increase Deepfake Lens score or claim level."],
        "fail_closed_behavior": {
            "missing_checkpoint": "unavailable",
            "checksum_mismatch": "unavailable",
            "license_denied": "unavailable",
            "timeout": "unavailable",
            "malformed_output": "unavailable",
        },
        "model_card_template": {
            "training_data": "Record upstream training data from primary source before enabling.",
            "evaluation_data": "Record local held-out datasets, split roles, sample counts, and metrics before increasing claim strength.",
            "known_limitations": [*limitations, "No README-only claims can increase Deepfake Lens score or claim level."],
            "local_heldout_metrics_required": True,
        },
    }


def _threshold_profile() -> dict[str, object]:
    return {
        "status": "missing_local_calibration",
        "claimable": False,
        "minimum_gate": "per_lane_L3_before_score_or_readiness_contribution",
        "required_artifacts": [
            "held_out_metrics_json",
            "threshold_operating_point",
            "calibration_profile",
            "hard_regression_result",
        ],
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


_CLASS_TEMPLATES: dict[str, dict[str, str]] = {
    "general-ai-image-detector": {
        "supported_input": "RGB image or image manifest row",
        "preprocessing": "model-specific resize/crop/normalization recorded in the runtime profile",
        "expected_output": "synthetic probability mapped to the image lane",
    },
    "face-manipulation-detector": {
        "supported_input": "face crop, aligned frame, or video-frame manifest",
        "preprocessing": "face detection, alignment, crop selection, and upstream normalization",
        "expected_output": "face forgery score aggregated into the face/video lane",
    },
    "video-temporal-clip-detector": {
        "supported_input": "video path, clip, or ordered frame sequence",
        "preprocessing": "clip sampling, frame ordering, temporal windowing, and upstream normalization",
        "expected_output": "clip or video manipulation probability with coverage limitations",
    },
    "audio-anti-spoof-detector": {
        "supported_input": "audio clip or ASVspoof-style protocol row",
        "preprocessing": "resample, channel normalization, feature extraction, and model-card label mapping",
        "expected_output": "bona fide/spoof score with EER/FPR/FNR threshold profile",
    },
    "metadata-provenance-verifier": {
        "supported_input": "media file or trusted operator-supplied verifier sidecar",
        "preprocessing": "validate local verifier output, provider scope, timestamp, and trust-chain fields",
        "expected_output": "verified, present_unverified, tampered, missing, unsupported, or inconclusive",
    },
    "source-attribution-model": {
        "supported_input": "image plus source labels, local gallery, or source-attribution manifest row",
        "preprocessing": "extract source fingerprints/features and run open-set rejection before labels",
        "expected_output": "source hint, unknown, or abstain with margin and gallery evidence",
    },
}


_PROFILE_SPECS: tuple[ProfileSpec, ...] = (
    ("aide-iclr-2025", "AIDE ICLR 2025 AI image detector", "general-ai-image-detector", "image", "external-command", "https://github.com/shilinyan99/AIDE", "gpu-optional", "Promising modern detector, but no local checkpoint, checksum, or held-out calibration is recorded here."),
    ("capcheck-ai-image-hf", "CapCheck AI image detection", "general-ai-image-detector", "image", "huggingface-image-classification", "https://huggingface.co/capcheck/ai-image-detection", "cpu-full", "Practical Hugging Face profile, but no local cache, checksum, or held-out calibration is recorded here."),
    ("dima806-ai-vs-real-image-hf", "Dima806 AI vs Real image detection", "general-ai-image-detector", "image", "huggingface-image-classification", "https://huggingface.co/dima806/ai_vs_real_image_detection", "cpu-full", "Practical Hugging Face profile, but no local cache, checksum, or held-out calibration is recorded here."),
    ("safe-ai-generated-image-detector", "SAFE AI-generated image detector", "general-ai-image-detector", "image", "external-command", "https://github.com/Ouxiang-Li/SAFE", "gpu-optional", "Research-grade PyTorch repository path; no local checkpoint, checksum, or command adapter is recorded here."),
    ("rigid-training-free-image-detector", "IBM RIGID training-free image detector", "general-ai-image-detector", "image", "external-command", "https://github.com/IBM/RIGID", "cpu-or-gpu-unknown", "Training-free auxiliary signal; no trusted local sidecar command or threshold profile is recorded here."),
    ("ai-source-detector-onnx", "AI Source Detector ViT ONNX", "source-attribution-model", "image", "onnx", "https://huggingface.co/onnx-community/ai-source-detector-ONNX", "cpu-light", "Closed labels are only source hints until open-set rejection and source-eval pass."),
    ("deepfakebench-face-xray", "DeepfakeBench Face X-ray", "face-manipulation-detector", "video", "external-command", "https://github.com/SCLBD/DeepfakeBench", "gpu-optional", "Use only through a local DeepfakeBench adapter with dataset-specific face-crop validation."),
    ("deepfakebench-ftcn", "DeepfakeBench FTCN", "video-temporal-clip-detector", "video", "external-command", "https://github.com/SCLBD/DeepfakeBench", "gpu-required-for-full", "Temporal evidence is not claimable until frame coverage, aggregation, and held-out video metrics are recorded."),
    ("cnndetection-forensynths", "CNNDetection / ForenSynths", "general-ai-image-detector", "image", "external-command", "https://peterwang512.github.io/CNNDetection/", "cpu-light", "Classic baseline may miss modern diffusion and edited-media cases without calibration."),
    ("dire-diffusion-reconstruction", "DIRE diffusion reconstruction detector", "general-ai-image-detector", "image", "external-command", "https://github.com/ZhendongWang6/DIRE", "gpu-required-for-full", "Diffusion-specific evidence must not be generalized to all manipulation types."),
    ("genimage-gendet", "GenImage / GenDet candidate", "general-ai-image-detector", "image", "external-command", "https://github.com/GenImage-Dataset/GenImage", "gpu-optional", "GenImage-style results need temporal generator holdout checks before broad claims."),
    ("dfd-video-clip-vit-hf", "CLIP ViT video deepfake detector profile", "video-temporal-clip-detector", "video", "external-command", "https://huggingface.co/Arko007/deepfake-detector-dfd-sota", "gpu-optional", "Model-card video claims stay untrusted until local clip sampling and video-level calibration are tested."),
    ("genvidbench-video-classifier", "GenVidBench generated-video classifier target", "video-temporal-clip-detector", "video", "external-command", "https://huggingface.co/datasets/jian-0/GenVidBench", "gpu-required-for-full", "Benchmark target is not a detector winner until a local video model profile is validated."),
    ("asvspoof-lfcc-gmm", "ASVspoof LFCC-GMM baseline", "audio-anti-spoof-detector", "audio", "external-command", "https://www.asvspoof.org/", "cpu-light", "Lightweight baseline is comparison evidence, not a modern universal audio detector."),
    ("asvspoof-cqcc-gmm", "ASVspoof CQCC-GMM baseline", "audio-anti-spoof-detector", "audio", "external-command", "https://www.asvspoof.org/", "cpu-light", "CQCC baseline must be compared with neural profiles on the same held-out protocol."),
    ("asvspoof-lfcc-lcnn", "ASVspoof LFCC-LCNN baseline", "audio-anti-spoof-detector", "audio", "external-command", "https://www.asvspoof.org/", "gpu-optional", "Checkpoint, protocol, and label mapping must be local before audio readiness can rise."),
    ("asvspoof-rawnet2", "ASVspoof RawNet2 baseline", "audio-anti-spoof-detector", "audio", "external-command", "https://www.asvspoof.org/", "gpu-optional", "Raw waveform performance can drift under codec, replay, and channel changes."),
    ("wavlm-deepfake-audio-forensics-hf", "WavLM deepfake audio forensics Hugging Face classifier", "audio-anti-spoof-detector", "audio", "hf-audio-classification", "https://huggingface.co/0xmola/wavlm-deepfake-audio-forensics", "cpu-full", "Hugging Face card metrics cannot replace local ASVspoof/MLAAD/WaveFake held-out evaluation."),
    ("c2patool-content-credentials", "c2patool Content Credentials verifier", "metadata-provenance-verifier", "provenance", "external-command", "https://github.com/contentauth/c2pa-rs/blob/main/cli/README.md", "cpu-light", "Missing C2PA is inconclusive and must never become a clean or human-authentic result."),
    ("synthid-detector-sidecar", "Google SynthID verifier sidecar", "metadata-provenance-verifier", "provenance", "sidecar", "https://deepmind.google/science/synthid/", "external-service-sidecar", "SynthID positive signals are provider-scoped; absence does not detect non-Google generators."),
    ("openai-content-credentials-synthid-verifier", "OpenAI Content Credentials and SynthID verifier sidecar", "metadata-provenance-verifier", "provenance", "sidecar", "https://openai.com/index/advancing-content-provenance/", "external-service-sidecar", "OpenAI verifier evidence is scoped to files with supported provenance signals and must not generalize to arbitrary media."),
    ("lida-source-attribution", "LIDA model-agnostic AI-generated image attribution", "source-attribution-model", "image", "external-command", "https://github.com/hongsong-wang/LIDA", "gpu-optional", "Attribution can overfit content/gallery bias; open-set rejection is mandatory."),
    ("forensic-self-descriptions-source-attribution", "Forensic Self-Descriptions source attribution", "source-attribution-model", "image", "external-command", "https://github.com/ductai199x/Forensic-Self-Descriptions-CVPR25", "gpu-optional", "Exact generator names remain disabled until source-eval and robustness artifacts pass."),
)
