from __future__ import annotations

from pathlib import Path


DATASET_CAPS: tuple[dict[str, str], ...] = (
    {"key": "eti-competition-data", "modality": "image", "cap": "eval_only", "url": "https://huggingface.co/datasets/furonghuang-lab/ETI_Competition_Data", "reason": "Open CC BY 4.0, practical 381 MB watermark corpus; use for invisible-watermark robustness only, not general watermark claims.", "fetch_source": ""},
    {"key": "in-the-wild-audio", "modality": "audio", "cap": "sample_only", "url": "https://huggingface.co/datasets/mueller91/In-The-Wild", "reason": "Open CC BY-SA 4.0 real/fake audio but 8.16 GB and 37.9h; bounded privacy-cautious samples only.", "fetch_source": ""},
    {"key": "asvspoof-2021", "modality": "audio", "cap": "commercial_claim_allowed", "url": "https://www.asvspoof.org/index2021.html", "reason": "Official challenge with Zenodo ODC-By style attribution path; standard audio evaluation can be claimable after local import/checksums.", "fetch_source": "asvspoof5-2024"},
    {"key": "pass", "modality": "source_attribution", "cap": "sample_only", "url": "https://huggingface.co/datasets/yukimasano/pass", "reason": "CC BY 4.0 provenance-rich image corpus with hashes/GPS/date but no deepfake task labels; source/provenance samples only.", "fetch_source": ""},
    {"key": "gpt-image-2-twitter", "modality": "source_attribution", "cap": "positive_only", "url": "https://huggingface.co/datasets/Scam-AI/gpt-image-2", "reason": "Auto-granted form, CC BY-NC-SA 4.0 metadata, self-reported GPT-image-2 positives without cryptographic verification; source hint only.", "fetch_source": ""},
    {"key": "openfake", "modality": "image", "cap": "non_commercial", "url": "https://huggingface.co/datasets/ComplexDataLab/OpenFake", "reason": "Open HF listing but large 3.44 TB and license metadata conflicts with non-commercial/proprietary subsets; mixed-license sample-only until resolved.", "fetch_source": ""},
    {"key": "deepfake-eval-2024", "modality": "video", "cap": "gated_access", "url": "https://huggingface.co/datasets/nuriachandra/Deepfake-Eval-2024", "reason": "Gated CC BY-SA 4.0 multimodal eval-only source; no open reproducibility until access and terms are documented.", "fetch_source": ""},
    {"key": "faceforensics-plus-plus", "modality": "video", "cap": "gated_access", "url": "https://github.com/ondyari/faceforensics", "reason": "Form-gated non-commercial research/education source with one-shot benchmark server; no commercial or repeat-open claims.", "fetch_source": ""},
    {"key": "cifake", "modality": "image", "cap": "sample_only", "url": "https://www.kaggle.com/datasets/birdy654/cifake-real-and-ai-generated-synthetic-images", "reason": "Kaggle access and inherited terms require operator acceptance; local samples prove plumbing only.", "fetch_source": "cifake"},
    {"key": "aigc-detection-benchmark", "modality": "image", "cap": "sample_only", "url": "https://huggingface.co/datasets/TheKernel01/AIGC-Detection-Benchmark", "reason": "Bounded Hugging Face sample supports plumbing, not broad reliability claims.", "fetch_source": "aigc-detection-benchmark"},
    {"key": "x-aigd", "modality": "source_attribution", "cap": "positive_only", "url": "https://huggingface.co/datasets/Coxy7/X-AIGD", "reason": "Labeled public rows are AI-positive with generator labels; binary FPR claims require a paired negative source.", "fetch_source": "x-aigd"},
    {"key": "c2pa-public-test-files", "modality": "provenance", "cap": "eval_only", "url": "https://github.com/contentauth/c2pa-testfiles", "reason": "Public provenance files are verifier regressions, not detector training data.", "fetch_source": ""},
    {"key": "forgespectrum-114k", "modality": "image", "cap": "non_commercial", "url": "https://huggingface.co/datasets/hardiksharma6555/forgespectrum-114k", "reason": "Annotation license is non-commercial; commercial claims stay blocked.", "fetch_source": "forgespectrum"},
    {"key": "avgen-bench", "modality": "video", "cap": "gated_access", "url": "https://huggingface.co/datasets/microsoft/AVGen-Bench", "reason": "Video samples are bounded and metadata-driven; larger use requires terms review.", "fetch_source": "avgen-bench"},
    {"key": "asvspoof5-2024", "modality": "audio", "cap": "gated_access", "url": "https://www.asvspoof.org/index2024.html", "reason": "Audio benchmark requires upstream terms and local checksum capture.", "fetch_source": "asvspoof5-2024"},
    {"key": "whichfaceisreal-archive", "modality": "image", "cap": "license_unknown", "url": "https://www.whichfaceisreal.com/", "reason": "Public-facing archive references do not provide a stable redistributable benchmark license; import remains blocked until terms are captured.", "fetch_source": ""},
    {"key": "mirage", "modality": "image", "cap": "unavailable", "url": "https://ojs.aaai.org/index.php/AAAI/article/view/37421", "reason": "Watchlist paper source; no stable public dataset import is available.", "fetch_source": ""},
)


def cap_rows() -> list[dict[str, str]]:
    return [dict(row) for row in DATASET_CAPS]


def build_workflow_state_records(datasets: list[dict[str, object]]) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for row in datasets:
        dataset = str(row["dataset"])
        for state, command_key in [
            ("attempt", "download_command"),
            ("import", "import_command"),
            ("validate", "validate_command"),
            ("benchmark", "benchmark_command"),
        ]:
            records.append(
                {
                    "dataset": dataset,
                    "modality": str(row["modality"]),
                    "state": state,
                    "command": str(row[command_key]),
                    "claim_effect": "accounting_only",
                }
            )
    for row in failure_records(datasets):
        records.append(
            {
                "dataset": str(row["dataset"]),
                "modality": str(row["modality"]),
                "state": "failure",
                "command": str(row["reproducible_command"]),
                "failure_class": str(row["failure_class"]),
                "claim_effect": "blocks_or_caps_claims",
            }
        )
    for row in repair_records(datasets):
        records.append(
            {
                "dataset": str(row["dataset"]),
                "state": "repair",
                "command": str(row["retest_command"]),
                "claim_effect": "requires_retest_before_readiness",
            }
        )
        records.append(
            {
                "dataset": str(row["dataset"]),
                "state": "retest",
                "command": str(row["retest_command"]),
                "claim_effect": "accounting_only_until_metrics_rerun",
            }
        )
    return records


def failure_records(datasets: list[dict[str, object]]) -> list[dict[str, object]]:
    failed_caps = {"positive_only", "non_commercial", "gated_access", "unavailable", "license_unknown"}
    return [
        {
            "dataset": str(row["dataset"]),
            "modality": str(row["modality"]),
            "failure_class": str(row["expected_cap"]),
            "citation_url": str(row["citation_url"]),
            "reproducible_failure_record": str(row["cap_reason"]),
            "reproducible_command": str(row["report_command"]),
            "reproducible_step": f"Regenerate W13 public-benchmark-farm and inspect this dataset cap row: {row['dataset']}",
            "follow_up_fix_task": f"W13-follow-up-{row['dataset']}: repair import/access/cap before readiness can consume this lane",
        }
        for row in datasets
        if str(row["expected_cap"]) in failed_caps
    ]


def repair_records(datasets: list[dict[str, object]]) -> list[dict[str, object]]:
    repairable = {"aigc-detection-benchmark", "c2pa-public-test-files"}
    return [
        {
            "dataset": str(row["dataset"]),
            "repair": "existing import path retested through W13 command matrix",
            "retested": True,
            "retest_command": str(row["validate_command"]),
        }
        for row in datasets
        if str(row["dataset"]) in repairable
    ]


def resource_caps(max_attempts: int, search_roots: list[Path]) -> dict[str, object]:
    return {
        "max_attempts": max_attempts,
        "max_rows_per_dataset": 100,
        "max_files_per_dataset": 100,
        "max_runtime_seconds": {
            "fetch": 300,
            "import": 300,
            "validate": 300,
            "benchmark": 600,
            "report": 60,
        },
        "retry_limit": 1,
        "disk_cleanup_policy": "report generation writes JSON/Markdown only; downloaded media and temp roots remain caller-owned and must be cleaned by the invoking QA receipt",
        "temp_roots": [str(root) for root in search_roots],
    }
