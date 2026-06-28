"""Local AI-generated material screening CLI."""

from . import case_report_contract as case_report_contract
from .core import (
    BatchScanSummary,
    ClassificationResult,
    EvidenceSignal,
    ScanItem,
    SourceGuess,
    analyze_file,
    analyze_text,
    scan_directory,
)
from .benchmark import run_benchmark
from .benchmark_suite import run_benchmark_suite
from .claims import build_claim_policy_report
from .collection import build_collection_plan
from .datasets import DatasetAudit, DatasetRecord, DatasetSummary, audit_dataset, build_checksum_manifest, discover_dataset, ground_truth_schema, import_manifest, plan_dataset_splits
from .dataset_sources import DATASET_SOURCES, DatasetSource, build_dataset_acquisition_plan, list_dataset_sources, verify_dataset_sources
from .detector_model import DETECTOR_MODEL_TYPE, PixelDetectorPrediction, predict_pixel_detector, train_pixel_detector_model, write_pixel_detector_model
from .evaluate import build_calibration_report, build_holdout_calibration_report, calibrate_dataset, evaluate_dataset, evaluate_robustness_dataset, train_portable_baseline
from .fusion import apply_fusion_to_items, apply_fusion_to_result, calibrate_fusion_profile, load_fusion_profile
from .fusion_claims import build_fusion_claim_policy
from .fusion_types import FusionProfile
from .large_scan import build_large_scan_plan, build_scan_status, merge_scan_reports
from .localization import build_localization_benchmark, build_patch_manifest, score_heatmap_against_mask, summarize_localization
from .mixed import build_mixed_folder_report
from .model_improvement import build_model_improvement_plan
from .model_registry import DetectorCandidate, build_adapter_matrix, build_adapter_plan, build_adapter_validation_suite, build_model_stack_profile, build_runtime_profile, list_detector_candidates, write_profile_pack
from .perf import run_performance_check, run_performance_matrix
from .pixel import PixelAnalysis, PixelExpertResult, analyze_image_tiles
from .provenance import build_provenance_report
from .public_data import (
    download_public_aigc_sample,
    download_public_avgen_video_sample,
    download_public_defactify_sample,
    download_public_forgespectrum_sample,
    download_public_project1_sample,
    download_public_x_aigd_sample,
)
from .public_report import build_public_smoke_report
from .reproducibility import build_reproducibility_package
from .security import build_security_check
from .source_model import (
    SOURCE_MODEL_TYPE,
    SourceModelPrediction,
    evaluate_source_attribution_model,
    image_source_feature_vector,
    predict_source_attribution,
    train_source_attribution_model,
    write_source_attribution_eval,
    write_source_attribution_model,
)
from .source_registry import (
    AI_SOURCE_ATTRIBUTION_METHODS,
    AI_SOURCE_PROFILES,
    AISourceAttributionMethod,
    AISourceProfile,
    list_ai_source_attribution_methods,
    list_ai_source_profiles,
    match_ai_source_profile,
)
from .temporal import build_temporal_consistency_report
from .text import analyze_text_document, analyze_text_file
from .training import build_neural_training_plan
from .video import build_video_frame_plan, discover_videos

__all__ = [
    "BatchScanSummary",
    "ClassificationResult",
    "DatasetAudit",
    "DatasetRecord",
    "DatasetSource",
    "DatasetSummary",
    "DetectorCandidate",
    "DETECTOR_MODEL_TYPE",
    "EvidenceSignal",
    "FusionProfile",
    "PixelAnalysis",
    "PixelDetectorPrediction",
    "PixelExpertResult",
    "ScanItem",
    "SourceGuess",
    "SourceModelPrediction",
    "AISourceProfile",
    "AISourceAttributionMethod",
    "AI_SOURCE_ATTRIBUTION_METHODS",
    "AI_SOURCE_PROFILES",
    "DATASET_SOURCES",
    "SOURCE_MODEL_TYPE",
    "analyze_file",
    "analyze_text",
    "analyze_text_document",
    "analyze_text_file",
    "audit_dataset",
    "build_collection_plan",
    "build_claim_policy_report",
    "build_fusion_claim_policy",
    "build_adapter_plan",
    "build_adapter_matrix",
    "build_adapter_validation_suite",
    "build_calibration_report",
    "build_holdout_calibration_report",
    "build_checksum_manifest",
    "build_large_scan_plan",
    "build_localization_benchmark",
    "build_dataset_acquisition_plan",
    "build_patch_manifest",
    "build_model_stack_profile",
    "build_model_improvement_plan",
    "build_neural_training_plan",
    "build_mixed_folder_report",
    "build_provenance_report",
    "build_public_smoke_report",
    "build_reproducibility_package",
    "build_runtime_profile",
    "build_security_check",
    "build_scan_status",
    "build_temporal_consistency_report",
    "build_video_frame_plan",
    "calibrate_dataset",
    "calibrate_fusion_profile",
    "discover_dataset",
    "discover_videos",
    "download_public_aigc_sample",
    "download_public_avgen_video_sample",
    "download_public_defactify_sample",
    "download_public_forgespectrum_sample",
    "download_public_project1_sample",
    "download_public_x_aigd_sample",
    "evaluate_dataset",
    "evaluate_robustness_dataset",
    "evaluate_source_attribution_model",
    "ground_truth_schema",
    "image_source_feature_vector",
    "import_manifest",
    "apply_fusion_to_items",
    "apply_fusion_to_result",
    "list_detector_candidates",
    "list_dataset_sources",
    "list_ai_source_profiles",
    "list_ai_source_attribution_methods",
    "verify_dataset_sources",
    "load_fusion_profile",
    "merge_scan_reports",
    "match_ai_source_profile",
    "plan_dataset_splits",
    "predict_source_attribution",
    "predict_pixel_detector",
    "run_benchmark",
    "run_benchmark_suite",
    "run_performance_check",
    "run_performance_matrix",
    "scan_directory",
    "score_heatmap_against_mask",
    "analyze_image_tiles",
    "summarize_localization",
    "train_portable_baseline",
    "train_pixel_detector_model",
    "train_source_attribution_model",
    "write_profile_pack",
    "write_source_attribution_eval",
    "write_source_attribution_model",
    "write_pixel_detector_model",
]
