from __future__ import annotations

from typing import Final


REQUIRED_CONNECTOR_KEYS: Final[tuple[str, ...]] = (
    "genimage",
    "ai-genbench",
    "openfake",
    "cnn-detection-forensynths",
    "dire",
    "hemg",
    "kubasad",
    "faceforensics-plus-plus",
    "dfdc",
    "celeb-df-v2",
    "deepfakebench",
    "avgen-bench",
    "genvidbench",
    "c2pa-public-test-files",
    "asvspoof-2021-df",
    "wavefake",
    "mlaad",
    "mnw-witness",
)

SUPPLEMENTAL_ROWS: Final[dict[str, dict[str, object]]] = {
    "cnn-detection-forensynths": {
        "key": "cnn-detection-forensynths",
        "name": "CNNDetection / ForenSynths",
        "priority": "P0-image-baseline",
        "modalities": ["image", "benchmark"],
        "access": "project-download",
        "url": "https://peterwang512.github.io/CNNDetection/",
        "size_note": "ForenSynths benchmark used by CNN-generated image detector baselines.",
        "license_note": "Review the project page and inherited image-source terms before training or redistribution.",
        "fit": "Classic CNNDetection baseline and cross-generator image holdout.",
        "download_hint": "Use the project downloader manually, then record checksums and generator labels before import.",
    },
    "dire": {
        "key": "dire",
        "name": "DIRE Benchmark",
        "priority": "P0-image-baseline",
        "modalities": ["image", "benchmark"],
        "access": "github-google-drive",
        "url": "https://github.com/ZhendongWang6/DIRE",
        "size_note": "Diffusion reconstruction error benchmark for diffusion-generated image detection.",
        "license_note": "Review the GitHub repository, linked storage, and source-image terms before redistribution.",
        "fit": "Diffusion-specific detector and benchmark adapter candidate.",
        "download_hint": "Follow upstream preparation steps manually; keep DIRE train/calibration/test roots separated.",
    },
}

HIDDEN_FINAL_KEYS: Final[frozenset[str]] = frozenset({"mnw-witness"})
EVALUATION_ONLY_KEYS: Final[frozenset[str]] = frozenset({"mnw-witness", "c2pa-public-test-files"})
NO_TRAINING_KEYS: Final[frozenset[str]] = frozenset(
    {"mnw-witness", "c2pa-public-test-files", "genvidbench", "deepfakebench"}
)
MANUAL_ACCESS_MARKERS: Final[tuple[str, ...]] = (
    "github",
    "google-drive",
    "huggingface",
    "kaggle",
    "request",
    "zenodo",
    "project-download",
    "publication",
    "large",
)
