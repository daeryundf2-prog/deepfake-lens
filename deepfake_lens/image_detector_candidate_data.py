from __future__ import annotations

from .image_detector_candidate_types import ImageCandidateMetadata, ImageDetectorCandidateSpec


W3_IMAGE_DETECTOR_CANDIDATES: tuple[ImageDetectorCandidateSpec, ...] = (
    ImageDetectorCandidateSpec(
        key="dima806-ai-vs-real-image-hf",
        name="Dima806 AI vs Real image detection",
        task="binary-image-detector",
        adapter_target="huggingface-image-classification profile",
        status="candidate",
        priority="high",
        source_url="https://huggingface.co/dima806/ai_vs_real_image_detection",
        license_status="Apache-2.0",
        runtime="huggingface-image-classification",
        access="optional local Hugging Face cache or model directory",
        dependency_status="requires transformers, torch, Pillow, and local cached model files",
        claim_ceiling="L2 benchmark comparison only",
        limitations=(
            "Concept drift risk from older or narrow generator coverage; validate modern generators before trusting negatives.",
            "Model-card metrics cannot promote Deepfake Lens to L3/L4 without local held-out counts and metrics.",
        ),
        notes=(
            "Practical Hugging Face image-classification profile candidate with Apache-2.0 terms.",
            "Deepfake Lens profiles keep local_files_only=true and fail closed when dependencies or cache are missing.",
        ),
    ),
    ImageDetectorCandidateSpec(
        key="safe-ai-generated-image-detector",
        name="SAFE AI-generated image detector",
        task="research-grade-image-detector",
        adapter_target="trusted external-command research profile",
        status="research",
        priority="high",
        source_url="https://github.com/Ouxiang-Li/SAFE",
        license_status="Apache-2.0",
        runtime="external-command",
        access="manual repository plus checkpoint sidecar",
        dependency_status="requires local PyTorch repository, checkpoint, command adapter, and checksum",
        claim_ceiling="sample-only",
        limitations=(
            "Heavyweight research repo path; do not treat as silently available.",
            "Concept drift and transform robustness remain unproven until local held-out evidence exists.",
        ),
        notes=(
            "Represent as a sidecar/external-command profile until repository inference, weights, and checksum are local.",
            "Useful as a stronger research lane, not a default runtime dependency.",
        ),
    ),
    ImageDetectorCandidateSpec(
        key="rigid-training-free-image-detector",
        name="IBM RIGID training-free image detector",
        task="training-free-auxiliary-image-detector",
        adapter_target="trusted external-command research profile",
        status="research",
        priority="medium",
        source_url="https://github.com/IBM/RIGID",
        license_status="Apache-2.0",
        runtime="external-command",
        access="manual notebook/script sidecar",
        dependency_status="requires trusted local sidecar and explicit allow_external_command",
        claim_ceiling="sample-only",
        limitations=(
            "Notebook-style auxiliary signal; not a packaged production detector.",
            "Concept drift and threshold behavior must be measured on local held-out positives and negatives.",
        ),
        notes=(
            "Use as an auxiliary consistency signal only after a trusted command wrapper is written.",
            "Missing or malformed sidecar output must abstain rather than lower suspicion.",
        ),
    ),
)

W3_EXISTING_IMAGE_CANDIDATE_METADATA: dict[str, ImageCandidateMetadata] = {
    "capcheck-ai-image-hf": {
        "runtime": "huggingface-image-classification",
        "access": "optional local Hugging Face cache or model directory",
        "license_status": "Apache-2.0",
        "limitations": [
            "Concept drift risk from CIFAKE or older-generator lineage; benchmark modern generators before trusting negatives.",
            "Model-card claims cannot promote Deepfake Lens to L3/L4 without local held-out metrics.",
        ],
        "claimable_without_heldout_metrics": False,
        "claim_ceiling": "L2 benchmark comparison only",
    },
    "aide-iclr-2025": {
        "runtime": "external-command",
        "access": "manual repository plus checkpoint sidecar",
        "license_status": "MIT",
        "limitations": [
            "Heavyweight DCT/SRM plus OpenCLIP path; not a silently available local model.",
            "Concept drift, transform robustness, and OpenCLIP dependency behavior require local held-out validation.",
        ],
        "claimable_without_heldout_metrics": False,
        "claim_ceiling": "sample-only",
    },
}
