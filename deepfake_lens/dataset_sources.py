from __future__ import annotations

import json
import shlex
import socket
import ssl
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import TypeAlias

from .datasets import asset_inventory_schema, validate_asset_inventory


RESEARCHED_AT = "2026-05-29"
NTIRE_STYLE_TRANSFORMS = (
    "jpeg_q75",
    "resize_50",
    "center_crop_90",
    "gaussian_blur_light",
    "screenshot",
    "social_recompress",
    "metadata_stripped",
)
NTIRE_STYLE_GENERATOR_GROUPS = (
    ("openai-sora-gpt-image", ("OpenAI GPT Image", "DALL-E", "Sora")),
    ("google-imagen-gemini-veo", ("Google Imagen", "Gemini", "Veo")),
    ("diffusion-sd-flux-firefly", ("Stable Diffusion", "SDXL", "SD3", "FLUX", "Adobe Firefly")),
    ("midjourney-ideogram-recraft", ("Midjourney", "Niji", "Ideogram", "Recraft")),
    ("video-runway-kling-luma-pika", ("Runway", "Kling", "Luma", "Pika")),
    ("design-canva-leonardo-novelai", ("Canva Dream Lab", "Leonardo", "NovelAI")),
)


@dataclass(frozen=True)
class DatasetSource:
    key: str
    name: str
    priority: str
    modalities: tuple[str, ...]
    access: str
    url: str
    size_note: str
    license_note: str
    fit: str
    download_hint: str
    local_reference: str = ""

    def to_json(self) -> dict[str, object]:
        payload = asdict(self)
        payload["modalities"] = list(self.modalities)
        claim_role = _source_claim_role(self)
        install_mode = _source_install_mode(self)
        redistribution = _source_redistribution_status(self)
        commercial_use = _source_commercial_use_status(self)
        download_cap = _source_download_cap(self)
        split_role = _source_split_role(self, claim_role)
        label_balance = _source_label_balance(self)
        calibration_block = _source_binary_threshold_calibration(self, label_balance)
        local_root = Path("data/raw") / self.key
        payload["access_mode"] = self.access
        payload["claim_role"] = claim_role
        payload["commercial_use_status"] = commercial_use
        payload["download_cap"] = download_cap
        payload["requires_terms_review"] = _source_requires_terms_review(self)
        payload["full_mirror_allowed"] = _source_full_mirror_allowed(self)
        payload["install_mode"] = install_mode
        payload["redistribution"] = redistribution
        payload["citation_url"] = self.url
        payload["source_url"] = self.url
        payload["split_role"] = split_role
        payload["split_leakage_status"] = _source_split_leakage_status(claim_role, install_mode)
        payload["label_balance"] = label_balance
        payload["binary_threshold_calibration"] = calibration_block
        payload["binary_threshold_calibration_allowed"] = calibration_block["allowed"]
        payload["claim_cap"] = _source_claim_cap(label_balance, split_role)
        payload["local_path"] = str(local_root)
        payload["local_status"] = "operator-provided-path" if local_root.exists() else "absent"
        payload["absence_reason"] = "" if local_root.exists() else _source_absence_reason(self, install_mode)
        payload["checksum_plan"] = _source_checksum_plan(self, download_cap)
        inventory = [_asset_inventory_for_source(self, local_root)]
        payload["asset_inventory_schema"] = asset_inventory_schema()
        payload["asset_inventory"] = inventory
        payload["asset_inventory_validation"] = validate_asset_inventory(inventory)
        return payload


DatasetSourceCollection: TypeAlias = tuple[DatasetSource, ...] | list[DatasetSource]
DatasetCommandArg: TypeAlias = str | int | float | Path | DatasetSourceCollection | None


def _payload_rows(payload: dict[str, object], key: str) -> list[dict[str, object]]:
    value = payload.get(key)
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]


def _payload_strings(payload: dict[str, object], key: str) -> list[str]:
    value = payload.get(key)
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _payload_dict(payload: dict[str, object], key: str) -> dict[str, object]:
    value = payload.get(key)
    if not isinstance(value, dict):
        return {}
    return {str(item_key): item_value for item_key, item_value in value.items()}


def _arg_str(kwargs: dict[str, DatasetCommandArg], key: str) -> str | None:
    value = kwargs.get(key)
    return value if isinstance(value, str) else None


def _arg_path(kwargs: dict[str, DatasetCommandArg], key: str, default: Path | str) -> Path | str:
    value = kwargs.get(key)
    return value if isinstance(value, Path | str) else default


def _arg_optional_path(kwargs: dict[str, DatasetCommandArg], key: str) -> Path | None:
    value = kwargs.get(key)
    return value if isinstance(value, Path) else None


def _arg_float(kwargs: dict[str, DatasetCommandArg], key: str, default: float) -> float:
    value = kwargs.get(key)
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    return default


def _arg_int(kwargs: dict[str, DatasetCommandArg], key: str, default: int) -> int:
    value = kwargs.get(key)
    if isinstance(value, bool):
        return default
    return value if isinstance(value, int) else default


def _arg_optional_int(kwargs: dict[str, DatasetCommandArg], key: str) -> int | None:
    value = kwargs.get(key)
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def _arg_sources(kwargs: dict[str, DatasetCommandArg]) -> DatasetSourceCollection | None:
    value = kwargs.get("sources")
    if isinstance(value, list) and all(isinstance(item, DatasetSource) for item in value):
        return value
    if isinstance(value, tuple) and all(isinstance(item, DatasetSource) for item in value):
        return value
    return None


DATASET_SOURCES: tuple[DatasetSource, ...] = (
    DatasetSource(
        key="cifake",
        name="CIFAKE: Real and AI-Generated Synthetic Images",
        priority="P0-bootstrap",
        modalities=("image",),
        access="kaggle",
        url="https://www.kaggle.com/datasets/birdy654/cifake-real-and-ai-generated-synthetic-images",
        size_note="120k CIFAR-sized images; 60k real and 60k Stable Diffusion 1.4 synthetic images.",
        license_note="Kaggle page describes an MIT-style license inherited from CIFAR-10; verify before redistribution.",
        fit="Fast smoke training, CLI eval wiring, calibration and split-leakage tests.",
        download_hint="Use the Kaggle CLI after accepting Kaggle terms, then import the REAL/FAKE folders with `dataset`.",
    ),
    DatasetSource(
        key="genimage",
        name="GenImage",
        priority="P0-core",
        modalities=("image",),
        access="github-google-drive",
        url="https://github.com/GenImage-Dataset/GenImage",
        size_note="Million-scale AI-generated image benchmark built around ImageNet-like real/fake pairs.",
        license_note="Repository points to external dataset storage; record upstream terms and file checksums before use.",
        fit="Primary image benchmark for classic generator generalization and detector comparison.",
        download_hint="Follow the official repository download instructions, then map each generator folder into the manifest source field.",
    ),
    DatasetSource(
        key="ai-genbench",
        name="AI-GenBench",
        priority="P0-core",
        modalities=("image", "benchmark"),
        access="github-huggingface",
        url="https://github.com/MI-BioLab/AI-GenBench",
        size_note="Ongoing benchmark; Hugging Face fake-part mirror is available, real/source file lists are maintained upstream.",
        license_note="Use upstream file lists and source references; do not assume the mirror grants all redistribution rights.",
        fit="Real-world generator coverage and standardized detector evaluation.",
        download_hint="Initialize `third_party/benchmarks/AI-GenBench` and follow its source/fake-part layout before writing a manifest.",
        local_reference="third_party/benchmarks/AI-GenBench",
    ),
    DatasetSource(
        key="openfake",
        name="OpenFake",
        priority="P0-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface-large",
        url="https://huggingface.co/datasets/ComplexDataLab/OpenFake",
        size_note="Large real-world AI-image benchmark with millions of rows and modern proprietary/open-source generator labels.",
        license_note="Dataset card lists CC BY-SA 4.0 with non-commercial restrictions for some proprietary-generator subsets; keep commercial use gated.",
        fit="Modern political/social AI-image holdout and source-label stress test after GenImage and AI-GenBench baselines.",
        download_hint="Use bounded Hugging Face streaming or selected files only; preserve source_model and split metadata before import.",
    ),
    DatasetSource(
        key="dfbench-image25",
        name="DFBench Image25",
        priority="P0-core",
        modalities=("image", "benchmark"),
        access="huggingface",
        url="https://huggingface.co/datasets/DFBench/DFBench_Image25",
        size_note="Image benchmark subset associated with DFBench deepfake image evaluation.",
        license_note="Check Hugging Face dataset card and upstream paper terms before redistribution or commercial use.",
        fit="Straightforward image-classification benchmark for real/fake detector validation.",
        download_hint="Use `huggingface-cli download DFBench/DFBench_Image25 --repo-type dataset` into data/raw/dfbench-image25.",
    ),
    DatasetSource(
        key="aigc-detection-benchmark",
        name="AIGC Detection Benchmark",
        priority="P0-public-smoke",
        modalities=("image", "benchmark"),
        access="huggingface-direct",
        url="https://huggingface.co/datasets/TheKernel01/AIGC-Detection-Benchmark",
        size_note="125,026-image test benchmark with binary real/fake labels and 18 generator/source classes.",
        license_note="Use the Hugging Face dataset card and source repository terms; treat local downloads as evaluation artifacts.",
        fit="Immediate bounded public image smoke tests and generator-level miss reports.",
        download_hint="Use `dataset-fetch --source aigc --rows 200 --out-root data/raw/aigc-smoke`, then `dataset-import --preset aigc`.",
    ),
    DatasetSource(
        key="defactify-ms-cocoai",
        name="Defactify Image Dataset / MS COCOAI",
        priority="P1-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface",
        url="https://huggingface.co/datasets/Rajarshi-Roy-research/Defactify_Image_Dataset",
        size_note="96k-row MS COCO-derived real/synthetic dataset with SD3, SD2.1, SDXL, DALL-E 3, and MidJourney v6 labels.",
        license_note="Review the dataset card and COCO-derived source restrictions before local mirroring or publication.",
        fit="Modern image-generator holdout after the small AIGC smoke path exposes baseline gaps.",
        download_hint="Sample the test split through Hugging Face rows or datasets streaming, preserving Label_A/Label_B generator labels.",
    ),
    DatasetSource(
        key="forgespectrum-114k",
        name="ForgeSpectrum-114K",
        priority="P1-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface-direct",
        url="https://huggingface.co/datasets/hardiksharma6555/forgespectrum-114k",
        size_note="Dataset card describes a multi-domain corpus of 139,756 real and AI-generated images across faces, scenes, documents, scene_text, and id_cards with 66 generators.",
        license_note="Dataset card lists CC-BY-NC-4.0 for annotations; review raw-image source terms before training or redistribution.",
        fit="Cross-dataset generalization and hard-negative/modern-generator stress testing.",
        download_hint="Use `dataset-fetch --source forgespectrum` for bounded rows; preserve path-derived domain/generator labels and expect split/order imbalance.",
    ),
    DatasetSource(
        key="ivy-fake",
        name="Ivy-Fake",
        priority="P1-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface",
        url="https://huggingface.co/datasets/AI-Safeguard/Ivy-Fake",
        size_note="Recent Hugging Face image benchmark for AI-safeguard style fake-image validation.",
        license_note="Review dataset card terms and any derived-source restrictions before local mirroring.",
        fit="Modern generated-image holdout after direct row ingestion is mapped.",
        download_hint="Rows API returns server errors; use clean_data JSONL plus media/image 7z archives only after adding a bounded archive extractor.",
    ),
    DatasetSource(
        key="x-aigd",
        name="X-AIGD",
        priority="P1-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface",
        url="https://huggingface.co/datasets/Coxy7/X-AIGD",
        size_note="Hugging Face splits include labeled_train/labeled_test and unlabeled train/test partitions.",
        license_note="Review labeled/unlabeled terms before using the unlabeled partitions.",
        fit="AI-positive artifact-localization holdout; pair with a separate real-image negative source before binary detector training.",
        download_hint="Use `dataset-fetch --source x-aigd --split labeled_test`; rows contain AI-generated images plus generator and artifact labels.",
    ),
    DatasetSource(
        key="x-aigd-real-gated",
        name="X-AIGD Real Images",
        priority="P2-gated-negative",
        modalities=("image",),
        access="huggingface-gated",
        url="https://huggingface.co/datasets/Coxy7/X-AIGD-real",
        size_note="About 1,028 real images for X-AIGD reproducibility, hosted as a gated Hugging Face dataset.",
        license_note="Non-commercial research terms; requires explicit access approval and does not allow open redistribution.",
        fit="Real-negative companion for X-AIGD AI-positive artifact samples after access is granted.",
        download_hint="Rows API returns 401 without approval; keep this as an authenticated local-only ingestion target.",
    ),
    DatasetSource(
        key="project1-ai-generated-image-detection-2026",
        name="Project1 AI-Generated Image Detection 2026",
        priority="P2-expanded",
        modalities=("image",),
        access="huggingface",
        url="https://huggingface.co/datasets/legenduck/Project1-AI-Generated-Image-Detection-2026",
        size_note="Public Hugging Face image dataset with a train split for AI-generated image detection practice.",
        license_note="Review the dataset card before redistribution or training beyond local experiments.",
        fit="Additional community smoke source after higher-priority labeled datasets are stable.",
        download_hint="Use `dataset-fetch --source project1 --split train|val`; rows API fails, so the downloader uses the public `processed.zip` fallback.",
    ),
    DatasetSource(
        key="community-forensics-small",
        name="Community Forensics Small",
        priority="P0-core",
        modalities=("image",),
        access="huggingface",
        url="https://huggingface.co/datasets/OwensLab/CommunityForensics",
        size_note="Small split is about 11 percent of the full dataset; full dataset is about 1.08 TB and spans 2.7M generated images.",
        license_note="Dataset card lists CC-BY-4.0 research use plus per-generator licenses; preserve metadata.",
        fit="High-diversity generator coverage for unseen-model generalization.",
        download_hint="Start with the Small or Eval split, keep model_name/prompt/subset/split columns in the Deepfake Lens manifest.",
    ),
    DatasetSource(
        key="co-spy-bench",
        name="CO-SPY-Bench",
        priority="P0-core",
        modalities=("image", "benchmark"),
        access="huggingface-github",
        url="https://huggingface.co/datasets/ruojiruoli/Co-Spy-Bench",
        size_note="CO-SPY release describes a benchmark with real-world captions and synthetic images from 22 generator models.",
        license_note="Use the Hugging Face dataset card and CO-SPY repository notes; some in-the-wild samples are intentionally not redistributed.",
        fit="Recent semantic-plus-pixel detector benchmark with broad modern generator coverage.",
        download_hint="Use the CO-SPY repository downloader, then preserve generator and caption-source columns in the manifest.",
        local_reference="third_party/detectors/CO-SPY",
    ),
    DatasetSource(
        key="aigibench",
        name="AIGIBench",
        priority="P1-validation",
        modalities=("image", "benchmark"),
        access="huggingface-github",
        url="https://huggingface.co/datasets/HorizonTEL/AIGIBench",
        size_note="Benchmark organized around multi-source generalization, robustness, augmentation, and test-time preprocessing.",
        license_note="Confirm Hugging Face card and paper terms before redistribution.",
        fit="Robustness/generalization validation after the first detector stack is integrated.",
        download_hint="Download only the evaluation partitions needed for a benchmark-suite holdout root.",
    ),
    DatasetSource(
        key="genimage-plus-plus",
        name="GenImage++",
        priority="P1-validation",
        modalities=("image", "benchmark"),
        access="huggingface",
        url="https://huggingface.co/datasets/Lunahera/genimagepp",
        size_note="Test-only benchmark targeting newer generators such as Flux and SD3 variants.",
        license_note="Treat as evaluation-only unless the dataset card explicitly permits training use.",
        fit="Post-training holdout for modern generator drift.",
        download_hint="Keep this as a locked holdout and do not mix it into calibration or training splits.",
    ),
    DatasetSource(
        key="scale-df",
        name="ScaleDF",
        priority="P1-validation",
        modalities=("image", "text"),
        access="huggingface",
        url="https://huggingface.co/datasets/scaledf/ScaleDF",
        size_note="Large image/text deepfake detection dataset; dataset card describes it as a large-scale deepfake domain set.",
        license_note="Review dataset card license and any source-data restrictions before using beyond research.",
        fit="Stress test for multimodal and face-generation detector claims.",
        download_hint="Sample a bounded subset first; write a manifest with source family and modality tags.",
    ),
    DatasetSource(
        key="hidf",
        name="HiDF",
        priority="P1-validation",
        modalities=("image", "video"),
        access="github-zenodo",
        url="https://github.com/DSAIL-SKKU/HiDF",
        size_note="High-quality human-indistinguishable deepfake set with about 30k images and 4k videos.",
        license_note="Check the Zenodo/GitHub release terms and citation requirements.",
        fit="Hard face/deepfake validation where older artifacts are less obvious.",
        download_hint="Use images for the image detector benchmark and extracted frames for the video path.",
    ),
    DatasetSource(
        key="avgen-bench",
        name="AVGen-Bench",
        priority="P0-video-model-source",
        modalities=("video", "audio", "benchmark"),
        access="huggingface-direct",
        url="https://huggingface.co/datasets/microsoft/AVGen-Bench",
        size_note="Generated audio-video benchmark organized by generator folders such as Sora_2, Veo_3.1, Kling_2.6, Seedance_2, Wan_2.6, and LTX-2.3.",
        license_note="Dataset card lists MIT; it is intended for benchmarking generated audio-video systems rather than model training.",
        fit="Immediate model-specific generated-video smoke tests, source-label manifests, and video frame extraction/evaluation.",
        download_hint="Use `dataset-fetch --source avgen-video --models Sora_2,Veo_3.1_fast,Kling_2.6 --per-model 1`, then run `video --extract` on the downloaded root.",
    ),
    DatasetSource(
        key="asvspoof-2021-df",
        name="ASVspoof 2021 Speech Deepfake Database",
        priority="P0-audio-benchmark",
        modalities=("audio", "benchmark"),
        access="zenodo",
        url="https://zenodo.org/records/4835108",
        size_note="Official ASVspoof 2021 DF evaluation set; Zenodo release lists 34.5 GB of bona fide and spoofed speech for the speech deepfake task.",
        license_note="Zenodo release lists ODC Open Database License v1.0; evaluation keys and metadata are hosted by ASVspoof.",
        fit="Canonical speech deepfake benchmark for audio detector evaluation and comparison with ASVspoof literature.",
        download_hint="Download the DF eval tar parts from Zenodo, then fetch DF keys/metadata from ASVspoof before writing manifests.",
    ),
    DatasetSource(
        key="asvspoof5-2024",
        name="ASVspoof 5 / ASVspoof 2024",
        priority="P0-audio-benchmark",
        modalities=("audio", "benchmark"),
        access="zenodo-huggingface",
        url="https://zenodo.org/records/14498691",
        size_note="Official ASVspoof 5 database used for the 2024 challenge; Zenodo release lists 142.3 GB, about 2,000 crowdsourced speakers, 20-plus spoofing/deepfake attacks, and seven adversarial attacks.",
        license_note="Zenodo release lists Open Data Commons Attribution License v1.0; follow the ASVspoof 5 evaluation plan for comparable results.",
        fit="Current large-scale speech spoofing/deepfake benchmark with crowdsourced speech, adversarial attacks, and standard protocols.",
        download_hint="Download protocols plus train/development/evaluation FLAC tar files from Zenodo or the official mirror, preserving ASVspoof split and attack labels.",
    ),
    DatasetSource(
        key="mlaad",
        name="MLAAD: Multi-Language Audio Anti-Spoofing Dataset",
        priority="P1-audio",
        modalities=("audio", "benchmark"),
        access="huggingface",
        url="https://deepfake-demo.aisec.fraunhofer.de/mlaad",
        size_note="Version 10 paper describes 1002.9 hours of synthetic voice in 54 languages from 175 TTS models; the dataset page notes synthetic audio only.",
        license_note="Dataset page lists CC BY-NC 4.0; pair with M-AILABS real audio under its own terms before binary training or evaluation.",
        fit="Multilingual audio deepfake generalization benchmark and training source for out-of-domain TTS model coverage.",
        download_hint="Download MLAAD via the official Hugging Face link, then join only locally permitted M-AILABS bona fide audio in the manifest.",
    ),
    DatasetSource(
        key="wavefake",
        name="WaveFake",
        priority="P1-audio",
        modalities=("audio", "benchmark"),
        access="zenodo",
        url="https://zenodo.org/records/5642694",
        size_note="Zenodo release provides 104,885 generated 16-bit PCM WAV clips, about 175 hours, across multiple vocoder/TTS architectures and two languages.",
        license_note="Zenodo release lists CC-BY-SA 4.0 and does not redistribute the LJSpeech or JSUT reference audio.",
        fit="Vocoder-focused audio deepfake benchmark for synthetic speech detector smoke tests and generator generalization checks.",
        download_hint="Download `generated_audio.zip` from Zenodo and add permitted LJSpeech/JSUT bona fide references separately if binary labels are needed.",
    ),
    DatasetSource(
        key="ntire-robust-aigen-2026-public-test",
        name="NTIRE 2026 Robust AI-Generated Image Detection Public Test",
        priority="P1-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface-public-test-unlabeled",
        url="https://huggingface.co/datasets/deepfakesMSU/NTIRE-RobustAIGenDetection-test-public",
        size_note="Public 2.5k-image CVPR/NTIRE 2026 test set with in-the-wild transformations; public labels are not included.",
        license_note="Use for inference-only robustness smoke reports unless official challenge labels are available.",
        fit="Metadata-stripped and transformed image stress testing without leaking label names into the detector.",
        download_hint="Download `test_images.zip`, run `scan`/`content-provenance`, and keep it out of supervised metrics until labels are available.",
    ),
    DatasetSource(
        key="ai-visual-evidence",
        name="AI Visual Evidence Dataset",
        priority="P1-modern-image",
        modalities=("image", "benchmark"),
        access="huggingface",
        url="https://huggingface.co/datasets/EarthDefenser/ai-visual-evidence",
        size_note="1,400 legal-evidence images: 200 authentic images and 1,200 AI-generated counterparts across six current image generators.",
        license_note="Dataset card lists CC BY-SA 4.0; preserve model/category metadata and upstream attribution.",
        fit="Modern evidence-style image holdout with GPT-Image, Gemini image, Flux, Hunyuan, and Qwen generator labels.",
        download_hint="Use bounded Hugging Face download or selected file sampling, then import `metadata.csv` into a manifest with generator/source_label columns.",
    ),
    DatasetSource(
        key="hemg",
        name="Hemg Deepfake and Real Images",
        priority="P1-face-image",
        modalities=("image", "benchmark"),
        access="huggingface-community",
        url="https://huggingface.co/datasets/Hemg/deepfake-and-real-images",
        size_note="Community real/deepfake image dataset; use as a face/image sanity check rather than a primary benchmark.",
        license_note="Dataset card is sparse; require operator license review, checksums, and leakage audit before training or metric claims.",
        fit="Small public face-image regression pack for checking whether general image detectors miss obvious deepfake/real examples.",
        download_hint="Mirror only a tiny reviewed subset, then import with explicit split, label source, and checksum metadata.",
    ),
    DatasetSource(
        key="kubasad",
        name="KubasadNisha Deepfake Detection Dataset V3",
        priority="P1-face-image",
        modalities=("image", "benchmark"),
        access="huggingface-community",
        url="https://huggingface.co/datasets/KubasadNisha/deepfake-detection-dataset-v3",
        size_note="Small image dataset duplicated from a public deepfake-detection V3 set with labels, explanations, and CAM overlays.",
        license_note="Dataset card is community-provided; verify duplication lineage and redistribution terms before use beyond smoke/evaluation.",
        fit="Explanation-rich public image smoke set for face/manipulation report wording and small regression checks.",
        download_hint="Use as manual-gated evaluation only until lineage, labels, and split leakage are independently reviewed.",
    ),
    DatasetSource(
        key="synthforensics",
        name="SynthForensics",
        priority="P1-video",
        modalities=("video", "image", "benchmark"),
        access="huggingface-large",
        url="https://huggingface.co/datasets/SynthForensics/SynthForensics",
        size_note="Large synthetic-video forensics dataset with in-domain, out-of-domain, and legacy benchmark splits; dataset card lists about 299 GB.",
        license_note="Dataset card lists CC BY-NC 4.0; use bounded evaluation samples and do not redistribute raw clips.",
        fit="Modern video-generator and legacy face-forensics validation after AVGen smoke testing.",
        download_hint="Sample a tiny generator-balanced subset first, extract frames, and keep in/out-of-domain split labels in sidecars.",
    ),
    DatasetSource(
        key="mnw-witness",
        name="Microsoft-Northwestern-WITNESS Benchmark",
        priority="P1-eval-only",
        modalities=("image", "video", "audio", "benchmark"),
        access="publication-evaluation",
        url="https://www.microsoft.com/en-us/research/publication/the-microsoft-northwestern-witness-benchmark-for-deepfake-detection/",
        size_note="Publication describes 50k+ generated and real-world suspicious artifacts across images, video, and audio with expert annotation.",
        license_note="Evaluation-only; publication states it cannot be used for training or commercial purposes.",
        fit="High-stakes evaluation protocol reference and future held-out benchmark target.",
        download_hint="Track access/release terms and keep it outside training pipelines; use only for evaluation reports.",
    ),
    DatasetSource(
        key="c2pa-public-test-files",
        name="C2PA Public Test Files",
        priority="P1-provenance-eval",
        modalities=("image", "video", "benchmark"),
        access="github",
        url="https://github.com/c2pa-org/public-testfiles",
        size_note="Official C2PA interoperability and conformance-style public test files with good and bad provenance cases.",
        license_note="Repository uses CC BY-SA 4.0; treat as provenance-verifier regression material, not detector training data.",
        fit="Positive and negative C2PA regression pack for content-provenance and verifier sidecar tests.",
        download_hint="Clone or fetch selected small test files, record version folder and checksum, then keep in held-out provenance fixtures.",
    ),
    DatasetSource(
        key="synthetic-face-sdxl-instantid-bench",
        name="Synthetic Face Detection Benchmark: SDXL plus InstantID",
        priority="P1-community",
        modalities=("image",),
        access="huggingface-community",
        url="https://huggingface.co/datasets/danb21/synthetic-face-sdxl-instantid-bench",
        size_note="Recent community benchmark with generated-side SDXL plus InstantID source material and detector comparison notes.",
        license_note="Community dataset; inspect source manifest, consent assumptions, and leakage risks before training.",
        fit="Fresh community holdout for personalized face generation failure modes.",
        download_hint="Use as an evaluation-only challenge set until provenance and label quality are independently reviewed.",
    ),
    DatasetSource(
        key="chameleon-aide",
        name="Chameleon",
        priority="P1-validation",
        modalities=("image", "benchmark"),
        access="request-email",
        url="https://github.com/shilinyan99/AIDE",
        size_note="AIDE release describes Chameleon as a challenging real-world AI-generated image benchmark.",
        license_note="Repository states academic research only and requires email access; commercial use is prohibited.",
        fit="Hard human-perception benchmark for checking whether detectors fail on polished online AI imagery.",
        download_hint="Request access through the AIDE repository contact and keep it as a held-out evaluation set.",
        local_reference="third_party/detectors/AIDE",
    ),
    DatasetSource(
        key="faceforensics-plus-plus",
        name="FaceForensics++",
        priority="P1-video",
        modalities=("image", "video"),
        access="request-download",
        url="https://github.com/ondyari/FaceForensics",
        size_note="Classic facial manipulation video benchmark with multiple manipulation methods and compression levels.",
        license_note="Requires official access flow; respect accepted terms and do not mirror raw videos.",
        fit="Video/frame extraction path validation and comparison with older deepfake literature.",
        download_hint="Request access, download official splits, then extract frames into labeled split folders.",
    ),
    DatasetSource(
        key="celeb-df-v2",
        name="Celeb-DF v2",
        priority="P1-video",
        modalities=("image", "video"),
        access="request-download",
        url="https://github.com/yuezunli/celeb-deepfakeforensics",
        size_note="Large celebrity deepfake video dataset; commonly cited with 590 real and 5,639 fake videos.",
        license_note="Use only through the official request/download channel and cite upstream work.",
        fit="Harder face-video benchmark than early low-quality deepfake sets.",
        download_hint="After access approval, extract frame folders and keep video id metadata in the manifest.",
    ),
    DatasetSource(
        key="dfdc",
        name="Deepfake Detection Challenge Dataset",
        priority="P1-video",
        modalities=("image", "video"),
        access="kaggle",
        url="https://www.kaggle.com/c/deepfake-detection-challenge/data",
        size_note="Large-scale video challenge dataset from the Kaggle DFDC competition.",
        license_note="Kaggle competition terms apply; avoid committing or mirroring raw downloaded videos.",
        fit="Broad video benchmark and stress test for scan planning, chunking, caching, and temporal consistency.",
        download_hint="Use Kaggle competition download after accepting terms, then run `video --extract` to build frame roots.",
    ),
    DatasetSource(
        key="av-deepfake1m",
        name="AV-Deepfake1M",
        priority="P1-video",
        modalities=("video", "audio", "benchmark"),
        access="github-request",
        url="https://github.com/ControlNet/AV-Deepfake1M",
        size_note="Million-scale audio-visual deepfake benchmark target; useful for video plus audio/manipulation drift once access is approved.",
        license_note="Follow the official repository and paper terms; do not mirror raw clips or derived face crops.",
        fit="Large modern video validation after the local frame pipeline is stable.",
        download_hint="Use a bounded clip subset first, extract frames with `video --extract`, and keep audio/manipulation labels in the manifest notes.",
    ),
    DatasetSource(
        key="fakeavceleb",
        name="FakeAVCeleb",
        priority="P1-video",
        modalities=("video", "audio", "benchmark"),
        access="github-request",
        url="https://github.com/DASH-Lab/FakeAVCeleb",
        size_note="NeurIPS Datasets and Benchmarks audio-video dataset with real/fake audio-video combinations, synthesized cloned audio, and celebrity clips across four ethnic backgrounds.",
        license_note="Repository states data is released through request forms, while code is MIT; confirm consent and download terms before local storage or publication.",
        fit="Audio-visual manipulation benchmark for multimodal detector baselines, audio extraction checks, and fake-type label preservation.",
        download_hint="Request access through the official form, start with a tiny real/fake clip subset, extract audio plus frames, and preserve fake-type labels as source_label/generator.",
    ),
    DatasetSource(
        key="deeperforensics-1.0",
        name="DeeperForensics-1.0",
        priority="P1-video",
        modalities=("video", "benchmark"),
        access="request-download",
        url="https://github.com/EndlessSora/DeeperForensics-1.0",
        size_note="Large-scale high-quality face forgery video benchmark designed for robustness to real-world perturbations.",
        license_note="Use the official access workflow and respect non-redistribution requirements.",
        fit="Harder robustness validation for frame extraction, temporal consistency, and compression stress.",
        download_hint="After access approval, map perturbation/compression metadata into split/source fields before eval.",
    ),
    DatasetSource(
        key="deepfakebench",
        name="DeepfakeBench",
        priority="P1-benchmark",
        modalities=("image", "video", "benchmark"),
        access="github",
        url="https://github.com/SCLBD/DeepfakeBench",
        size_note="Benchmark framework rather than one downloadable dataset; provides standardized data management and detector recipes.",
        license_note="Dataset availability follows each referenced upstream dataset, not the benchmark code license alone.",
        fit="Cross-checking evaluation protocol and detector baselines.",
        download_hint="Use as a benchmark adapter reference; map its dataset JSON conventions to Deepfake Lens manifests.",
        local_reference="third_party/benchmarks/DeepfakeBench",
    ),
    DatasetSource(
        key="df40",
        name="DF40",
        priority="P2-expanded",
        modalities=("image", "video", "benchmark"),
        access="github",
        url="https://github.com/YZY-stack/DF40",
        size_note="Next-generation benchmark covering 40 distinct deepfake techniques.",
        license_note="Confirm repository dataset access terms and per-source restrictions.",
        fit="Expanded technique diversity after core image/video baselines are stable.",
        download_hint="Use as a later benchmark-suite target because coverage is broad and ingestion mapping may be heavier.",
    ),
    DatasetSource(
        key="b-free-training-data",
        name="B-Free Training Dataset",
        priority="P2-expanded",
        modalities=("image",),
        access="project-download",
        url="https://www.grip.unina.it/download/prog/B-Free/training_data/",
        size_note="B-Free notes list 51,517 COCO real images and 309,102 Stable Diffusion 2.1 generated images.",
        license_note="Repository notes nonprofit/informational use under its included license; verify before reuse.",
        fit="Bias-free training recipe reference and additional COCO/SD2.1 coverage.",
        download_hint="Download from the GRIP project page, validate md5 sums, then import train_list.csv and valid_list.csv.",
        local_reference="third_party/detectors/B-Free/training_data",
    ),
    DatasetSource(
        key="fire-preprocessed-diffusionforensics",
        name="FIRE Preprocessed DiffusionForensics",
        priority="P2-expanded",
        modalities=("image",),
        access="github-google-drive",
        url="https://github.com/Chuchad/FIRE",
        size_note="FIRE provides preprocessed DiffusionForensics ImageNet and LSUN bedroom train/test links.",
        license_note="FIRE code is MIT, but dataset terms follow DiffusionForensics/DIRE and linked data sources.",
        fit="Frequency-guided reconstruction detector reproduction and diffusion-domain stress testing.",
        download_hint="Use FIRE data preparation links, then keep imagenet/lsun and generator labels as manifest source fields.",
        local_reference="third_party/detectors/FIRE",
    ),
    DatasetSource(
        key="fakeparts",
        name="FakePartsBench",
        priority="P2-expanded",
        modalities=("video",),
        access="github-huggingface",
        url="https://huggingface.co/datasets/hi-paris/FakeParts",
        size_note="25k-plus AI-generated videos with pixel- and frame-level annotations for full and partial deepfakes; mirrors include direct model folders for Sora, Veo2, CogVideoX, HunyuanVideo, LTXVideo, Mochi, Open-Sora, and Wan.",
        license_note="Check repository and Hugging Face dataset card before training or redistribution.",
        fit="Localization and partial-deepfake evaluation once the temporal/localization path matures.",
        download_hint="Use AVGen-Bench first for tiny direct downloads; use FakeParts as the heavier second-stage benchmark after storage and annotation mapping are planned.",
    ),
    DatasetSource(
        key="mavos-dd",
        name="MAVOS-DD",
        priority="P2-expanded",
        modalities=("video", "segmentation", "benchmark"),
        access="research-reference",
        url="https://arxiv.org/search/?query=MAVOS-DD&searchtype=all",
        size_note="Video manipulation/object-segmentation reference to track for partial or localized video forgery evaluation.",
        license_note="Treat as watchlist until an official dataset card/repository and redistribution terms are verified.",
        fit="Future localized video manipulation benchmark, especially when frame masks are available.",
        download_hint="Do not use for training until an official source and label schema are confirmed.",
    ),
    DatasetSource(
        key="ai-face-fairness",
        name="AI-Face FairnessBench",
        priority="P2-expanded",
        modalities=("image", "benchmark"),
        access="github",
        url="https://github.com/Purdue-M2/AI-Face-FairnessBench",
        size_note="Million-scale AI-generated face dataset and fairness benchmark.",
        license_note="Review upstream access/license terms and demographic-annotation handling requirements.",
        fit="Fairness and demographic performance audits for face-focused detectors.",
        download_hint="Use after core metrics exist; report per-demographic metrics separately from global accuracy.",
    ),
    DatasetSource(
        key="chiefs-dfd",
        name="CHIEFS-DFD / READFake",
        priority="P2-expanded",
        modalities=("image",),
        access="github",
        url="https://github.com/READFake/CHIEFS-DFD-Dataset",
        size_note="Compact facial image dataset combining real and deepfake sources across resolutions and conditions.",
        license_note="Derived from multiple sources; verify every inherited dataset term before redistribution.",
        fit="Small face-specific sanity set and low-resolution stress checks.",
        download_hint="Use as a supplemental face-image benchmark, not as the only training set.",
    ),
    DatasetSource(
        key="mage",
        name="MAGE: Machine-generated Text Detection in the Wild",
        priority="P1-text",
        modalities=("text",),
        access="github-huggingface",
        url="https://github.com/yafuly/MAGE",
        size_note="Text generated by 27 mainstream LLMs across multiple sources and testbeds.",
        license_note="Use the official repository/Hugging Face instructions and cite the ACL 2024 paper.",
        fit="Upgrade path for the current lightweight AI-text heuristics.",
        download_hint="Convert text rows into Deepfake Lens text manifests with generator/model and domain columns.",
    ),
    DatasetSource(
        key="raid-text",
        name="RAID: Robust AI Detection",
        priority="P1-text",
        modalities=("text",),
        access="github-huggingface-kaggle",
        url="https://github.com/liamdugan/raid",
        size_note="Large benchmark for AI-generated text detection, including adversarial robustness evaluation.",
        license_note="Check official RAID repository and hosted dataset terms before redistribution.",
        fit="Robustness testing for AI text detector claims.",
        download_hint="Keep adversarial attack metadata and report attacked versus clean performance separately.",
    ),
    DatasetSource(
        key="raid-image",
        name="RAID Image",
        priority="P2-expanded",
        modalities=("image",),
        access="github-huggingface",
        url="https://github.com/pralab/RAID",
        size_note="Dataset for adversarial robustness of AI-generated image detectors.",
        license_note="Use the official Hugging Face dataset referenced by the repository and paper.",
        fit="Adversarial image robustness benchmark after baseline image accuracy is established.",
        download_hint="Use as evaluation-only unless the license and attack-generation protocol are fully recorded.",
    ),
    DatasetSource(
        key="genvidbench",
        name="GenVidBench",
        priority="P1-large-video",
        modalities=("video", "benchmark"),
        access="github-huggingface-large",
        url="https://huggingface.co/datasets/jian-0/GenVidBench",
        size_note="Paper describes a 6.78M-video AI-generated video detection benchmark.",
        license_note="Review the Hugging Face dataset card, repository license, and storage terms before local mirroring.",
        fit="Second-stage large-scale generated-video validation after AVGen smoke tests.",
        download_hint="Use bounded manifest sampling only; do not mirror the full 6.78M-video corpus into the local repo.",
    ),
    DatasetSource(
        key="mirage",
        name="MIRAGE",
        priority="P3-watchlist",
        modalities=("image", "benchmark"),
        access="paper-watchlist",
        url="https://ojs.aaai.org/index.php/AAAI/article/view/37421",
        size_note="Recent in-the-wild AI-generated image detection dataset paper with human-curated and pipeline-generated subsets.",
        license_note="Track official dataset release and terms before ingestion.",
        fit="Future social/web-distribution benchmark coverage.",
        download_hint="Keep as watchlist until official dataset/card is available and stable.",
    ),
)


def list_dataset_sources(
    *,
    modality: str | None = None,
    priority: str | None = None,
    query: str | None = None,
) -> dict[str, object]:
    sources = _selected_sources(modality=modality, priority=priority, query=query)
    return {
        "version": "deepfake-lens-dataset-sources-v1",
        "researched_at": RESEARCHED_AT,
        "count": len(sources),
        "filters": {"modality": modality, "priority": priority, "query": query},
        "priorities": _priority_counts(sources),
        "modalities": _modality_counts(sources),
        "sources": [source.to_json() for source in sources],
    }


def write_dataset_sources_json(path: Path, **filters: str | None) -> dict[str, object]:
    payload = list_dataset_sources(**filters)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_dataset_sources_markdown(path: Path, **filters: str | None) -> dict[str, object]:
    payload = list_dataset_sources(**filters)
    lines = [
        "# Deepfake Lens Dataset Sources",
        "",
        f"Researched: {payload['researched_at']}",
        "",
        "This catalog records public or requestable datasets to validate Deepfake Lens. It is not a downloader.",
        "Accept upstream terms, keep checksums, and write a local manifest before claiming benchmark quality.",
        "",
        "| Priority | Key | Claim Role | Split Role | Modalities | Access Mode | Install Mode | Redistribution | Commercial Use | Download Cap | Leakage | Fit | URL |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in _payload_rows(payload, "sources"):
        modalities = ", ".join(_payload_strings(row, "modalities"))
        fit = _escape_markdown_cell(str(row.get("fit", "")))
        lines.append(
            f"| {row.get('priority', '')} | `{row.get('key', '')}` | {row.get('claim_role', '')} | "
            f"{row.get('split_role', '')} | {modalities} | {row.get('access_mode', '')} | {row.get('install_mode', '')} | "
            f"{row.get('redistribution', '')} | {row.get('commercial_use_status', '')} | "
            f"{row.get('download_cap', '')} | {row.get('split_leakage_status', '')} | {fit} | {row.get('url', '')} |"
        )
    lines.extend(
        [
            "",
            "## Acquisition Notes",
            "",
        ]
    )
    for row in _payload_rows(payload, "sources"):
        lines.extend(
            [
                f"### {row.get('name', '')}",
                "",
                f"- Key: `{row.get('key', '')}`",
                f"- Size: {row.get('size_note', '')}",
                f"- License: {row.get('license_note', '')}",
                f"- Claim role: `{row.get('claim_role', '')}`",
                f"- Split role: `{row.get('split_role', '')}`",
                f"- Split leakage status: `{row.get('split_leakage_status', '')}`",
                f"- Label balance: `{row.get('label_balance', '')}`",
                f"- Binary threshold calibration: `{_payload_dict(row, 'binary_threshold_calibration').get('status', '')}`",
                f"- Claim cap: `{row.get('claim_cap', '')}`",
                f"- Access mode: `{row.get('access_mode', '')}`",
                f"- Install mode: `{row.get('install_mode', '')}`",
                f"- Redistribution: `{row.get('redistribution', '')}`",
                f"- Commercial use status: `{row.get('commercial_use_status', '')}`",
                f"- Download cap: `{row.get('download_cap', '')}`",
                f"- Checksum plan: {row.get('checksum_plan', '')}",
                f"- Local path: `{row.get('local_path', '')}`",
                f"- Local status: `{row.get('local_status', '')}`",
                f"- Absence reason: {row.get('absence_reason', '')}",
                f"- Citation/source URL: {row.get('citation_url', '')}",
                f"- Full mirror allowed: `{row.get('full_mirror_allowed', False)}`",
                f"- Download hint: {row.get('download_hint', '')}",
                "",
            ]
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def verify_dataset_sources(
    *,
    sources: tuple[DatasetSource, ...] | list[DatasetSource] | None = None,
    root: Path | None = None,
    timeout_seconds: float = 8.0,
    limit: int | None = None,
) -> dict[str, object]:
    selected = list(sources or DATASET_SOURCES)
    if limit is not None:
        selected = selected[: max(0, limit)]
    root_path = root or Path.cwd()
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(selected)))) as executor:
        futures = {
            executor.submit(_verify_dataset_source, source, root_path, timeout_seconds): index
            for index, source in enumerate(selected)
        }
        rows: list[dict[str, object] | None] = [None] * len(selected)
        for future in as_completed(futures):
            rows[futures[future]] = future.result()
    verified_rows = [row for row in rows if isinstance(row, dict)]
    summary = _verification_summary(verified_rows)
    return {
        "version": "deepfake-lens-dataset-source-verification-v1",
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "count": len(verified_rows),
        "summary": summary,
        "sources": verified_rows,
    }


def write_dataset_source_verification(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = verify_dataset_sources(
        sources=_arg_sources(kwargs),
        root=_arg_optional_path(kwargs, "root"),
        timeout_seconds=_arg_float(kwargs, "timeout_seconds", 8.0),
        limit=_arg_optional_int(kwargs, "limit"),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_dataset_acquisition_plan(
    *,
    modality: str | None = None,
    priority: str | None = None,
    query: str | None = None,
    data_root: Path | str = Path("data/raw"),
    artifact_root: Path | str = Path("artifacts/datasets"),
) -> dict[str, object]:
    sources = _selected_sources(modality=modality, priority=priority, query=query)
    return {
        "version": "deepfake-lens-dataset-acquisition-plan-v1",
        "researched_at": RESEARCHED_AT,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "source_count": len(sources),
        "filters": {"modality": modality, "priority": priority, "query": query},
        "purpose": "Turn source verification into an auditable local dataset-acquisition checklist.",
        "verification_gaps_addressed": [
            "URL reachability does not prove account access or accepted terms.",
            "Repository or dataset pages do not prove redistribution rights.",
            "A successful download does not prove file integrity without checksums or fingerprints.",
            "Folder names do not prove label quality, split isolation, or source provenance.",
            "Detector claims are not benchmark-ready until manifests, audits, splits, and holdouts are recorded.",
        ],
        "global_guardrails": [
            "Do not commit raw datasets, checkpoints, private access tokens, generated benchmark outputs, or access-controlled media.",
            "Record accepted terms, license notes, citation text, and upstream URL before ingestion.",
            "Keep raw archives or source folders outside third_party/ unless redistribution is explicitly allowed.",
            "Run manifest fingerprints, audit, provenance, split, robustness, and benchmark commands before using a dataset for claims.",
            "Keep recent community and request-gated sources evaluation-only until provenance and label quality are independently reviewed.",
        ],
        "sources": [_acquisition_source_plan(source, Path(data_root), Path(artifact_root)) for source in sources],
    }


def write_dataset_acquisition_plan(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_dataset_acquisition_plan(
        modality=_arg_str(kwargs, "modality"),
        priority=_arg_str(kwargs, "priority"),
        query=_arg_str(kwargs, "query"),
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/datasets")),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_dataset_acquisition_plan_markdown(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_dataset_acquisition_plan(
        modality=_arg_str(kwargs, "modality"),
        priority=_arg_str(kwargs, "priority"),
        query=_arg_str(kwargs, "query"),
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/datasets")),
    )
    lines = [
        "# Deepfake Lens Dataset Acquisition Plan",
        "",
        f"Generated: {payload['generated_at']}",
        f"Sources: {payload['source_count']}",
        "",
        "This plan closes the gap between lightweight source verification and claimable local benchmark data.",
        "",
        "## Verification Gaps Addressed",
        "",
    ]
    for item in _payload_strings(payload, "verification_gaps_addressed"):
        lines.append(f"- {item}")
    lines.extend(["", "## Global Guardrails", ""])
    for item in _payload_strings(payload, "global_guardrails"):
        lines.append(f"- {item}")
    lines.extend(["", "## Source Checklists", ""])
    for row in _payload_rows(payload, "sources"):
        commands = _payload_strings(row, "commands")
        gates = _payload_strings(row, "human_gates")
        lines.extend(
            [
                f"### {row.get('name', '')}",
                "",
                f"- Key: `{row.get('key', '')}`",
                f"- Priority: {row.get('priority', '')}",
                f"- Access: {row.get('access', '')}",
                f"- Local root: `{row.get('recommended_local_root', '')}`",
                f"- Terms record: `{row.get('terms_record_path', '')}`",
                f"- Checksum manifest: `{row.get('checksum_manifest_path', '')}`",
                f"- Import manifest: `{row.get('import_manifest_path', '')}`",
                f"- License note: {row.get('license_note', '')}",
                "",
                "Human gates:",
            ]
        )
        for gate in gates:
            lines.append(f"- {gate}")
        lines.extend(["", "Commands:", ""])
        for command in commands:
            lines.extend(["```sh", str(command), "```", ""])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def build_benchmark_scaffold(
    *,
    modality: str | None = None,
    priority: str | None = None,
    query: str | None = None,
    data_root: Path | str = Path("data/raw"),
    artifact_root: Path | str = Path("artifacts/benchmarks"),
) -> dict[str, object]:
    sources = _selected_sources(modality=modality, priority=priority, query=query)
    rows = [_benchmark_scaffold_row(source, Path(data_root), Path(artifact_root)) for source in sources]
    comes_out = [row for row in rows if row["expected_result"] == "comes_out"]
    does_not_come_out = [row for row in rows if row["expected_result"] == "does_not_come_out"]
    return {
        "version": "deepfake-lens-benchmark-scaffold-v1",
        "researched_at": RESEARCHED_AT,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "filters": {"modality": modality, "priority": priority, "query": query},
        "artifact_layout": {
            "data_root": str(Path(data_root)),
            "artifact_root": str(Path(artifact_root)),
            "per_source": [
                "terms.json",
                "checksums.sha256",
                "manifest.json",
                "audit.json",
                "provenance.json",
                "split.json",
                "benchmark.json",
                "source-eval.json",
                "support-summary.md",
            ],
        },
        "support_summary": {
            "comes_out_count": len(comes_out),
            "does_not_come_out_count": len(does_not_come_out),
            "comes_out": [str(row["key"]) for row in comes_out],
            "does_not_come_out": [str(row["key"]) for row in does_not_come_out],
        },
        "source_support_matrix": rows,
    }


def write_benchmark_scaffold(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_benchmark_scaffold(
        modality=_arg_str(kwargs, "modality"),
        priority=_arg_str(kwargs, "priority"),
        query=_arg_str(kwargs, "query"),
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/benchmarks")),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_commercial_dataset_matrix(
    *,
    data_root: Path | str = Path("data/raw"),
    artifact_root: Path | str = Path("artifacts/dataset-matrix/manifests"),
) -> dict[str, object]:
    data_root_path = Path(data_root)
    artifact_root_path = Path(artifact_root)
    lane_specs = (
        ("image", ("aigc-detection-benchmark", "genimage", "dfbench-image25"), 200),
        ("video", ("avgen-bench", "dfdc", "faceforensics-plus-plus"), 24),
        ("audio", ("asvspoof5-2024", "mlaad", "wavefake"), 120),
        ("provenance", ("ntire-robust-aigen-2026-public-test",), 12),
        ("watermark", ("ai-visual-evidence",), 12),
        ("hard_examples", ("forgespectrum-114k", "x-aigd", "synthforensics"), 50),
    )
    lanes = [
        _commercial_dataset_lane(lane, source_keys, sample_threshold, data_root_path, artifact_root_path)
        for lane, source_keys, sample_threshold in lane_specs
    ]
    fetches = [
        build_dataset_fetch_dry_run(source_key, out_root=data_root_path / source_key)
        for source_key in ("aigc-detection-benchmark", "avgen-bench", "asvspoof5-2024")
    ]
    return {
        "version": "deepfake-lens-commercial-dataset-matrix-v1",
        "researched_at": RESEARCHED_AT,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "data_root": str(data_root_path),
        "artifact_root": str(artifact_root_path),
        "split_policy": {
            "required_disjoint_splits": ["train", "calibration", "held-out", "regression"],
            "disjoint_key": "fingerprint",
            "label_source_required": True,
            "path_label_source_allowed": False,
            "notes": [
                "Do not infer benchmark truth from directory names unless an upstream manifest maps paths to labels.",
                "A fingerprint may not appear in more than one split group.",
                "Hard examples stay in regression/hard-example manifests and never promote held-out scores.",
            ],
        },
        "lanes": lanes,
        "dry_run_fetches": fetches,
    }


def write_commercial_dataset_matrix(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_commercial_dataset_matrix(
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/dataset-matrix/manifests")),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_dataset_fetch_dry_run(source_key: str, *, out_root: Path | str, rows: int = 100) -> dict[str, object]:
    source = _source_by_key(source_key)
    local_root = Path(out_root)
    modality = _primary_modality(source)
    artifact_dir = Path("artifacts/dataset-matrix/manifests") / source.key
    return {
        "version": "deepfake-lens-dataset-fetch-dry-run-v1",
        "dry_run": True,
        "source_key": source.key,
        "source_name": source.name,
        "modality": modality,
        "modalities": list(source.modalities),
        "access": source.access,
        "url": source.url,
        "license_note": source.license_note,
        "download_hint": source.download_hint,
        "requested_rows": max(1, int(rows)),
        "out_root": str(local_root),
        "network_writes": "disabled",
        "expected_paths": {
            "raw_root": str(local_root),
            "terms": str(artifact_dir / "terms.json"),
            "checksums": str(artifact_dir / "checksums.sha256"),
            "manifest": str(artifact_dir / "manifest.json"),
            "split_validation": str(artifact_dir / "split-validation.json"),
            "audit": str(artifact_dir / "audit.json"),
            "benchmark": str(artifact_dir / "benchmark.json"),
        },
        "next_commands": _dry_run_next_commands(source, local_root, artifact_dir),
    }


def write_benchmark_support_matrix_markdown(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_benchmark_scaffold(
        modality=_arg_str(kwargs, "modality"),
        priority=_arg_str(kwargs, "priority"),
        query=_arg_str(kwargs, "query"),
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/benchmarks")),
    )
    summary = _payload_dict(payload, "support_summary")
    lines = [
        "# Deepfake Lens Benchmark Support Matrix",
        "",
        f"Generated: {payload['generated_at']}",
        f"Comes out: {summary.get('comes_out_count', 0)}",
        f"Does not come out: {summary.get('does_not_come_out_count', 0)}",
        "",
        "## Comes Out",
        "",
    ]
    for key in _payload_strings(summary, "comes_out"):
        lines.append(f"- `{key}`")
    lines.extend(["", "## Does Not Come Out", ""])
    for key in _payload_strings(summary, "does_not_come_out"):
        lines.append(f"- `{key}`")
    lines.extend(
        [
            "",
            "## Matrix",
            "",
            "| Result | Priority | Key | Access | Artifact Dir | Reason |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for row in _payload_rows(payload, "source_support_matrix"):
        lines.append(
            f"| {row.get('expected_result', '')} | {row.get('priority', '')} | `{row.get('key', '')}` | "
            f"{row.get('access', '')} | `{row.get('artifact_dir', '')}` | "
            f"{_escape_markdown_cell(str(row.get('reason', '')))} |"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def build_ntire_transform_matrix(
    *,
    data_root: Path | str = Path("data/raw"),
    artifact_root: Path | str = Path("artifacts/ntire-matrix"),
    samples_per_cell: int = 20,
) -> dict[str, object]:
    data_root_path = Path(data_root)
    artifact_root_path = Path(artifact_root)
    rows = []
    for group_key, generator_names in NTIRE_STYLE_GENERATOR_GROUPS:
        for transform in NTIRE_STYLE_TRANSFORMS:
            cell_key = f"{group_key}__{transform}"
            cell_data = data_root_path / group_key / transform
            cell_artifacts = artifact_root_path / cell_key
            rows.append(
                {
                    "cell_key": cell_key,
                    "generator_group": group_key,
                    "generators": list(generator_names),
                    "transform": transform,
                    "sample_target": samples_per_cell,
                    "data_dir": str(cell_data),
                    "artifact_dir": str(cell_artifacts),
                    "required_artifacts": {
                        "manifest": str(cell_artifacts / "manifest.json"),
                        "scan": str(cell_artifacts / "scan.json"),
                        "benchmark": str(cell_artifacts / "benchmark.json"),
                        "source_eval": str(cell_artifacts / "source-eval.json"),
                    },
                    "scoring": {
                        "ai_detection": ["accuracy", "precision", "recall", "fpr", "auroc", "average_precision"],
                        "source_attribution": ["top1_accuracy", "unknown_reject_rate", "open_set_false_attribution_rate"],
                        "robustness_delta": ["score_delta_vs_clean", "source_top1_drop_vs_clean", "unknown_reject_delta_vs_clean"],
                    },
                    "commands": [
                        (
                            "python -m deepfake_lens dataset "
                            f"{_shell_quote_path(cell_data)} --manifest-out {_shell_quote_path(cell_artifacts / 'manifest.json')} "
                            f"--audit-out {_shell_quote_path(cell_artifacts / 'audit.json')} "
                            f"--provenance-json-out {_shell_quote_path(cell_artifacts / 'provenance.json')}"
                        ),
                        (
                            "python -m deepfake_lens scan "
                            f"{_shell_quote_path(cell_data)} --recursive --pixel deep "
                            f"--json-out {_shell_quote_path(cell_artifacts / 'scan.json')} --format json"
                        ),
                        (
                            "python -m deepfake_lens benchmark "
                            f"{_shell_quote_path(cell_data)} --manifest {_shell_quote_path(cell_artifacts / 'manifest.json')} "
                            f"--pixel-modes off,fast,deep --json-out {_shell_quote_path(cell_artifacts / 'benchmark.json')}"
                        ),
                    ],
                }
            )
    return {
        "version": "deepfake-lens-ntire-style-transform-matrix-v1",
        "researched_at": RESEARCHED_AT,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "generator_group_count": len(NTIRE_STYLE_GENERATOR_GROUPS),
        "transform_count": len(NTIRE_STYLE_TRANSFORMS),
        "dimension_count": len(rows),
        "sample_target_per_cell": samples_per_cell,
        "data_root": str(data_root_path),
        "artifact_root": str(artifact_root_path),
        "generator_groups": [
            {"key": group_key, "generators": list(generator_names)}
            for group_key, generator_names in NTIRE_STYLE_GENERATOR_GROUPS
        ],
        "transforms": list(NTIRE_STYLE_TRANSFORMS),
        "matrix": rows,
        "claim_gate": {
            "minimum_complete_cells": len(rows),
            "requires_clean_holdout": True,
            "requires_open_set_metrics": True,
            "requires_content_provenance_report": True,
            "notes": [
                "This is a local artifact plan inspired by NTIRE-style generator/transform stress testing.",
                "Do not claim 42-cell robustness until every cell has manifest, benchmark, and source-eval artifacts.",
                "Compare each transformed cell against a clean baseline before reporting robustness deltas.",
            ],
        },
    }


def write_ntire_transform_matrix(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_ntire_transform_matrix(
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/ntire-matrix")),
        samples_per_cell=_arg_int(kwargs, "samples_per_cell", 20),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_ntire_transform_matrix_markdown(path: Path, **kwargs: DatasetCommandArg) -> dict[str, object]:
    payload = build_ntire_transform_matrix(
        data_root=_arg_path(kwargs, "data_root", Path("data/raw")),
        artifact_root=_arg_path(kwargs, "artifact_root", Path("artifacts/ntire-matrix")),
        samples_per_cell=_arg_int(kwargs, "samples_per_cell", 20),
    )
    lines = [
        "# Deepfake Lens NTIRE-Style Transform Matrix",
        "",
        f"Generated: {payload['generated_at']}",
        f"Dimensions: {payload['dimension_count']} ({payload['generator_group_count']} generator groups x {payload['transform_count']} transforms)",
        "",
        "This is a local artifact/scoring plan. It does not bundle benchmark media.",
        "",
        "| Cell | Generator Group | Transform | Sample Target | Artifact Dir |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in _payload_rows(payload, "matrix"):
        lines.append(
            f"| `{row.get('cell_key', '')}` | `{row.get('generator_group', '')}` | "
            f"`{row.get('transform', '')}` | {row.get('sample_target', '')} | `{row.get('artifact_dir', '')}` |"
        )
    lines.extend(["", "## Claim Gate", ""])
    gate = _payload_dict(payload, "claim_gate")
    for note in _payload_strings(gate, "notes"):
        lines.append(f"- {note}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def _priority_counts(sources: list[DatasetSource]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for source in sources:
        counts[source.priority] = counts.get(source.priority, 0) + 1
    return dict(sorted(counts.items()))


def _modality_counts(sources: list[DatasetSource]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for source in sources:
        for modality in source.modalities:
            counts[modality] = counts.get(modality, 0) + 1
    return dict(sorted(counts.items()))


def _escape_markdown_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def _selected_sources(
    *,
    modality: str | None = None,
    priority: str | None = None,
    query: str | None = None,
) -> list[DatasetSource]:
    sources = list(DATASET_SOURCES)
    if modality:
        wanted = modality.lower()
        sources = [source for source in sources if wanted in source.modalities]
    if priority:
        wanted_priority = priority.lower()
        sources = [source for source in sources if source.priority.lower() == wanted_priority]
    if query:
        needle = query.lower()
        sources = [
            source
            for source in sources
            if needle in source.key.lower()
            or needle in source.name.lower()
            or needle in source.fit.lower()
            or needle in source.download_hint.lower()
        ]
    return sources


def _source_by_key(source_key: str) -> DatasetSource:
    aliases = {
        "aigc": "aigc-detection-benchmark",
        "avgen-video": "avgen-bench",
        "asvspoof5": "asvspoof5-2024",
    }
    canonical_key = aliases.get(source_key, source_key)
    for source in DATASET_SOURCES:
        if source.key == canonical_key:
            return source
    raise ValueError(f"unknown dataset source: {source_key}")


def _primary_modality(source: DatasetSource) -> str:
    for modality in source.modalities:
        if modality != "benchmark":
            return modality
    return source.modalities[0] if source.modalities else "unknown"


def _commercial_dataset_lane(
    lane: str,
    source_keys: tuple[str, ...],
    sample_threshold: int,
    data_root: Path,
    artifact_root: Path,
) -> dict[str, object]:
    sources = [_source_by_key(source_key) for source_key in source_keys]
    return {
        "lane": lane,
        "minimum_sample_threshold": sample_threshold,
        "source_keys": [source.key for source in sources],
        "license_statuses": {source.key: _source_commercial_use_status(source) for source in sources},
        "access_modes": {source.key: source.access for source in sources},
        "manifest_paths": {source.key: str(artifact_root / source.key / "manifest.json") for source in sources},
        "checksum_paths": {source.key: str(artifact_root / source.key / "checksums.sha256") for source in sources},
        "split_validation_paths": {source.key: str(artifact_root / source.key / "split-validation.json") for source in sources},
        "benchmark_paths": {source.key: str(artifact_root / source.key / "benchmark.json") for source in sources},
        "required_fields": ["path", "label", "split", "source", "fingerprint", "label_source", "license"],
        "commands": [
            (
                "python -m deepfake_lens dataset-fetch "
                f"--source {source.key} --out-root {_shell_quote_path(data_root / source.key)} --dry-run "
                f"--dry-run-out {_shell_quote_path(artifact_root / source.key / 'dry-run.json')}"
            )
            for source in sources
        ],
    }


def _dry_run_next_commands(source: DatasetSource, local_root: Path, artifact_dir: Path) -> list[str]:
    return [
        (
            "python -m deepfake_lens dataset "
            f"{_shell_quote_path(local_root)} --manifest-out {_shell_quote_path(artifact_dir / 'manifest.json')} "
            f"--fingerprints --checksum-out {_shell_quote_path(artifact_dir / 'checksums.sha256')} "
            f"--audit-out {_shell_quote_path(artifact_dir / 'audit.json')}"
        ),
        (
            "python -m deepfake_lens dataset-validate "
            f"{_shell_quote_path(artifact_dir / 'manifest.json')} --out {_shell_quote_path(artifact_dir / 'split-validation.json')}"
        ),
        (
            "python -m deepfake_lens benchmark "
            f"{_shell_quote_path(local_root)} --manifest {_shell_quote_path(artifact_dir / 'manifest.json')} "
            f"--json-out {_shell_quote_path(artifact_dir / 'benchmark.json')}"
        ),
    ]


def _acquisition_source_plan(source: DatasetSource, data_root: Path, artifact_root: Path) -> dict[str, object]:
    local_root = data_root / source.key
    artifact_dir = artifact_root / source.key
    manifest_path = artifact_dir / "manifest.json"
    checksum_path = artifact_dir / "checksums.sha256"
    local_root_arg = _shell_quote_path(local_root)
    manifest_arg = _shell_quote_path(manifest_path)
    checksum_arg = _shell_quote_path(checksum_path)
    schema_arg = _shell_quote_path(artifact_dir / "schema.json")
    audit_arg = _shell_quote_path(artifact_dir / "audit.json")
    provenance_arg = _shell_quote_path(artifact_dir / "provenance.json")
    split_arg = _shell_quote_path(artifact_dir / "split.json")
    robustness_arg = _shell_quote_path(artifact_dir / "robustness-plan.json")
    verification_arg = _shell_quote_path(artifact_dir / "source-verification.json")
    benchmark_arg = _shell_quote_path(artifact_dir / "benchmark.json")
    benchmark_md_arg = _shell_quote_path(artifact_dir / "benchmark.md")
    return {
        "key": source.key,
        "name": source.name,
        "priority": source.priority,
        "modalities": list(source.modalities),
        "access": source.access,
        "url": source.url,
        "size_note": source.size_note,
        "license_note": source.license_note,
        "fit": source.fit,
        "download_hint": source.download_hint,
        "asset_inventory_schema": asset_inventory_schema(),
        "asset_inventory": [_asset_inventory_for_source(source, local_root)],
        "recommended_local_root": str(local_root),
        "terms_record_path": str(artifact_dir / "terms.json"),
        "checksum_manifest_path": str(checksum_path),
        "import_manifest_path": str(manifest_path),
        "schema_path": str(artifact_dir / "schema.json"),
        "audit_path": str(artifact_dir / "audit.json"),
        "provenance_path": str(artifact_dir / "provenance.json"),
        "split_path": str(artifact_dir / "split.json"),
        "robustness_path": str(artifact_dir / "robustness-plan.json"),
        "benchmark_path": str(artifact_dir / "benchmark.json"),
        "benchmark_markdown_path": str(artifact_dir / "benchmark.md"),
        "verification_path": str(artifact_dir / "source-verification.json"),
        "acquisition_status_template": {
            "source_key": source.key,
            "accepted_terms": False,
            "accepted_terms_at": "",
            "accepted_by": "",
            "license_reviewed": False,
            "license_note": source.license_note,
            "citation_recorded": False,
            "downloaded_to": str(local_root),
            "download_command": "",
            "checksums_recorded": False,
            "manifest_written": False,
            "label_sample_reviewed": False,
            "train_calibration_holdout_separated": False,
            "notes": "",
        },
        "human_gates": [
            "Accept upstream account/request/Kaggle/Hugging Face/email terms outside Deepfake Lens.",
            "Record license, citation, and redistribution limits in the terms record.",
            "Record raw archive or source-folder checksums before moving files.",
            "Sample labels and provenance fields before using the dataset for training or benchmarks.",
            "Keep this source out of training when the catalog marks it as a holdout, community, request-gated, or watchlist source.",
        ],
        "commands": [
            (
                "python -m deepfake_lens datasets "
                f"--query {source.key} --verify --verify-out {verification_arg}"
            ),
            (
                "python -m deepfake_lens dataset "
                f"{local_root_arg} --manifest-out {manifest_arg} --schema-out {schema_arg} "
                f"--fingerprints --checksum-out {checksum_arg} --audit-out {audit_arg} "
                f"--provenance-json-out {provenance_arg} "
                f"--split-out {split_arg} --robustness-out {robustness_arg}"
            ),
            (
                "python -m deepfake_lens benchmark "
                f"{local_root_arg} --manifest {manifest_arg} --pixel-modes off,fast,deep "
                f"--json-out {benchmark_arg} --md-out {benchmark_md_arg}"
            ),
        ],
    }


def _benchmark_scaffold_row(source: DatasetSource, data_root: Path, artifact_root: Path) -> dict[str, object]:
    local_root = data_root / source.key
    artifact_dir = artifact_root / source.key
    expected_result = _expected_dataset_result(source)
    manifest = artifact_dir / "manifest.json"
    benchmark = artifact_dir / "benchmark.json"
    source_model = artifact_dir / "source-model.json"
    source_eval = artifact_dir / "source-eval.json"
    return {
        "key": source.key,
        "name": source.name,
        "priority": source.priority,
        "modalities": list(source.modalities),
        "access": source.access,
        "expected_result": expected_result,
        "reason": _expected_result_reason(source, expected_result),
        "url": source.url,
        "asset_inventory": [_asset_inventory_for_source(source, local_root)],
        "artifact_dir": str(artifact_dir),
        "data_dir": str(local_root),
        "required_artifacts": {
            "terms": str(artifact_dir / "terms.json"),
            "checksums": str(artifact_dir / "checksums.sha256"),
            "manifest": str(manifest),
            "audit": str(artifact_dir / "audit.json"),
            "provenance": str(artifact_dir / "provenance.json"),
            "split": str(artifact_dir / "split.json"),
            "benchmark": str(benchmark),
            "source_model": str(source_model),
            "source_eval": str(source_eval),
            "support_summary": str(artifact_dir / "support-summary.md"),
        },
        "commands": [
            (
                "python -m deepfake_lens dataset "
                f"{_shell_quote_path(local_root)} --manifest-out {_shell_quote_path(manifest)} "
                f"--fingerprints --checksum-out {_shell_quote_path(artifact_dir / 'checksums.sha256')} "
                f"--audit-out {_shell_quote_path(artifact_dir / 'audit.json')} "
                f"--provenance-json-out {_shell_quote_path(artifact_dir / 'provenance.json')} "
                f"--split-out {_shell_quote_path(artifact_dir / 'split.json')}"
            ),
            (
                "python -m deepfake_lens benchmark "
                f"{_shell_quote_path(local_root)} --manifest {_shell_quote_path(manifest)} "
                f"--pixel-modes off,fast,deep --json-out {_shell_quote_path(benchmark)}"
            ),
            (
                "python -m deepfake_lens source-train "
                f"{_shell_quote_path(local_root)} --manifest {_shell_quote_path(manifest)} "
                f"--split train --out {_shell_quote_path(source_model)}"
            ),
            (
                "python -m deepfake_lens source-eval "
                f"{_shell_quote_path(local_root)} --manifest {_shell_quote_path(manifest)} "
                f"--split test --model {_shell_quote_path(source_model)} --out {_shell_quote_path(source_eval)}"
            ),
        ],
    }


def _expected_dataset_result(source: DatasetSource) -> str:
    access = source.access.lower()
    if "request" in access or "watchlist" in access or "email" in access:
        return "does_not_come_out"
    return "comes_out"


def _asset_inventory_for_source(source: DatasetSource, local_root: Path) -> dict[str, object]:
    return {
        "asset_type": "dataset",
        "name": source.name,
        "url": source.url,
        "license": source.license_note,
        "checksum_sha256": "",
        "version_or_date": RESEARCHED_AT,
        "citation": source.url,
        "local_path": str(local_root),
        "redistribution": _source_redistribution_status(source),
        "install_mode": _source_install_mode(source),
        "commercial_use": _source_commercial_use_status(source),
        "source_key": source.key,
    }


def _source_install_mode(source: DatasetSource) -> str:
    access = source.access.lower()
    if "watchlist" in access or "research-reference" in access or "publication" in access:
        return "dry-run-only"
    if "request" in access or "gated" in access or "email" in access or "kaggle" in access:
        return "manual-gated"
    return "user-provided"


def _source_split_role(source: DatasetSource, claim_role: str) -> str:
    if source.key == "mnw-witness":
        return "hidden-final"
    if claim_role == "watchlist":
        return "watchlist"
    if claim_role in {"provenance", "regression", "heldout", "source-attribution", "video", "audio"}:
        return "held-out"
    return claim_role


def _source_split_leakage_status(claim_role: str, install_mode: str) -> str:
    if claim_role == "watchlist":
        return "watchlist-only"
    if install_mode == "dry-run-only":
        return "not-evaluated-local-absent"
    return "requires-manifest-validation"


def _source_label_balance(source: DatasetSource) -> str:
    if source.key in {"x-aigd", "avgen-bench", "mlaad", "wavefake"}:
        return "positive-only"
    if "unlabeled" in source.access.lower() or "public labels are not included" in source.size_note.lower():
        return "unlabeled-or-labels-withheld"
    return "binary-or-mixed"


def _source_binary_threshold_calibration(source: DatasetSource, label_balance: str) -> dict[str, object]:
    if label_balance == "positive-only":
        return {
            "allowed": False,
            "status": "blocked_positive_only",
            "blockers": ["missing_negative_reference", "binary_fpr_not_computable"],
            "required_companion": _source_negative_companion(source),
        }
    if label_balance == "unlabeled-or-labels-withheld":
        return {
            "allowed": False,
            "status": "blocked_labels_withheld",
            "blockers": ["labels_withheld", "binary_metrics_not_computable"],
            "required_companion": "official labels plus negative and positive manifest rows",
        }
    return {
        "allowed": True,
        "status": "eligible_after_manifest_audit",
        "blockers": [],
        "required_companion": "",
    }


def _source_negative_companion(source: DatasetSource) -> str:
    if source.key == "x-aigd":
        return "x-aigd-real-gated or another reviewed real-image negative manifest"
    if source.key == "avgen-bench":
        return "reviewed real audio-video negative manifest with matching domains"
    if source.key == "mlaad":
        return "permitted M-AILABS or equivalent bona fide speech manifest"
    if source.key == "wavefake":
        return "permitted LJSpeech/JSUT or equivalent bona fide speech manifest"
    return "reviewed negative manifest"


def _source_claim_cap(label_balance: str, split_role: str) -> str:
    if label_balance == "positive-only":
        return "positive-recall-or-source-attribution-only"
    if label_balance == "unlabeled-or-labels-withheld":
        return "inference-only-until-labels"
    if split_role in {"hidden-final", "watchlist"}:
        return "evaluation-only"
    return "binary-threshold-after-manifest-audit"


def _source_absence_reason(source: DatasetSource, install_mode: str) -> str:
    if install_mode == "dry-run-only":
        return "watchlist, publication, or request-only source has no local installable artifact"
    if install_mode == "manual-gated":
        return "operator must accept upstream terms and provide local files"
    return "operator has not installed or linked this dataset under data/raw"


def _source_checksum_plan(source: DatasetSource, download_cap: str) -> str:
    if download_cap == "metadata_or_request_only":
        return "record upstream release metadata now; capture sha256 only after access is granted"
    if download_cap == "bounded_subset_only":
        return "capture sha256 for each selected archive and imported local record"
    if download_cap == "operator_bounded_sample":
        return "capture sha256 after account-gated operator download and before manifest import"
    return "capture sha256 for every downloaded file before training or evaluation"


def _source_claim_role(source: DatasetSource) -> str:
    key = source.key
    priority = source.priority.lower()
    access = source.access.lower()
    fit = source.fit.lower()
    modalities = set(source.modalities)
    if key == "c2pa-public-test-files" or "provenance" in priority:
        return "provenance"
    if "watchlist" in priority or "watchlist" in access or "research-reference" in access:
        return "watchlist"
    if key in {"x-aigd", "avgen-bench"} or "source-label" in fit or "source attribution" in fit:
        return "source-attribution"
    if "audio" in modalities and "video" not in modalities and "image" not in modalities:
        return "audio"
    if "video" in modalities and "image" not in modalities:
        return "video"
    if "bootstrap" in priority or "training" in fit:
        return "train"
    if "calibration" in fit:
        return "calibration"
    if "regression" in priority or "regression" in fit:
        return "regression"
    if "video" in modalities:
        return "video"
    if "audio" in modalities:
        return "audio"
    return "heldout"


def _source_download_cap(source: DatasetSource) -> str:
    key = source.key
    access = source.access.lower()
    text = " ".join((source.size_note, source.license_note, source.download_hint)).lower()
    if key in {"genvidbench", "fakeparts"}:
        return "bounded_subset_only"
    if any(marker in access for marker in ("request", "gated", "email", "watchlist", "publication", "research-reference")):
        return "metadata_or_request_only"
    if any(marker in text for marker in ("million", " gb", " tb", "6.78m", "1.08 tb", "299 gb", "142.3 gb", "34.5 gb")):
        return "bounded_subset_only"
    if "kaggle" in access:
        return "operator_bounded_sample"
    return "small_bounded_sample"


def _source_requires_terms_review(source: DatasetSource) -> bool:
    text = " ".join((source.access, source.license_note, source.download_hint)).lower()
    if _source_download_cap(source) != "small_bounded_sample":
        return True
    return any(
        marker in text
        for marker in (
            "review",
            "verify",
            "confirm",
            "check",
            "non-commercial",
            "prohibited",
            "request",
            "gated",
            "kaggle",
            "terms",
        )
    )


def _source_full_mirror_allowed(source: DatasetSource) -> bool:
    if _source_requires_terms_review(source):
        return False
    note = source.license_note.lower()
    if "do not" in note or "not redistribute" in note or "non-commercial" in note:
        return False
    return _source_download_cap(source) == "small_bounded_sample" and any(marker in note for marker in ("mit", "cc-by", "cc by"))


def _source_redistribution_status(source: DatasetSource) -> str:
    note = source.license_note.lower()
    if "do not redistribute" in note or "does not allow open redistribution" in note or "cannot be used" in note:
        return "not_allowed"
    if "evaluation-only" in note or "inference-only" in note:
        return "evaluation_only"
    if "review" in note or "verify" in note or "confirm" in note or "check" in note:
        return "needs_review"
    return "unknown"


def _source_commercial_use_status(source: DatasetSource) -> str:
    note = source.license_note.lower()
    if "non-commercial" in note or "commercial use is prohibited" in note or "cannot be used for training or commercial" in note:
        return "not_allowed"
    if "review" in note or "verify" in note or "confirm" in note or "check" in note:
        return "needs_review"
    return "unknown"


def _expected_result_reason(source: DatasetSource, expected_result: str) -> str:
    if expected_result == "comes_out":
        return "public or account-gated source can usually produce local artifacts after terms, download, checksum, and manifest gates"
    return "request-gated or watchlist source should not be expected to produce local benchmark artifacts until access/release is complete"


def _shell_quote_path(path: Path) -> str:
    return shlex.quote(str(path))


def _verify_dataset_source(source: DatasetSource, root: Path, timeout_seconds: float) -> dict[str, object]:
    url_check = _verify_url(source.url, timeout_seconds=timeout_seconds)
    local_reference = _verify_local_reference(source, root)
    source_health_passed = url_check["status"] in {"reachable", "gated"} and local_reference["status"] != "missing"
    return {
        "key": source.key,
        "name": source.name,
        "priority": source.priority,
        "access": source.access,
        "url": source.url,
        "url_status": url_check["status"],
        "status_code": url_check.get("status_code"),
        "method": url_check.get("method"),
        "final_url": url_check.get("final_url"),
        "content_type": url_check.get("content_type"),
        "error": url_check.get("error"),
        "local_reference": local_reference,
        "source_health_passed": source_health_passed,
        "acquisition_required": True,
        "claimable": False,
        "claimable_reason": "source URL/local-reference verification is not enough; complete acquisition-plan gates first",
        "readiness_blockers": _readiness_blockers(source, local_reference),
    }


def _verify_url(url: str, *, timeout_seconds: float) -> dict[str, object]:
    for method in ("HEAD", "GET"):
        headers = {
            "User-Agent": "Deepfake-Lens-Source-Verifier/0.1",
            "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
        }
        if method == "GET":
            headers["Range"] = "bytes=0-0"
        request = urllib.request.Request(url, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                return _url_result_from_response(response, method)
        except urllib.error.HTTPError as exc:
            result = _url_result_from_http_error(exc, method)
            if method == "HEAD" and exc.code in {403, 404, 405, 410, 429, 503}:
                continue
            return result
        except (TimeoutError, socket.timeout) as exc:
            return {"status": "timeout", "method": method, "error": str(exc)}
        except (urllib.error.URLError, ssl.SSLError, OSError) as exc:
            if method == "HEAD":
                continue
            return {"status": "error", "method": method, "error": str(exc)}
    return {"status": "error", "method": "GET", "error": "unreachable"}


def _url_result_from_response(response, method: str) -> dict[str, object]:
    status_code = int(getattr(response, "status", 0) or response.getcode())
    return {
        "status": _status_from_code(status_code),
        "status_code": status_code,
        "method": method,
        "final_url": response.geturl(),
        "content_type": response.headers.get("content-type", ""),
    }


def _url_result_from_http_error(exc: urllib.error.HTTPError, method: str) -> dict[str, object]:
    return {
        "status": _status_from_code(exc.code),
        "status_code": exc.code,
        "method": method,
        "final_url": exc.geturl(),
        "content_type": exc.headers.get("content-type", "") if exc.headers else "",
        "error": str(exc),
    }


def _status_from_code(status_code: int) -> str:
    if 200 <= status_code < 400:
        return "reachable"
    if status_code in {401, 403, 429}:
        return "gated"
    if status_code in {404, 410}:
        return "missing"
    return "warning"


def _verify_local_reference(source: DatasetSource, root: Path) -> dict[str, object]:
    if not source.local_reference:
        return {"status": "not-applicable", "path": ""}
    path = root / source.local_reference
    if not path.exists():
        return {"status": "missing", "path": source.local_reference}
    git_marker = path / ".git"
    return {
        "status": "present",
        "path": source.local_reference,
        "is_submodule": git_marker.exists(),
    }


def _verification_summary(rows: list[dict[str, object]]) -> dict[str, int]:
    summary: dict[str, int] = {
        "reachable": 0,
        "gated": 0,
        "missing": 0,
        "warning": 0,
        "timeout": 0,
        "error": 0,
        "local_reference_present": 0,
        "local_reference_missing": 0,
        "source_health_passed": 0,
        "claimable": 0,
        "acquisition_required": 0,
    }
    for row in rows:
        status = str(row.get("url_status", "error"))
        summary[status] = summary.get(status, 0) + 1
        if row.get("source_health_passed"):
            summary["source_health_passed"] += 1
        if row.get("claimable"):
            summary["claimable"] += 1
        if row.get("acquisition_required"):
            summary["acquisition_required"] += 1
        local = row.get("local_reference", {})
        if isinstance(local, dict) and local.get("status") == "present":
            summary["local_reference_present"] += 1
        if isinstance(local, dict) and local.get("status") == "missing":
            summary["local_reference_missing"] += 1
    return summary


def _readiness_blockers(source: DatasetSource, local_reference: dict[str, object]) -> list[str]:
    blockers = [
        "accepted terms are not recorded",
        "license and citation review are not recorded",
        "raw checksums are not recorded",
        "Deepfake Lens manifest/audit/provenance/split artifacts are not recorded",
        "label sample review is not recorded",
    ]
    if source.local_reference and local_reference.get("status") != "present":
        blockers.insert(0, "required local reference is missing")
    return blockers
