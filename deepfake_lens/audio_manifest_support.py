from __future__ import annotations

from typing import Final

from .audio_readiness import AUDIO_L3_MAX_EER, AUDIO_L4_MAX_EER
from .json_types import JsonObject


AUDIO_SPOOF_MANIFEST_CATALOG_VERSION: Final = "audio-spoof-manifest-catalog-v1"


def build_audio_spoof_manifest_catalog() -> JsonObject:
    return {
        "version": AUDIO_SPOOF_MANIFEST_CATALOG_VERSION,
        "evidence_scope": "speech spoof/deepfake triage",
        "claim_ceiling_without_local_heldout": "sample-only",
        "sources": [
            _source(
                dataset_id="asvspoof-5-2024",
                name="ASVspoof 5",
                url="https://www.asvspoof.org/index2024.html",
                install_mode="manual-gated",
                task="speech_deepfake_spoof_with_crowdsourced_bonafide",
                citation="ASVspoof 5 2024 challenge and dataset",
            ),
            _source(
                dataset_id="asvspoof-2021-df",
                name="ASVspoof 2021 Deepfake",
                url="https://www.asvspoof.org/index2021.html",
                install_mode="manual-gated",
                task="speech_deepfake_spoof",
                citation="ASVspoof 2021 evaluation plan",
            ),
            _source(
                dataset_id="wavefake",
                name="WaveFake",
                url="https://github.com/RUB-SysSec/WaveFake",
                install_mode="manual-gated",
                task="generated_speech",
                citation="WaveFake generated speech dataset",
            ),
            _source(
                dataset_id="mlaad",
                name="MLAAD",
                url="https://github.com/mueller91/MLAAD",
                install_mode="manual-gated",
                task="multilingual_generated_speech",
                citation="MLAAD multilingual generated audio dataset",
            ),
            _source(
                dataset_id="in-the-wild-audio-deepfake",
                name="In-The-Wild Audio Deepfake",
                url="https://deepfake-total.com/in_the_wild",
                install_mode="manual-gated",
                task="real_world_audio_deepfake_detection",
                citation="In-The-Wild audio deepfake dataset",
            ),
            _source(
                dataset_id="asvspoof-laundered",
                name="ASVspoof Laundered",
                url="https://github.com/audio-deepfake/ASVspoof_Laundered",
                install_mode="manual-gated",
                task="codec_and_laundering_robustness",
                citation="ASVspoof Laundered robustness benchmark",
            ),
        ],
        "manifest_contract": {
            "accepted_labels": ["spoof", "bonafide", "bona-fide", "ai", "real"],
            "canonical_positive_label": "ai",
            "canonical_negative_label": "real",
            "required_fields": [
                "path",
                "media_type",
                "label",
                "split",
                "sha256",
                "source_dataset",
                "license",
                "citation_url",
                "label_source",
                "language",
                "speaker_id",
                "tts_model",
                "vocoder",
                "codec_name",
                "channels",
                "noise_condition",
                "replay_condition",
                "segment_duration_seconds",
            ],
            "split_roles": ["train", "calibration", "held-out", "hidden-final"],
            "forbidden_calibration_splits": ["hidden-final"],
        },
        "optional_model_profiles": [
            _profile("asvspoof-lfcc-gmm", "LFCC-GMM ASVspoof baseline", "unsupported"),
            _profile("asvspoof-cqcc-gmm", "CQCC-GMM ASVspoof baseline", "unsupported"),
            _profile("rawnet2-asvspoof", "RawNet2-style ASVspoof baseline", "unavailable"),
            _profile("aasist-asvspoof", "AASIST-style graph attention anti-spoof profile", "unavailable"),
            _profile("wav2vec2-xlsr-aasist", "wav2vec2/XLS-R anti-spoof sidecar profile", "unavailable"),
            _profile("wav2vec2-audio-deepfake-sidecar", "Local wav2vec/RawNet sidecar profile", "unavailable"),
        ],
        "readiness_policy": {
            "missing_optional_runtime": "unsupported",
            "unsupported_model_score_contribution": 0,
            "L3": {"min_spoof": 100, "min_bonafide": 100, "max_equal_error_rate": AUDIO_L3_MAX_EER},
            "L4": {"min_spoof": 500, "min_bonafide": 500, "max_equal_error_rate": AUDIO_L4_MAX_EER, "codec_channel_robustness": "reported_when_available"},
        },
    }


def _source(*, dataset_id: str, name: str, url: str, install_mode: str, task: str, citation: str) -> JsonObject:
    return {
        "dataset_id": dataset_id,
        "name": name,
        "url": url,
        "install_mode": install_mode,
        "task": task,
        "accepted_labels": ["spoof", "bonafide", "bona-fide", "ai", "real"],
        "required_metadata_fields": [
            "codec_name",
            "channels",
            "sample_rate",
            "split",
            "source_dataset",
            "language",
            "speaker_id",
            "tts_model",
            "noise_condition",
            "replay_condition",
            "segment_duration_seconds",
        ],
        "evaluation_splits": ["held-out", "hidden-final"],
        "redistribution": "not_allowed_or_needs_review",
        "claim_use": "held-out-evaluation-only",
        "citation": citation,
    }


def _profile(profile_id: str, name: str, fail_closed_status: str) -> JsonObject:
    return {
        "profile_id": profile_id,
        "name": name,
        "score_contribution_allowed": False,
        "fail_closed_status": fail_closed_status,
        "requires_license_acceptance": True,
        "requires_checksum_pin": True,
        "claim_note": "May contribute only after local license, checksum, and held-out evaluation gates pass.",
    }
