from __future__ import annotations

from dataclasses import asdict, dataclass

SUPPORTED_DATASET_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".txt", ".md", ".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}


IMAGE_DATASET_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


SPLIT_ROLE_FEEDS = ("training", "threshold_tuning", "model_selection", "hard_example_mining")


BLOCKED_SPLIT_ROLE_USES = {
    "hidden-final": set(SPLIT_ROLE_FEEDS),
    "evaluation-only": set(SPLIT_ROLE_FEEDS),
}


POSITIVE_LABELS = {"ai", "fake", "synthetic", "generated", "edited", "deepfake", "spoof"}


NEGATIVE_LABELS = {"real", "human", "camera", "authentic", "original", "bonafide", "bona-fide"}


POSITIVE_LABEL_PARTS = POSITIVE_LABELS | {"1", "1_fake", "1-fake", "positive", "aigc", "ai-generated", "generated-image", "generated-images", "spoofed"}


NEGATIVE_LABEL_PARTS = NEGATIVE_LABELS | {"0", "0_real", "0-real", "negative", "natural", "photograph", "photographic", "camera-original", "bona_fide", "bonafide"}


SPLIT_NAMES = {"train", "val", "valid", "validation", "test", "calibration", "held-out", "hard-regression", "hidden-final"}


DATASET_MANIFEST_VERSION = "deepfake-lens-dataset-manifest-v3"


GROUND_TRUTH_SCHEMA_VERSION = "deepfake-lens-ground-truth-schema-v1"


ASSET_INVENTORY_SCHEMA_VERSION = "deepfake-lens-asset-inventory-schema-v1"


ASSET_INVENTORY_REQUIRED_FIELDS = (
    "asset_type",
    "name",
    "url",
    "license",
    "checksum_sha256",
    "version_or_date",
    "citation",
    "local_path",
    "redistribution",
    "install_mode",
    "commercial_use",
)


ASSET_INSTALL_MODES = ("bundled", "user-provided", "manual-gated", "dry-run-only", "unsupported")


ASSET_REDISTRIBUTION_STATUSES = ("allowed", "not_allowed", "evaluation_only", "unknown", "needs_review")


ASSET_COMMERCIAL_USE_STATUSES = ("allowed", "not_allowed", "unknown", "needs_review")


PUBLIC_DATASET_PRESETS = {"auto", "generic", "mirage", "aigc", "ntire", "synthbuster"}


COMMERCIAL_MEDIA_TYPES = {"image", "video", "audio", "text"}


CLAIM_SAMPLE_THRESHOLDS: dict[str, dict[str, object]] = {
    "L3": {"positive": 100, "negative": 100, "independent_review": False},
    "L4": {"positive": 500, "negative": 500, "independent_review": True},
}


REQUIRED_DISJOINT_SPLITS = ["train", "calibration", "held-out", "hard-regression", "hidden-final"]


DATASET_METADATA_FILENAMES = {
    "LICENSE",
    "LICENSE.txt",
    "LICENSE.md",
    "license.txt",
    "license.md",
    "SOURCE.json",
    "SOURCE.txt",
    "source.json",
    "source.txt",
    "CITATION.cff",
    "CITATION.txt",
    "citation.txt",
    "README.md",
    "readme.md",
}


LICENSE_METADATA_FILENAMES = ("LICENSE", "LICENSE.txt", "license.txt", "LICENSE.md", "license.md", "SOURCE.json", "source.json", "SOURCE.txt", "source.txt")


CITATION_METADATA_FILENAMES = ("SOURCE.json", "source.json", "CITATION.cff", "CITATION.txt", "citation.txt", "SOURCE.txt", "source.txt")


ROBUSTNESS_TRANSFORMS = [
    "jpeg_q95",
    "jpeg_q75",
    "resize_75",
    "resize_50",
    "center_crop_90",
    "gaussian_blur_light",
    "screenshot",
    "social_recompress",
    "metadata_removed",
]


@dataclass(frozen=True)
class DatasetRecord:
    path: str
    label: str
    split: str
    source: str
    mask_path: str | None = None
    generator: str = ""
    source_label: str = ""
    source_family: str = ""
    source_confidence: str = "unknown"
    media_type: str = ""
    citation_url: str = ""
    license: str = ""
    width: int | None = None
    height: int | None = None
    size_bytes: int | None = None


@dataclass(frozen=True)
class DatasetSummary:
    root: str
    total: int
    positive: int
    negative: int
    unknown: int
    splits: dict[str, int]
    sources: dict[str, int]
    source_labels: dict[str, int]

    def to_json(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class DatasetAudit:
    summary: DatasetSummary
    issues: list[str]
    mask_coverage: dict[str, int | float]
    duplicate_groups: list[dict[str, object]]
    split_leakage: list[dict[str, object]]
    perceptual_duplicate_groups: list[dict[str, object]]
    perceptual_split_leakage: list[dict[str, object]]
    split_coverage: dict[str, int]
    source_coverage: dict[str, int]
    metadata_coverage: dict[str, int | float]
    split_role_policy: dict[str, object]
    split_leakage_status: str
    balance_summary: dict[str, object]
    calibration_readiness: dict[str, object]
    claim_ceiling: str

    def to_json(self) -> dict[str, object]:
        data = asdict(self)
        data["summary"] = self.summary.to_json()
        return data
