from __future__ import annotations

# ruff: noqa: F401

import argparse
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

from .audio import build_audio_analysis_report, write_audio_analysis_report
from .audio_antispoof import enrich_audio_report_with_manifest
from .benchmark import attach_manifest_validation, run_benchmark, write_benchmark, write_benchmark_html, write_benchmark_markdown
from .benchmark_suite import run_benchmark_suite, write_benchmark_suite
from .calibration_contract import calibration_file_metadata
from .cards import write_model_data_card, write_model_data_card_markdown
from .case_report import build_case_report, write_case_report_html, write_case_report_json, write_case_report_markdown
from .claims import write_claim_policy_markdown, write_claim_policy_report
from .collection import write_collection_plan
from .core import DEFAULT_MAX_FILES, RiskBand, ScanItem, scan_directory, scan_to_json, summarize
from .datasets import PUBLIC_DATASET_PRESETS, write_audit, write_checksum_manifest, write_ground_truth_schema, write_imported_manifest, write_manifest, write_robustness_plan, write_split_plan
from .datasets import validate_split_manifest, write_split_manifest_validation
from .dataset_sources import (
    DATASET_SOURCES,
    build_dataset_fetch_dry_run,
    list_dataset_sources,
    verify_dataset_sources,
    write_benchmark_scaffold,
    write_benchmark_support_matrix_markdown,
    write_commercial_dataset_matrix,
    write_dataset_acquisition_plan,
    write_dataset_acquisition_plan_markdown,
    write_dataset_source_verification,
    write_dataset_sources_json,
    write_dataset_sources_markdown,
    write_ntire_transform_matrix,
    write_ntire_transform_matrix_markdown,
)
from .detector_model import write_pixel_detector_model
from .evidence_boundary import write_evidence_boundary_markdown, write_evidence_boundary_report
from .evaluate import (
    build_calibration_report,
    build_holdout_calibration_report,
    calibrate_dataset,
    evaluate_dataset,
    evaluate_robustness_dataset,
    train_portable_baseline,
    write_calibration_report,
    write_cases_jsonl,
    write_json_report,
)
from .evaluation_farm import write_evaluation_farm_outputs
from .failure_loop import build_failure_retest_report, write_failure_hard_example_manifest, write_failure_retest_markdown, write_failure_retest_report
from .fusion import apply_fusion_to_items, calibrate_fusion_profile, load_fusion_profile
from .hard_regression_report import write_hard_regression_markdown, write_hard_regression_report
from .hard_example_rows import mapping as hard_example_mapping
from .jobs import build_scan_job_manifest, write_scan_job_manifest
from .json_types import first_object, int_value, object_list, object_rows, object_value
from .large_scan import build_scan_status, load_path_list, write_large_scan_plan, write_merged_scan_report, write_scan_status
from .localization import build_patch_manifest, write_localization_benchmark, write_patch_manifest, write_patch_manifest_html
from .mining import write_hard_example_markdown, write_hard_example_report
from .model_adapter import validate_model_profile, validate_model_stack_profile, write_model_profile_check, write_model_stack_profile_check
from .model_improvement import write_model_improvement_markdown, write_model_improvement_plan
from .model_profile_inventory import build_model_profile_inventory, write_model_profile_inventory
from .model_registry import build_default_model_stack_specs, list_detector_candidates, write_adapter_matrix, write_adapter_plan, write_audio_profile_pack, write_audio_runtime_profile, write_detector_registry, write_profile_pack, write_runtime_profile, write_zero_shot_benchmark_plan
from .model_registry import write_adapter_validation_suite, write_model_stack_profile
from .mixed import write_mixed_folder_report
from .operator_workflow import CLI_EXIT_CODES, InvalidManifestError
from .perf import run_performance_check, run_performance_matrix, write_performance_check, write_performance_markdown
from .provenance import build_content_provenance_report, build_provenance_report, write_content_provenance_report, write_provenance_html, write_provenance_report
from .report_consistency_w10 import build_support_claim_consistency
from .public_data import DEFAULT_AVGEN_CATEGORIES, HF_DATASET_API_URL, HF_ROWS_URL, download_public_aigc_sample, download_public_avgen_video_sample
from .public_data import download_public_defactify_sample, download_public_forgespectrum_sample, download_public_project1_sample, download_public_x_aigd_sample
from .public_data import write_public_aigc_sample_summary, write_public_avgen_video_sample_summary, write_public_defactify_sample_summary
from .public_data import write_public_forgespectrum_sample_summary, write_public_project1_sample_summary, write_public_x_aigd_sample_summary
from .public_benchmark_farm import write_public_benchmark_farm
from .public_report import write_public_smoke_markdown, write_public_smoke_report
from .redteam import write_red_team_suite, write_red_team_suite_markdown
from .readiness import write_readiness_markdown, write_readiness_report
from .release import write_pipx_install_check, write_release_bundle, write_release_checklist
from .reproducibility import build_path_fingerprint, write_reproducibility_markdown, write_reproducibility_package
from .reports import write_case_review_html, write_case_review_jsonl, write_eval_html_report, write_heatmap_overlay_html, write_html_report, write_pdf_report
from .runtime_profiles import write_runtime_profiles
from .scan_evidence_report import write_scan_evidence_html, write_scan_evidence_markdown
from .pixel import DEFAULT_PIXEL_MAX_SIDE, SUPPORTED_PIXEL_MODES, analyze_image_tiles
from .review import (
    build_review_feedback,
    build_review_manifest,
    write_review_csv,
    write_review_feedback,
    write_review_html,
    write_review_manifest,
)
from .security import write_security_check
from .source_model import (
    evaluate_source_attribution_model,
    evaluate_source_robustness_model,
    write_source_attribution_eval,
    write_source_attribution_model,
    write_source_robustness_eval,
    write_source_robustness_plan,
)
from .source_registry import (
    AISourceAttributionMethodsReport,
    AISourceProfilesReport,
    list_ai_source_attribution_methods,
    list_ai_source_profiles,
    write_ai_source_attribution_methods_json,
    write_ai_source_attribution_methods_markdown,
    write_ai_source_profiles_json,
    write_ai_source_profiles_markdown,
)
from .temporal import write_temporal_consistency_report
from .training import write_neural_training_plan
from .face_video import write_face_video_benchmark
from .video import build_video_detection_report, extract_video_frames, video_frame_analysis_root, write_video_detection_report, write_video_frame_manifest, write_video_frame_plan
from .video_timeline import write_video_timeline_forensics_report
from .webapp import run_server


COMMANDS = {
    "scan",
    "scan-plan",
    "scan-merge",
    "scan-status",
    "report",
    "collect",
    "datasets",
    "dataset-sources",
    "dataset",
    "dataset-fetch",
    "dataset-import",
    "dataset-validate",
    "eval",
    "localization-patches",
    "review",
    "benchmark",
    "eval-farm",
    "benchmark-suite",
    "fusion",
    "calibrate",
    "train",
    "train-detector",
    "source-train",
    "source-eval",
    "source-robustness",
    "model-card",
    "claim-policy",
    "repro-package",
    "train-neural-plan",
    "models",
    "tiles",
    "audio",
    "video",
    "temporal",
    "perf",
    "security",
    "ai-sources",
    "content-provenance",
    "failure-loop",
    "red-team",
    "hard-examples",
    "hard-regression",
    "public-smoke-report",
    "public-benchmark-farm",
    "model-improve",
    "release",
    "readiness",
    "evidence-boundary",
    "web",
    "-h",
    "--help",
}

PROFILE_CHECK_OBSERVABLE_FIELDS = (
    "profile",
    "image",
    "available",
    "score",
    "confidence",
    "model",
    "detail",
    "claim_ceiling",
    "failure_code",
    "components",
    "components_used",
    "components_missing",
    "components_skipped",
    "limitations",
    "executed_any",
)
