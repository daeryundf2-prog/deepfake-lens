from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import math
import socket
import subprocess
import struct
import sys
import threading
import time
import wave
import zlib
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from unittest.mock import patch

import deepfake_lens.model_adapter as model_adapter
import deepfake_lens.release as release_module
from deepfake_lens.audio import analyze_audio_file
from deepfake_lens.audio_model import analyze_audio_model
from deepfake_lens.benchmark import run_benchmark, write_benchmark, write_benchmark_html, write_benchmark_markdown
from deepfake_lens.benchmark_suite import run_benchmark_suite, write_benchmark_suite
from deepfake_lens.cards import build_model_data_card, write_model_data_card, write_model_data_card_markdown
from deepfake_lens.case_report import build_case_report, write_case_report_html, write_case_report_json, write_case_report_markdown
from deepfake_lens.claims import build_claim_policy_report, has_affirmative_certainty_language, write_claim_policy_markdown, write_claim_policy_report
from deepfake_lens.cli import main as cli_main
from deepfake_lens.collection import build_collection_plan, write_collection_plan
from deepfake_lens.core import BatchScanSummary, RiskBand, SourceConfidence, SourceGuess, _content_class, _model_evidence_signal, analyze_file, analyze_image_metadata, analyze_text, scan_directory, scan_to_json_text
from deepfake_lens.core_worker import ScanCancelledError, _analyze_file_with_timeout
from deepfake_lens.datasets import asset_inventory_schema, audit_dataset, build_robustness_plan, discover_dataset, ground_truth_schema, hamming_distance, import_manifest, load_dataset_manifest, perceptual_fingerprint, plan_dataset_splits, validate_asset_inventory, validate_split_manifest, write_audit, write_checksum_manifest, write_ground_truth_schema, write_imported_manifest, write_manifest, write_robustness_plan, write_split_manifest_validation, write_split_plan
from deepfake_lens.dataset_sources import DatasetSource, build_benchmark_scaffold, build_commercial_dataset_matrix, build_dataset_acquisition_plan, build_dataset_fetch_dry_run, build_ntire_transform_matrix, list_dataset_sources, verify_dataset_sources, write_benchmark_scaffold, write_benchmark_support_matrix_markdown, write_commercial_dataset_matrix, write_dataset_acquisition_plan, write_dataset_acquisition_plan_markdown, write_dataset_source_verification, write_dataset_sources_json, write_dataset_sources_markdown, write_ntire_transform_matrix, write_ntire_transform_matrix_markdown
from deepfake_lens.detector_model import DETECTOR_MODEL_TYPE, predict_pixel_detector, write_pixel_detector_model
from deepfake_lens.evaluate import build_calibration_report, build_holdout_calibration_report, calibrate_dataset, evaluate_dataset, evaluate_robustness_dataset, train_portable_baseline, write_calibration_report
from deepfake_lens.failure_loop import build_failure_retest_report, write_failure_retest_markdown, write_failure_retest_report
from deepfake_lens.fusion import FusionProfile, apply_fusion_to_items, calibrate_fusion_profile, load_fusion_profile, write_fusion_profile
from deepfake_lens.jobs import append_progress, build_scan_job_manifest, load_scan_job_manifest, write_scan_job_manifest
from deepfake_lens.large_scan import build_scan_status, load_path_list, merge_scan_reports, write_large_scan_plan, write_merged_scan_report, write_scan_status
from deepfake_lens.localization import build_localization_benchmark, build_patch_manifest, score_heatmap_against_mask, write_localization_benchmark, write_patch_manifest, write_patch_manifest_html
from deepfake_lens.mining import build_hard_example_report, write_hard_example_markdown, write_hard_example_report
from deepfake_lens.mixed import build_mixed_folder_report, write_mixed_folder_report
from deepfake_lens.model_adapter import ExternalModelAnalysis, analyze_external_model, validate_model_profile, write_model_profile_check
from deepfake_lens.model_improvement import build_model_improvement_plan, write_model_improvement_markdown, write_model_improvement_plan
from deepfake_lens.model_registry import build_adapter_matrix, build_adapter_plan, build_adapter_validation_suite, build_audio_runtime_profile, build_model_stack_profile, build_runtime_profile, build_zero_shot_benchmark_plan, list_detector_candidates, write_adapter_matrix, write_adapter_plan, write_adapter_validation_suite, write_audio_profile_pack, write_audio_runtime_profile, write_detector_registry, write_model_stack_profile, write_profile_pack, write_runtime_profile, write_zero_shot_benchmark_plan
from deepfake_lens.perf import run_performance_check, run_performance_matrix, write_performance_check, write_performance_markdown
from deepfake_lens.provenance import build_content_provenance_report, build_provenance_report, inspect_content_provenance, run_c2pa_verifier, run_watermark_verifier, write_content_provenance_report, write_provenance_html, write_provenance_report
from deepfake_lens.public_data import download_public_aigc_sample, download_public_avgen_video_sample, download_public_defactify_sample, download_public_forgespectrum_sample, download_public_project1_sample, download_public_x_aigd_sample
from deepfake_lens.public_report import build_public_smoke_report, write_public_smoke_markdown, write_public_smoke_report
from deepfake_lens.redteam import build_red_team_suite, write_red_team_suite, write_red_team_suite_markdown
from deepfake_lens.release import _claim_strength_evidence, build_pipx_install_check, build_release_checklist, write_pipx_install_check, write_release_bundle
from deepfake_lens.reproducibility import build_path_fingerprint, build_reproducibility_package, file_sha256, write_reproducibility_markdown, write_reproducibility_package
from deepfake_lens.reports import write_case_review_html, write_case_review_jsonl, write_eval_html_report, write_heatmap_overlay_html, write_html_report, write_pdf_report
from deepfake_lens.review import (
    build_review_feedback,
    build_review_manifest,
    write_review_csv,
    write_review_feedback,
    write_review_html,
    write_review_manifest,
)
from deepfake_lens.pixel import analyze_image_pixels, analyze_image_tiles
from deepfake_lens.png import read_png_metadata
from deepfake_lens.security import build_local_first_dependency_check, build_security_check, write_security_check
from deepfake_lens.source_model import (
    build_source_robustness_plan,
    evaluate_source_attribution_model,
    evaluate_source_robustness_model,
    predict_source_attribution,
    train_source_attribution_model,
    write_source_attribution_eval,
    write_source_attribution_model,
    write_source_robustness_plan,
)
from deepfake_lens.source_registry import (
    list_ai_source_attribution_methods,
    list_ai_source_profiles,
    match_ai_source_profile,
    write_ai_source_attribution_methods_json,
    write_ai_source_attribution_methods_markdown,
    write_ai_source_profiles_json,
    write_ai_source_profiles_markdown,
)
from deepfake_lens.temporal import build_temporal_consistency_report, write_temporal_consistency_report
from deepfake_lens.text import analyze_text_document, analyze_text_file
from deepfake_lens.training import build_neural_training_plan, write_neural_training_plan
from deepfake_lens.video import build_video_detection_report, build_video_frame_manifest, build_video_frame_plan, write_video_detection_report, write_video_frame_manifest, write_video_frame_plan
from deepfake_lens.webapp import (
    _compare_payload,
    _job_status_payload,
    _merge_payload,
    _plan_payload,
    _result_payload,
    _scan_payload,
    _start_job_payload,
    _status_payload,
    _temporal_payload,
    build_server,
    validate_host,
)

@contextlib.contextmanager
def _blocked_external_socket_attempts() -> Iterator[list[str]]:
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def destination(address: tuple[str, int] | tuple[str, int, int, int] | str) -> str | None:
        if isinstance(address, str):
            return address
        if not address:
            return None
        host = str(address[0])
        port = int(address[1]) if len(address) > 1 else 0
        if host in {"127.0.0.1", "::1", "localhost"}:
            return None
        return f"{host}:{port}"

    def blocked_connect(sock: socket.socket, address: tuple[str, int] | tuple[str, int, int, int] | str) -> None:
        target = destination(address)
        if target:
            attempts.append(target)
            raise AssertionError(f"blocked external socket connect to {target}")
        return real_connect(sock, address)

    def blocked_connect_ex(sock: socket.socket, address: tuple[str, int] | tuple[str, int, int, int] | str) -> int:
        target = destination(address)
        if target:
            attempts.append(target)
            raise AssertionError(f"blocked external socket connect_ex to {target}")
        return real_connect_ex(sock, address)

    with patch("socket.socket.connect", new=blocked_connect), patch("socket.socket.connect_ex", new=blocked_connect_ex):
        yield attempts


@contextlib.contextmanager
def _blocked_outbound_network_attempts() -> Iterator[list[str]]:
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def destination(address: tuple[str, int] | tuple[str, int, int, int] | str) -> str | None:
        if isinstance(address, str):
            return address
        if not address:
            return None
        host = str(address[0])
        port = int(address[1]) if len(address) > 1 else 0
        if host in {"127.0.0.1", "::1", "localhost"}:
            return None
        return f"{host}:{port}"

    def blocked_create_connection(address, *args, **kwargs):
        target = destination(address)
        if target:
            attempts.append(f"socket.create_connection:{target}")
            raise AssertionError(f"blocked outbound socket.create_connection to {target}")
        attempts.append(f"socket.create_connection:{address}")
        raise AssertionError(f"blocked socket.create_connection to {address}")

    def blocked_connect(sock: socket.socket, address: tuple[str, int] | tuple[str, int, int, int] | str) -> None:
        target = destination(address)
        if target:
            attempts.append(f"socket.connect:{target}")
            raise AssertionError(f"blocked outbound socket connect to {target}")
        return real_connect(sock, address)

    def blocked_connect_ex(sock: socket.socket, address: tuple[str, int] | tuple[str, int, int, int] | str) -> int:
        target = destination(address)
        if target:
            attempts.append(f"socket.connect_ex:{target}")
            raise AssertionError(f"blocked outbound socket connect_ex to {target}")
        return real_connect_ex(sock, address)

    def blocked_urlopen(url, *args, **kwargs):
        attempts.append(f"urlopen:{url}")
        raise AssertionError(f"blocked outbound urlopen to {url}")

    with (
        patch("socket.create_connection", new=blocked_create_connection),
        patch("socket.socket.connect", new=blocked_connect),
        patch("socket.socket.connect_ex", new=blocked_connect_ex),
        patch("urllib.request.urlopen", new=blocked_urlopen),
        patch("deepfake_lens.tests.test_core.urlopen", new=blocked_urlopen),
    ):
        yield attempts


class DeepfakeLensCoreTest(unittest.TestCase):
    def test_cancel_event_without_file_timeout_interrupts_worker_and_leaves_no_child(self) -> None:
        cancel_event = threading.Event()
        process_alive = True
        observed_timeout: list[float] = []

        class FakeProcess:
            exitcode = None

            def start(self) -> None:
                return

            def join(self, timeout: float | None = None) -> None:
                if timeout is not None:
                    observed_timeout.append(timeout)
                cancel_event.set()

            def is_alive(self) -> bool:
                return process_alive

            def terminate(self) -> None:
                nonlocal process_alive
                process_alive = False

            def kill(self) -> None:
                nonlocal process_alive
                process_alive = False

        class FakeContext:
            def Queue(self, *, maxsize: int) -> object:
                del maxsize
                return object()

            def Process(self, *, target: object, args: tuple[object, object]) -> FakeProcess:
                del target
                del args
                return FakeProcess()

        with patch("deepfake_lens.core_worker.mp.get_context", return_value=FakeContext()), self.assertRaises(ScanCancelledError):
            _analyze_file_with_timeout(
                Path("sample.mp4"),
                root=None,
                text_bytes=4096,
                metadata_bytes=65536,
                pixel_mode="off",
                pixel_max_side=768,
                heatmaps=False,
                heatmap_dir=None,
                model_path=None,
                per_file_timeout_seconds=None,
                audio_max_analysis_seconds=15.0,
                cancel_event=cancel_event,
            )

        self.assertFalse(process_alive)
        self.assertTrue(observed_timeout)

    def test_text_ai_disclosure_is_high_and_assistant_source(self) -> None:
        result = analyze_text(
            "As an AI language model, I can provide a balanced approach.\n"
            "1. It is important to note the context.\n"
            "2. Overall, this can help users.\n"
            "3. In conclusion, it depends on multiple perspectives."
        )

        self.assertEqual(result.band, RiskBand.HIGH)
        self.assertEqual(result.source_guess.label, "AI 어시스턴트 문체 추정")

    def test_generic_ai_like_text_does_not_invent_vendor(self) -> None:
        result = analyze_text("결론적으로 이 문제는 다양한 관점에서 접근해야 합니다. 균형 잡힌 이해가 도움이 됩니다.")

        self.assertEqual(result.source_guess.confidence, SourceConfidence.UNKNOWN)
        self.assertEqual(result.source_guess.label, "출처 단서 없음")
        report = analyze_text_document("As an AI language model, I can help.", name="inline")
        self.assertEqual(report["version"], "text-detector-report-v1")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "note.txt"
            path.write_text("As an AI language model, I can help.", encoding="utf-8")
            self.assertEqual(analyze_text_file(path)["name"], str(path))

    def test_stable_diffusion_a1111_metadata_is_high(self) -> None:
        result = analyze_image_metadata(
            {
                "png.parameters": (
                    "portrait\nNegative prompt: blurry\n"
                    "Steps: 30, Sampler: DPM++ 2M, CFG scale: 7, Seed: 1234, Model hash: abc123"
                )
            },
            dimensions=(1024, 1024),
        )

        self.assertEqual(result.band, RiskBand.HIGH)
        self.assertEqual(result.source_guess.label, "Stable Diffusion / A1111 추정")

    def test_comfyui_metadata_is_high(self) -> None:
        result = analyze_image_metadata({"png.workflow": '{"1":{"class_type":"KSampler","inputs":{"seed":1}}}'})

        self.assertEqual(result.band, RiskBand.HIGH)
        self.assertEqual(result.source_guess.label, "ComfyUI 추정")

    def test_modern_generator_metadata_source_rules(self) -> None:
        flux = analyze_image_metadata({"header.text": "Generated with FLUX.1 by Black Forest Labs"})
        ideogram = analyze_image_metadata({"header.text": "prompt exported from Ideogram"})
        imagen = analyze_image_metadata({"header.text": "Gemini Imagen generation"})

        self.assertEqual(flux.source_guess.label, "Flux / Black Forest Labs 추정")
        self.assertEqual(flux.source_guess.key, "flux-bfl")
        self.assertIn("FLUX", flux.next_checks[0])
        self.assertEqual(ideogram.source_guess.label, "Ideogram 추정")
        self.assertEqual(imagen.source_guess.label, "Google Imagen/Gemini/Veo 추정")

    def test_ai_source_profiles_cover_current_generators_and_sidecars(self) -> None:
        catalog = list_ai_source_profiles()
        keys = {str(row["key"]) for row in catalog["profiles"] if isinstance(row, dict)}
        self.assertIn("openai-gpt-image-dalle-sora", keys)
        self.assertIn("google-imagen-gemini-veo", keys)
        self.assertIn("kling", keys)
        self.assertIn("bytedance-seedance", keys)
        self.assertIn("alibaba-wan", keys)
        self.assertIn("ltx-video", keys)
        self.assertIn("runway-gen", keys)
        self.assertIn("flux-bfl", keys)

        match = match_ai_source_profile({"sidecar.tool": "Kling AI Video 3.0 Omni"}, media="video")
        assert match is not None
        self.assertEqual(match["key"], "kling")
        self.assertEqual(match["confidence"], "high")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "generated.png"
            _write_rgb_png(image, 8, 8, lambda x, y: (20, 30, 40))
            image.with_suffix(image.suffix + ".source.json").write_text(json.dumps({"tool": "Sora", "provider": "OpenAI"}), encoding="utf-8")
            item = analyze_file(image, root=root)
            assert item.result is not None
            self.assertEqual(item.result.source_guess.key, "openai-gpt-image-dalle-sora")
            self.assertEqual(item.result.source_attribution_label, "OpenAI GPT Image/DALL-E/Sora 추정")
            self.assertTrue(any("Content Credentials" in check for check in item.result.next_checks))

            json_path = root / "profiles.json"
            md_path = root / "profiles.md"
            write_ai_source_profiles_json(json_path, media="image")
            write_ai_source_profiles_markdown(md_path, query="OpenAI")
            self.assertIn("deepfake-lens-ai-source-profiles-v1", json_path.read_text(encoding="utf-8"))
            self.assertIn("OpenAI GPT Image", md_path.read_text(encoding="utf-8"))

            methods = list_ai_source_attribution_methods(media="video")
            method_keys = {str(row["key"]) for row in methods["methods"] if isinstance(row, dict)}
            self.assertIn("verified-c2pa-content-credentials", method_keys)
            self.assertIn("provider-watermark-synthid", method_keys)
            self.assertIn("video-temporal-and-frame-fusion", method_keys)
            synthid_methods = list_ai_source_attribution_methods(query="SynthID")
            self.assertGreaterEqual(synthid_methods["count"], 1)

            methods_json = root / "methods.json"
            methods_md = root / "methods.md"
            write_ai_source_attribution_methods_json(methods_json, media="image")
            write_ai_source_attribution_methods_markdown(methods_md, query="C2PA")
            self.assertIn("source-attribution-methods-v1", methods_json.read_text(encoding="utf-8"))
            self.assertIn("C2PA", methods_md.read_text(encoding="utf-8"))

            cli_methods = root / "cli-methods.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "ai-sources",
                    "--methods",
                    "--media",
                    "image",
                    "--json-out",
                    str(cli_methods),
                    "--format",
                    "json",
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn("source-attribution-methods-v1", completed.stdout)
            self.assertIn("verified-c2pa-content-credentials", cli_methods.read_text(encoding="utf-8"))

    def test_content_provenance_reports_c2pa_and_synthid_conservatively(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            verified = root / "verified.png"
            verified.write_bytes(_png(_chunk(b"tEXt", b"ContentCredentials\x00claim_generator=OpenAI Sora ai generated")))
            verified.with_suffix(verified.suffix + ".c2pa.json").write_text(
                json.dumps({"verifier": "c2patool", "verified": True, "status": "verified", "claim_generator": "OpenAI Sora"}),
                encoding="utf-8",
            )
            tampered = root / "tampered.png"
            tampered.write_bytes(_png())
            tampered.with_suffix(tampered.suffix + ".c2pa.json").write_text(
                json.dumps({"verifier": "c2patool", "verified": False, "status": "tampered"}),
                encoding="utf-8",
            )
            synthid = root / "synthid.png"
            synthid.write_bytes(_png(_chunk(b"tEXt", b"SynthID\x00Google SynthID watermark signal")))

            verified_report = inspect_content_provenance(verified)
            self.assertEqual(verified_report["status"], "present_unverified")
            self.assertFalse(verified_report["official_verifier_used"])
            self.assertTrue(verified_report["synthetic_media_likely"])
            item = analyze_file(verified, root=root)
            assert item.result is not None
            self.assertEqual(item.result.content_provenance["status"], "present_unverified")
            self.assertIn("provenance", item.result.explanation)
            provenance_explanation = item.result.explanation["provenance"]
            self.assertIsInstance(provenance_explanation, dict)
            self.assertEqual(provenance_explanation["content_provenance_status"], "present_unverified")

            tampered_report = inspect_content_provenance(tampered)
            self.assertEqual(tampered_report["status"], "tampered")
            synthid_report = inspect_content_provenance(synthid)
            self.assertEqual(synthid_report["status"], "present_unverified")
            self.assertEqual(synthid_report["provenance_type"], "synthid")
            watermark_verification = synthid_report["watermark_verification"]
            self.assertIsInstance(watermark_verification, dict)
            self.assertEqual(watermark_verification["status"], "unsupported")

            report_path = root / "content-provenance.json"
            report = build_content_provenance_report(root)
            write_content_provenance_report(report_path, report)
            self.assertEqual(report["version"], "content-provenance-report-v1")
            self.assertEqual(report["summary"]["present_unverified"], 2)
            self.assertIn("content-provenance-report-v1", report_path.read_text(encoding="utf-8"))

            cli_out = root / "cli-content-provenance.json"
            completed = subprocess.run(
                [sys.executable, "-m", "deepfake_lens", "content-provenance", str(root), "--out", str(cli_out)],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"verified": 0', completed.stdout)
            self.assertIn('"present_unverified": 2', completed.stdout)
            self.assertIn('"official_verifier_verified": 0', completed.stdout)
            self.assertIn("content-provenance-report-v1", cli_out.read_text(encoding="utf-8"))

    def test_content_provenance_can_run_configured_official_verifiers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "generated.png"
            image.write_bytes(_png(_chunk(b"tEXt", b"ContentCredentials\x00claim_generator=OpenAI ai generated SynthID")))
            fake_c2pa = root / "fake-c2pa"
            fake_c2pa.write_text(
                "#!/bin/sh\n"
                "printf '%s' '{\"verifier\":\"c2patool\",\"verified\":true,\"status\":\"verified\",\"claim_generator\":\"OpenAI\"}'\n",
                encoding="utf-8",
            )
            fake_c2pa.chmod(0o755)
            fake_watermark = root / "fake-watermark"
            fake_watermark.write_text(
                "#!/bin/sh\n"
                "printf '%s' '{\"provider\":\"SynthID\",\"detected\":true,\"status\":\"verified\"}'\n",
                encoding="utf-8",
            )
            fake_watermark.chmod(0o755)

            c2pa_result = run_c2pa_verifier(image, tool=str(fake_c2pa))
            self.assertEqual(c2pa_result["status"], "verified")
            watermark_result = run_watermark_verifier(image, command_template=f"{fake_watermark} {{path}}")
            self.assertEqual(watermark_result["status"], "verified")
            bad_watermark_result = run_watermark_verifier(image, command_template=f"{fake_watermark} {{missing}}")
            self.assertEqual(bad_watermark_result["status"], "error")

            report = inspect_content_provenance(
                image,
                use_official_verifiers=True,
                c2pa_tool=str(fake_c2pa),
                watermark_command=f"{fake_watermark} {{path}}",
            )
            self.assertEqual(report["status"], "verified")
            self.assertTrue(report["official_verifier_used"])
            self.assertEqual(report["c2pa_verification"]["status"], "verified")
            self.assertEqual(report["watermark_verification"]["status"], "verified")
            self.assertTrue(any(signal.get("source") == "official_verifier" for signal in report["signals"]))

            cli_out = root / "official-content-provenance.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "content-provenance",
                    str(root),
                    "--out",
                    str(cli_out),
                    "--official-verifiers",
                    "--c2patool",
                    str(fake_c2pa),
                    "--watermark-command",
                    f"{fake_watermark} {{path}}",
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"verified": 1', completed.stdout)
            payload = json.loads(cli_out.read_text(encoding="utf-8"))
            self.assertTrue(payload["verifier_config"]["official_verifiers_requested"])

    def test_scan_merges_local_c2pa_bytes_into_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "adobe-like.jpg"
            image.write_bytes(b"\xff\xd8" + (b"\x00" * 512) + b"c2pa manifest_store Content Credentials claim_generator=Adobe Firefly ai generated")

            item = analyze_file(image, root=root)

            assert item.result is not None
            self.assertEqual(item.result.content_provenance["status"], "present_unverified")
            self.assertTrue(item.result.content_provenance["synthetic_media_likely"])
            self.assertIn("content_provenance", item.result.to_json())
            self.assertIn("evidence_panel", item.result.to_json())

    def test_forensic_context_records_hash_timeline_software_and_report_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "edited.png"
            image.write_bytes(_png(_chunk(b"tEXt", b"Software\x00Adobe Photoshop")))

            item = analyze_file(image, root=root)
            assert item.result is not None
            self.assertIn("sha256", item.result.file_integrity)
            self.assertEqual(item.result.timeline_consistency["version"], "forensic-evidence-v1")
            trace_count = item.result.software_traces["trace_count"]
            self.assertIsInstance(trace_count, int)
            self.assertGreaterEqual(trace_count, 1)
            self.assertEqual(item.result.evidence_panel["version"], "forensic-evidence-v1")

            html = root / "report.html"
            summary, items = scan_directory(root)
            write_html_report(html, summary, items)
            html_text = html.read_text(encoding="utf-8")
            self.assertIn("forensics", html_text)
            self.assertIn("sha256=", html_text)

    def test_video_scan_uses_ffprobe_metadata_and_forensic_panel(self) -> None:
        ffprobe_payload = {
            "format": {
                "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                "duration": "2.0",
                "tags": {"encoder": "Lavf59.27.100", "creation_time": "2099-01-01T00:00:00Z"},
            },
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1280,
                    "height": 720,
                    "avg_frame_rate": "30/1",
                    "tags": {"handler_name": "Apple Video Media Handler"},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "clip.mp4"
            video.write_bytes(b"not-real-video c2pa Content Credentials")
            with patch("deepfake_lens.forensics.shutil.which", return_value="/usr/bin/ffprobe"), patch(
                "deepfake_lens.forensics.subprocess.run",
                return_value=subprocess.CompletedProcess(["ffprobe"], 0, stdout=json.dumps(ffprobe_payload), stderr=""),
            ):
                item = analyze_file(video, root=root)

            self.assertEqual(item.kind, "video")
            assert item.result is not None
            self.assertTrue(item.result.video_metadata["available"])
            self.assertEqual(item.result.content_provenance["status"], "present_unverified")
            trace_count = item.result.software_traces["trace_count"]
            self.assertIsInstance(trace_count, int)
            self.assertGreaterEqual(trace_count, 1)
            self.assertEqual(item.result.timeline_consistency["status"], "suspicious")
            self.assertEqual(item.result.evidence_panel["overall"], "strong_evidence")

    def test_source_attribution_model_trains_evaluates_and_integrates_with_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flux_dir = root / "train" / "ai" / "flux"
            ideogram_dir = root / "train" / "ai" / "ideogram"
            real_dir = root / "train" / "real" / "camera"
            flux_dir.mkdir(parents=True)
            ideogram_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            for index in range(2):
                _write_rgb_png(
                    flux_dir / f"flux-{index}.png",
                    64,
                    64,
                    lambda x, y, offset=index: (245, 245, 245) if ((x + offset) // 4 + y // 4) % 2 == 0 else (18, 20, 24),
                )
                _write_rgb_png(
                    ideogram_dir / f"ideogram-{index}.png",
                    64,
                    64,
                    lambda x, y, offset=index: (20, 210, 120) if ((x + offset) // 6) % 2 == 0 else (30, 40, 210),
                )
                _write_rgb_png(
                    real_dir / f"real-{index}.png",
                    64,
                    64,
                    lambda x, y, offset=index: (90 + ((x + offset) % 25), 95 + (y % 19), 105 + ((x + y) % 17)),
                )

            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            profile = train_source_attribution_model(root, manifest_path=manifest, min_class_count=1)

            self.assertEqual(profile["type"], "deepfake-lens-source-centroid-v1")
            self.assertTrue(profile["ready"])
            self.assertEqual(profile["ready_blockers"], [])
            self.assertIn("flux-bfl", profile["classes"])
            self.assertIn("ideogram", profile["classes"])
            self.assertIn("real-camera", profile["classes"])
            self.assertTrue(profile["classes"]["flux-bfl"]["prototypes"])
            self.assertIn("path_hash", profile["classes"]["flux-bfl"]["prototypes"][0])
            self.assertNotIn("basename", profile["classes"]["flux-bfl"]["prototypes"][0])
            self.assertNotIn("path", profile["classes"]["flux-bfl"]["prototypes"][0])
            self.assertEqual(profile["privacy"]["prototype_paths"], "redacted")
            self.assertIn("per_source", profile["calibration"])
            self.assertIn("flux-bfl", profile["calibration"]["per_source"])
            self.assertTrue(profile["reject_policy"]["closed_set"])

            model_path = root / "source-model.json"
            write_source_attribution_model(root, model_path, manifest_path=manifest, min_class_count=1)
            prediction = predict_source_attribution(profile, flux_dir / "flux-0.png")
            self.assertTrue(prediction.available)
            self.assertFalse(prediction.unknown)
            self.assertEqual(prediction.source, "flux-bfl")
            self.assertTrue(prediction.prototype_matches)
            self.assertEqual(prediction.prototype_matches[0]["source"], "flux-bfl")
            self.assertTrue(prediction.prototype_matches[0]["privacy_safe"])
            self.assertIn("path_hash", prediction.prototype_matches[0])
            self.assertNotIn("basename", prediction.prototype_matches[0])
            self.assertNotIn("path", prediction.prototype_matches[0])
            self.assertIn("source_threshold", prediction.top_matches[0])
            self.assertGreaterEqual(prediction.confidence, 0.2)
            strict_profile = {**profile, "calibration": {"min_similarity": 1.01, "min_margin": 1.0}}
            rejected = predict_source_attribution(strict_profile, flux_dir / "flux-0.png")
            self.assertTrue(rejected.unknown)
            self.assertEqual(rejected.source, "unknown")

            evaluation = evaluate_source_attribution_model(root, model_path, manifest_path=manifest)
            self.assertEqual(evaluation["samples"], 6)
            self.assertEqual(evaluation["metrics"]["top1_accuracy"], 1.0)
            self.assertIn("macro_top1_accuracy", evaluation["metrics"])
            self.assertIn("mean_confidence", evaluation["metrics"])
            self.assertIn("calibration_metrics", evaluation)
            self.assertIn("source_expected_calibration_error", evaluation["metrics"])
            self.assertIn("source_brier_score", evaluation["metrics"])
            self.assertEqual(evaluation["calibration_metrics"]["sample_count"], 6)
            self.assertEqual(len(evaluation["calibration_metrics"]["reliability_bins"]), 10)
            self.assertTrue(evaluation["calibration_metrics"]["abstention_curve"])
            self.assertEqual(evaluation["per_source"]["flux-bfl"]["samples"], 2)

            self.assertTrue(evaluation["items"][0]["prototype_matches"])
            self.assertIn("flux-bfl", evaluation["confusion"])
            self.assertTrue(evaluation["reject_policy"]["closed_set"])
            self.assertTrue(evaluation["evaluation_scope"]["resubstitution"])
            self.assertIn("not claimable validation", evaluation["evaluation_scope"]["warning"])
            self.assertEqual(evaluation["open_set"]["unseen_samples"], 0)
            self.assertIn("open_set_false_attribution_rate", evaluation["metrics"])
            eval_path = root / "source-eval.json"
            write_source_attribution_eval(root, model_path, eval_path, manifest_path=manifest)
            self.assertIn("source-attribution-eval-v1", eval_path.read_text(encoding="utf-8"))
            card = build_model_data_card(model_path=model_path, source_eval_path=eval_path, manifest_path=manifest)
            self.assertEqual(card["version"], "deepfake-lens-model-data-card-v1")
            self.assertIn("Local smoke-test execution", card["claims"]["allowed"][0])
            self.assertTrue(any("same-manifest" in item for item in card["claims"]["forbidden"]))
            card_path = root / "model-card.json"
            card_md = root / "model-card.md"
            write_model_data_card(card_path, model_path=model_path, source_eval_path=eval_path, manifest_path=manifest)
            write_model_data_card_markdown(card_md, card)
            self.assertIn("deepfake-lens-model-data-card-v1", card_path.read_text(encoding="utf-8"))
            self.assertIn("Forbidden Claims", card_md.read_text(encoding="utf-8"))

            unseen_dir = root / "holdout" / "ai" / "midjourney"
            unseen_dir.mkdir(parents=True)
            _write_rgb_png(
                unseen_dir / "midjourney-0.png",
                64,
                64,
                lambda x, y: (180, 35, 210) if (x // 5 + y // 7) % 2 == 0 else (42, 70, 120),
            )
            open_manifest = root / "open-set-manifest.json"
            write_manifest(root, open_manifest)
            open_eval = evaluate_source_attribution_model(root, model_path, manifest_path=open_manifest)
            self.assertGreaterEqual(open_eval["open_set"]["unseen_samples"], 1)
            self.assertGreaterEqual(open_eval["metrics"]["open_set_false_attribution_rate"], 0.0)
            self.assertGreaterEqual(open_eval["metrics"]["open_set_unknown_precision"], 0.0)
            self.assertGreaterEqual(open_eval["metrics"]["open_set_unknown_recall"], 0.0)
            self.assertTrue(open_eval["open_set"]["unseen_source_labels"])

            profile_check = validate_model_profile(model_path, flux_dir / "flux-0.png")
            self.assertTrue(profile_check["available"])
            self.assertEqual(profile_check["source_attribution"], "flux-bfl")
            self.assertIn("flux-bfl", profile_check["source_scores"])
            self.assertTrue(profile_check["source_top_matches"])
            self.assertTrue(profile_check["source_prototype_matches"])
            missing_check = validate_model_profile(model_path, root / "missing-folder")
            self.assertFalse(missing_check["available"])
            self.assertEqual(missing_check["source_scores"], {})
            self.assertEqual(missing_check["source_top_matches"], [])
            item = analyze_file(flux_dir / "flux-0.png", root=root, model_path=model_path)
            assert item.result is not None
            assert item.result.model_analysis is not None
            self.assertEqual(item.result.model_analysis.source_attribution, "flux-bfl")
            self.assertTrue(item.result.model_analysis.source_top_matches)
            self.assertEqual(item.result.source_attribution_label, "flux-bfl")
            item_json = item.to_json()
            result_payload = item_json["result"]
            self.assertIsInstance(result_payload, dict)
            model_analysis = result_payload["model_analysis"]
            self.assertIsInstance(model_analysis, dict)
            explanation = result_payload["explanation"]
            self.assertIsInstance(explanation, dict)
            self.assertTrue(model_analysis["source_top_matches"])
            self.assertIn("pixel_forensic", explanation)
            self.assertIn("model_inference", explanation)
            html_path = root / "source-report.html"
            source_summary = BatchScanSummary(total=1, analyzed=1, high=0, medium=1, unknown=0, low=0, unsupported_or_failed=0, capped=False)
            write_html_report(html_path, source_summary, [item])
            self.assertIn("source evidence", html_path.read_text(encoding="utf-8"))

            cli_model = root / "cli-source-model.json"
            cli_eval = root / "cli-source-eval.json"
            train_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "source-train",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--out",
                    str(cli_model),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(train_cli.returncode, 0, train_cli.stderr)
            self.assertTrue(cli_model.exists())
            train_payload = json.loads(train_cli.stdout)
            self.assertEqual(train_payload["ready_blockers"], [])
            eval_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "source-eval",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--model",
                    str(cli_model),
                    "--out",
                    str(cli_eval),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(eval_cli.returncode, 0, eval_cli.stderr)
            self.assertTrue(cli_eval.exists())
            self.assertIn("open_set_false_attribution_rate", cli_eval.read_text(encoding="utf-8"))
            cli_card = root / "cli-model-card.json"
            cli_card_md = root / "cli-model-card.md"
            card_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "model-card",
                    "--model",
                    str(cli_model),
                    "--source-eval",
                    str(cli_eval),
                    "--manifest",
                    str(manifest),
                    "--out",
                    str(cli_card),
                    "--md-out",
                    str(cli_card_md),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(card_cli.returncode, 0, card_cli.stderr)
            self.assertIn("deepfake-lens-model-data-card-v1", cli_card.read_text(encoding="utf-8"))
            self.assertIn("Allowed Claims", cli_card_md.read_text(encoding="utf-8"))

    def test_source_attribution_profile_version_mismatch_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "image.png"
            _write_rgb_png(image, 16, 16, lambda x, y: (x * 8 % 255, y * 8 % 255, 120))
            profile = {
                "type": "deepfake-lens-source-centroid-v1",
                "feature_version": "local-distributional-forensics-v1",
                "ready": True,
                "classes": {
                    "flux-bfl": {"centroid": [1.0], "prototypes": []},
                    "real-camera": {"centroid": [0.0], "prototypes": []},
                },
            }

            prediction = predict_source_attribution(profile, image)

            self.assertFalse(prediction.available)
            self.assertIn("feature version", prediction.detail)

    def test_unready_source_attribution_profile_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flux_dir = root / "train" / "ai" / "flux"
            flux_dir.mkdir(parents=True)
            _write_rgb_png(
                flux_dir / "flux-0.png",
                64,
                64,
                lambda x, y: (245, 245, 245) if (x // 4 + y // 4) % 2 == 0 else (18, 20, 24),
            )

            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            model_path = root / "unready-source-model.json"
            profile = write_source_attribution_model(root, model_path, manifest_path=manifest)

            self.assertFalse(profile["ready"])
            self.assertIn("missing real-camera class", profile["ready_blockers"])
            self.assertTrue(any("need at least 2 AI source classes" in blocker for blocker in profile["ready_blockers"]))
            prediction = predict_source_attribution(profile, flux_dir / "flux-0.png")
            self.assertFalse(prediction.available)
            self.assertEqual(prediction.source_scores, {})
            self.assertEqual(prediction.detail, "source attribution model is not ready")

            profile_check = validate_model_profile(model_path, flux_dir / "flux-0.png")
            self.assertFalse(profile_check["available"])
            self.assertEqual(profile_check["source_scores"], {})
            self.assertIn("missing real-camera class", profile_check["limitations"])

            item = analyze_file(flux_dir / "flux-0.png", root=root, model_path=model_path)
            assert item.result is not None
            assert item.result.model_analysis is not None
            self.assertFalse(item.result.model_analysis.available)
            self.assertEqual(item.result.model_analysis.source_scores, {})

    def test_claim_policy_enforces_supported_claim_levels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "summary": {"total": 1, "analyzed": 1},
                        "items": [
                            {
                                "path": "sample.png",
                                "status": "analyzed",
                                "result": {
                                    "score": 88,
                                    "ai_score": 88,
                                    "content_class": "ai_generated",
                                    "source_attribution_label": "Midjourney 추정",
                                    "source_guess": {"label": "Midjourney 추정", "confidence": "medium"},
                                    "content_provenance": {"status": "present_unverified"},
                                },
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            bad_eval_path = root / "source-eval-bad.json"
            bad_eval_path.write_text(
                json.dumps({"samples": 3, "evaluation_scope": {"resubstitution": True}, "metrics": {}}, ensure_ascii=False),
                encoding="utf-8",
            )
            bad_card_path = root / "model-card-bad.json"
            bad_card_path.write_text(
                json.dumps({"model": {"ready": False, "ready_blockers": ["too few classes"]}, "claims": {"forbidden": []}}, ensure_ascii=False),
                encoding="utf-8",
            )

            blocked = build_claim_policy_report(scan_path=scan_path, source_eval_path=bad_eval_path, model_card_path=bad_card_path)
            self.assertEqual(blocked["version"], "deepfake-lens-claim-policy-v1")
            self.assertEqual(blocked["max_allowed_level"], "source_hint")
            self.assertFalse(blocked["claim_levels"]["source_attribution"]["allowed"])
            self.assertTrue(any("Closed-set source attribution" in item["claim"] for item in blocked["blocked_claims"]))

            weak_eval_path = root / "source-eval-weak-heldout.json"
            weak_eval_path.write_text(
                json.dumps(
                    {
                        "samples": 41,
                        "evaluation_scope": {"resubstitution": False},
                        "metrics": {"top1_accuracy": 0.0, "classified_rate": 0.0, "open_set_false_attribution_rate": 0.25},
                        "calibration_metrics": {"expected_calibration_error": 0.35},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            ready_card_path = root / "model-card-ready.json"
            ready_card_path.write_text(
                json.dumps({"model": {"ready": True, "ready_blockers": []}, "claims": {"allowed": ["local"], "forbidden": []}}, ensure_ascii=False),
                encoding="utf-8",
            )
            weak = build_claim_policy_report(scan_path=scan_path, source_eval_path=weak_eval_path, model_card_path=ready_card_path)
            self.assertFalse(weak["claim_levels"]["source_attribution"]["allowed"])
            self.assertTrue(any("top1_accuracy" in item["reason"] for item in weak["blocked_claims"]))

            good_scan_path = root / "scan-verified.json"
            payload = json.loads(scan_path.read_text(encoding="utf-8"))
            payload["items"][0]["result"]["content_provenance"] = {
                "status": "verified",
                "official_verifier_used": True,
                "verification_evidence": [
                    {
                        "source": "official_verifier",
                        "kind": "c2pa_trust",
                        "status": "verified",
                        "raw_output_sha256": "a" * 64,
                    }
                ],
            }
            good_scan_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            good_eval_path = root / "source-eval-good.json"
            good_eval_path.write_text(
                json.dumps(
                    {
                        "samples": 12,
                        "evaluation_scope": {"resubstitution": False},
                        "metrics": {"top1_accuracy": 0.91, "open_set_false_attribution_rate": 0.08},
                        "calibration_metrics": {"expected_calibration_error": 0.07},
                        "open_set_gate": {"passed": True, "blockers": []},
                        "heldout_claim_gate": {
                            "source_attribution_allowed": True,
                            "max_allowed_claim": "source_attribution",
                            "blockers": [],
                            "robustness_transform_report": {"available": True, "passed": True, "blockers": []},
                        },
                        "source_claim_policy": {"allowed": True, "blockers": []},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            good_card_path = root / "model-card-good.json"
            good_card_path.write_text(
                json.dumps({"model": {"ready": True, "ready_blockers": []}, "claims": {"allowed": ["held out"], "forbidden": []}}, ensure_ascii=False),
                encoding="utf-8",
            )
            out = root / "claim-policy.json"
            md = root / "claim-policy.md"
            allowed = write_claim_policy_report(out, scan_path=good_scan_path, source_eval_path=good_eval_path, model_card_path=good_card_path)
            write_claim_policy_markdown(md, allowed)
            self.assertEqual(allowed["max_allowed_level"], "provenance_verified")
            self.assertFalse(allowed["claim_levels"]["source_attribution"]["allowed"])
            self.assertFalse(allowed["source_claim_contract"]["source_attribution_allowed"])
            self.assertEqual(allowed["claim_level"], allowed["claim_strength"]["level"])
            self.assertIn("evidence_basis", allowed)
            self.assertIn("limitations", allowed)
            self.assertIn("recommended_wording", allowed)
            self.assertTrue(allowed["recommended_wording"])
            self.assertIn("deepfake-lens-claim-policy-v1", out.read_text(encoding="utf-8"))
            self.assertIn("Blocked Claims", md.read_text(encoding="utf-8"))
            self.assertIn("claim_strength", allowed)
            self.assertIn("Claim Strength", md.read_text(encoding="utf-8"))
            self.assertIn("Evidence Basis", md.read_text(encoding="utf-8"))
            self.assertIn("Recommended Wording", md.read_text(encoding="utf-8"))

            cli_out = root / "claim-policy-cli.json"
            cli_run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "claim-policy",
                    "--scan-json",
                    str(good_scan_path),
                    "--source-eval",
                    str(good_eval_path),
                    "--model-card",
                    str(good_card_path),
                    "--out",
                    str(cli_out),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cli_run.returncode, 0, cli_run.stderr)
            self.assertIn("provenance_verified", cli_out.read_text(encoding="utf-8"))
            self.assertIn('"claim_level"', cli_run.stdout)
            self.assertIn('"evidence_basis"', cli_run.stdout)
            self.assertIn('"limitations"', cli_run.stdout)
            self.assertIn('"recommended_wording"', cli_run.stdout)

    def test_claim_policy_current_shape_is_nested_under_claim_strength(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "sample.png",
                                "result": {
                                    "score": 88,
                                    "ai_score": 88,
                                    "content_class": "ai_generated",
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            eval_path = root / "holdout.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "version": "holdout-calibration-report-v1",
                        "root": str(root),
                        "manifest_path": str(root / "manifest.json"),
                        "calibration_split": ["val"],
                        "test_split": ["test"],
                        "test_evaluation": {
                            "threshold": 52,
                            "threshold_source": "holdout_calibration",
                            "metrics": {
                                "samples": 200,
                                "true_positive": 90,
                                "false_positive": 10,
                                "true_negative": 90,
                                "false_negative": 10,
                                "recall": 0.9,
                                "false_positive_rate": 0.1,
                                "auroc": 0.8,
                                "average_precision": 0.8,
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=eval_path)
            self.assertEqual(policy["claim_level"], "L3")
            self.assertEqual(policy["claim_strength"]["level"], "L3")
            self.assertIn("evidence_basis", policy)
            self.assertIn("limitations", policy)
            self.assertIn("recommended_wording", policy)
            self.assertIn("evidence_basis", policy["claim_strength"])
            self.assertIn("allowed_phrases", policy["claim_strength"])

    def test_claim_policy_contract_baseline_pins_current_claim_strength_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "sample.png",
                                "result": {
                                    "score": 88,
                                    "ai_score": 88,
                                    "content_class": "ai_generated",
                                    "source_guess": {"label": "출처 단서 없음", "confidence": "unknown"},
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            payload = build_claim_policy_report(scan_path=scan_path)
            claim_strength = payload["claim_strength"]

            self.assertEqual(payload["version"], "deepfake-lens-claim-policy-v1")
            self.assertEqual(payload["max_allowed_level"], "ai_detection")
            self.assertEqual(claim_strength["version"], "deepfake-lens-claim-strength-v1")
            self.assertEqual(claim_strength["level"], "L2")
            self.assertEqual(claim_strength["label"], "internal_triage_suspicion")
            self.assertEqual(claim_strength["label_ko"], "내부 선별용 의심")
            self.assertEqual(claim_strength["scope"], "this_file")
            self.assertEqual(claim_strength["existing_policy_mapping"], {"max_allowed_level": "ai_detection", "mapped_level": "L2"})
            self.assertEqual(claim_strength["evidence_basis"]["eval_path"], "")
            self.assertEqual(claim_strength["metrics"]["samples"], 0)
            self.assertEqual(claim_strength["independent_lanes"], [{"lane": "local_or_external_detector", "strength": "weak", "detail": "scan/eval AI detection evidence"}])
            self.assertEqual(claim_strength["allowed_phrases"], [
                "내부 triage 기준으로 AI/조작 의심 후보입니다.",
                "추가 확인이 필요한 파일로 분류할 수 있습니다.",
            ])
            self.assertEqual(claim_strength["forbidden_phrases"], [
                "확실히 AI 생성입니다.",
                "증거상 조작이 확정입니다.",
                "법적으로 딥페이크입니다.",
                "confirmed AI-generated",
                "legal proof of deepfake",
            ])
            self.assertIn("missing_heldout_eval_artifact", claim_strength["blockers"])
            self.assertIn("Attach a non-overlapping held-out eval or holdout calibration report before using L3 wording.", claim_strength["next_checks"])
            self.assertTrue(claim_strength["expires_at"])
            self.assertTrue(claim_strength["generated_at"])

    def test_claim_policy_contract_requires_new_payload_fields_and_level_specific_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "sample.png",
                                "result": {
                                    "score": 88,
                                    "ai_score": 88,
                                    "content_class": "ai_generated",
                                    "source_guess": {"label": "출처 단서 없음", "confidence": "unknown"},
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            eval_path = root / "holdout-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "threshold": 52,
                        "threshold_source": "holdout_calibration",
                        "split_filter": ["test"],
                        "manifest_path": str(root / "manifest.json"),
                        "metrics": {
                            "samples": 200,
                            "true_positive": 90,
                            "false_positive": 10,
                            "true_negative": 90,
                            "false_negative": 10,
                            "recall": 0.9,
                            "false_positive_rate": 0.1,
                            "auroc": 0.8,
                            "average_precision": 0.8,
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            holdout_report = root / "holdout-report.json"
            holdout_report.write_text(
                json.dumps(
                    {
                        "version": "holdout-calibration-report-v1",
                        "root": str(root),
                        "manifest_path": str(root / "manifest.json"),
                        "calibration_split": ["val"],
                        "test_split": ["test"],
                        "test_evaluation": {
                            "threshold": 52,
                            "threshold_source": "holdout_calibration",
                            "metrics": {
                                "samples": 1000,
                                "true_positive": 490,
                                "false_positive": 10,
                                "true_negative": 490,
                                "false_negative": 10,
                                "recall": 0.98,
                                "false_positive_rate": 0.02,
                                "auroc": 0.9,
                                "average_precision": 0.9,
                            },
                            "robustness": {
                                "jpeg_q75": {"samples": 40, "false_positive_rate": 0.05, "recall": 0.8, "auroc": 0.86, "average_precision": 0.86},
                                "resize_512": {"samples": 40, "false_positive_rate": 0.04, "recall": 0.75, "auroc": 0.88, "average_precision": 0.87},
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            source_eval = root / "source-eval.json"
            source_eval.write_text(
                json.dumps(
                    {
                        "samples": 20,
                        "evaluation_scope": {"resubstitution": False},
                        "metrics": {
                            "top1_accuracy": 0.8,
                            "classified_rate": 0.8,
                            "open_set_false_attribution_rate": 0.0,
                            "source_expected_calibration_error": 0.05,
                        },
                        "open_set_gate": {"passed": True, "blockers": []},
                        "heldout_claim_gate": {
                            "source_attribution_allowed": True,
                            "max_allowed_claim": "source_attribution",
                            "blockers": [],
                            "robustness_transform_report": {"available": True, "passed": True, "blockers": []},
                        },
                        "source_claim_policy": {"allowed": True, "blockers": []},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            model_card = root / "model-card.json"
            model_card.write_text(json.dumps({"model": {"ready": True}, "claims": {"allowed": ["source_attribution"], "forbidden": []}}, ensure_ascii=False), encoding="utf-8")

            l3_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=holdout_report)
            l4_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=holdout_report, source_eval_path=source_eval, model_card_path=model_card)

            self.assertEqual(l3_policy["claim_strength"]["level"], "L3")
            self.assertIn("claim_level", l3_policy)
            self.assertIn("evidence_basis", l3_policy)
            self.assertIn("limitations", l3_policy)
            self.assertIn("recommended_wording", l3_policy)
            self.assertEqual(l3_policy["claim_level"], "L3")
            self.assertIn("calibrated triage", l3_policy["limitations"])
            self.assertIn("operational triage", l3_policy["recommended_wording"])
            self.assertFalse(any("confirmed deepfake" in item.lower() for item in l3_policy["recommended_wording"]))

            self.assertEqual(l4_policy["claim_strength"]["level"], "L3")
            self.assertEqual(l4_policy["claim_level"], "L3")
            self.assertIn("strong_source_attribution_lane_missing", l4_policy["claim_strength"]["blockers"])
            self.assertIn("operational triage", l4_policy["recommended_wording"])
            self.assertFalse(any("confirmed ai-generated" in item.lower() for item in l4_policy["recommended_wording"]))

            verified_scan_path = root / "scan-verified.json"
            verified_payload = json.loads(scan_path.read_text(encoding="utf-8"))
            verified_payload["items"][0]["result"]["content_provenance"] = {
                "status": "verified",
                "official_verifier_used": True,
                "verification_evidence": [
                    {
                        "source": "official_verifier",
                        "kind": "c2pa_trust",
                        "status": "verified",
                        "raw_output_sha256": "b" * 64,
                    }
                ],
            }
            verified_scan_path.write_text(json.dumps(verified_payload, ensure_ascii=False), encoding="utf-8")
            l5_policy = build_claim_policy_report(scan_path=verified_scan_path, holdout_report_path=holdout_report, source_eval_path=source_eval, model_card_path=model_card)
            self.assertEqual(l5_policy["claim_strength"]["level"], "L5")
            self.assertEqual(l5_policy["claim_level"], "L5")
            self.assertIn("provenance/watermark verified", l5_policy["limitations"])
            self.assertIn("official verifier", l5_policy["recommended_wording"])
            self.assertIn("claim_level", l5_policy)
            self.assertIn("evidence_basis", l5_policy)
            self.assertIn("limitations", l5_policy)
            self.assertIn("recommended_wording", l5_policy)

    def test_claim_strength_gates_detection_claims_and_language(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "sample.png",
                                "result": {
                                    "score": 88,
                                    "ai_score": 88,
                                    "content_class": "ai_generated",
                                    "source_guess": {"label": "출처 단서 없음", "confidence": "unknown"},
                                },
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            no_eval = build_claim_policy_report(scan_path=scan_path)
            self.assertEqual(no_eval["claim_strength"]["level"], "L2")
            self.assertIn("missing_heldout_eval_artifact", no_eval["claim_strength"]["blockers"])

            def write_eval(name: str, *, samples: int, tp: int, fp: int, tn: int, fn: int, auroc: float, ap: float, threshold_source: str = "holdout_calibration") -> Path:
                path = root / name
                path.write_text(
                    json.dumps(
                        {
                            "threshold": 52,
                            "threshold_source": threshold_source,
                            "split_filter": ["test"] if threshold_source == "holdout_calibration" else [],
                            "manifest_path": str(root / "manifest.json"),
                            "metrics": {
                                "samples": samples,
                                "true_positive": tp,
                                "false_positive": fp,
                                "true_negative": tn,
                                "false_negative": fn,
                                "recall": tp / max(1, tp + fn),
                                "false_positive_rate": fp / max(1, fp + tn),
                                "auroc": auroc,
                                "average_precision": ap,
                            },
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                return path

            resub = write_eval("resub.json", samples=100, tp=45, fp=5, tn=45, fn=5, auroc=0.9, ap=0.9, threshold_source="auto_calibration")
            resub_policy = build_claim_policy_report(scan_path=scan_path, eval_path=resub)
            self.assertEqual(resub_policy["claim_strength"]["level"], "L2")
            self.assertIn("eval_is_resubstitution_or_missing_non_overlap", resub_policy["claim_strength"]["blockers"])

            low_sample = write_eval("low-sample.json", samples=99, tp=44, fp=5, tn=45, fn=5, auroc=0.9, ap=0.9)
            low_sample_policy = build_claim_policy_report(scan_path=scan_path, eval_path=low_sample)
            self.assertEqual(low_sample_policy["claim_strength"]["level"], "L2")
            self.assertIn("sample_count_below_100", low_sample_policy["claim_strength"]["blockers"])

            high_fpr = write_eval("high-fpr.json", samples=100, tp=50, fp=6, tn=44, fn=0, auroc=0.9, ap=0.9)
            high_fpr_policy = build_claim_policy_report(scan_path=scan_path, eval_path=high_fpr)
            self.assertEqual(high_fpr_policy["claim_strength"]["level"], "L2")
            self.assertIn("false_positive_rate_above_0.10", high_fpr_policy["claim_strength"]["blockers"])

            valid = write_eval("valid-l3.json", samples=100, tp=45, fp=5, tn=45, fn=5, auroc=0.8, ap=0.8)
            valid_eval_only_policy = build_claim_policy_report(scan_path=scan_path, eval_path=valid)
            self.assertEqual(valid_eval_only_policy["claim_strength"]["level"], "L2")
            self.assertIn("missing_holdout_report_contract", valid_eval_only_policy["claim_strength"]["blockers"])

            def write_holdout(name: str, *, samples: int, tp: int, fp: int, tn: int, fn: int, auroc: float, ap: float, robustness: dict[str, object] | None = None) -> Path:
                path = root / name
                test_evaluation = {
                    "threshold": 52,
                    "threshold_source": "holdout_calibration",
                    "metrics": {
                        "samples": samples,
                        "true_positive": tp,
                        "false_positive": fp,
                        "true_negative": tn,
                        "false_negative": fn,
                        "recall": tp / max(1, tp + fn),
                        "false_positive_rate": fp / max(1, fp + tn),
                        "auroc": auroc,
                        "average_precision": ap,
                    },
                }
                if robustness is not None:
                    test_evaluation["robustness"] = robustness
                path.write_text(
                    json.dumps(
                        {
                            "version": "holdout-calibration-report-v1",
                            "root": str(root),
                            "manifest_path": str(root / "manifest.json"),
                            "calibration_split": ["val"],
                            "test_split": ["test"],
                            "test_evaluation": test_evaluation,
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                return path

            valid_holdout = write_holdout("valid-holdout.json", samples=200, tp=90, fp=10, tn=90, fn=10, auroc=0.8, ap=0.8)
            valid_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=valid_holdout)
            self.assertEqual(valid_policy["claim_strength"]["level"], "L3")
            self.assertNotEqual(valid_policy["claim_strength"]["level"], "L5")

            invalid_holdout = root / "invalid-holdout.json"
            invalid_payload = json.loads(valid_holdout.read_text(encoding="utf-8"))
            invalid_payload["version"] = "not-a-holdout-contract"
            invalid_holdout.write_text(json.dumps(invalid_payload, ensure_ascii=False), encoding="utf-8")
            invalid_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=invalid_holdout)
            self.assertEqual(invalid_policy["claim_strength"]["level"], "L2")
            self.assertIn("missing_holdout_report_contract", invalid_policy["claim_strength"]["blockers"])

            robust_metrics: dict[str, object] = {
                "jpeg_q75": {"samples": 40, "false_positive_rate": 0.05, "recall": 0.8, "auroc": 0.86, "average_precision": 0.86},
                "resize_512": {"samples": 40, "false_positive_rate": 0.04, "recall": 0.75, "auroc": 0.88, "average_precision": 0.87},
            }
            l4_sized_holdout = write_holdout("l4-sized-holdout.json", samples=1000, tp=500, fp=0, tn=500, fn=0, auroc=0.9, ap=0.9, robustness=robust_metrics)
            fake_robustness_holdout = write_holdout("fake-robustness-holdout.json", samples=1000, tp=500, fp=0, tn=500, fn=0, auroc=0.9, ap=0.9, robustness={"status": "passed"})
            fake_robustness_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=fake_robustness_holdout)
            self.assertEqual(fake_robustness_policy["claim_strength"]["level"], "L3")
            self.assertIn("strong_source_attribution_lane_missing", fake_robustness_policy["claim_strength"]["blockers"])
            self.assertIn("robustness_eval_missing_or_not_passed", fake_robustness_policy["claim_strength"]["blockers"])
            source_eval = root / "source-eval.json"
            source_eval.write_text(
                json.dumps(
                    {
                        "samples": 20,
                        "evaluation_scope": {"resubstitution": False},
                        "metrics": {
                            "top1_accuracy": 0.8,
                            "classified_rate": 0.8,
                            "open_set_false_attribution_rate": 0.0,
                            "source_expected_calibration_error": 0.05,
                        },
                        "open_set_gate": {"passed": True, "blockers": []},
                        "heldout_claim_gate": {
                            "source_attribution_allowed": True,
                            "max_allowed_claim": "source_attribution",
                            "blockers": [],
                            "robustness_transform_report": {"available": True, "passed": True, "blockers": []},
                        },
                        "source_claim_policy": {"allowed": True, "blockers": []},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            missing_model_card_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=l4_sized_holdout, source_eval_path=source_eval)
            self.assertEqual(missing_model_card_policy["claim_strength"]["level"], "L3")
            self.assertIn("strong_independent_lanes_below_2", missing_model_card_policy["claim_strength"]["blockers"])

            model_card = root / "model-card.json"
            model_card.write_text(json.dumps({"model": {"ready": True}, "claims": {"allowed": ["source_attribution"], "forbidden": []}}, ensure_ascii=False), encoding="utf-8")
            no_robustness_holdout = write_holdout("no-robustness-holdout.json", samples=1000, tp=500, fp=0, tn=500, fn=0, auroc=0.9, ap=0.9)
            no_robustness_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=no_robustness_holdout, source_eval_path=source_eval, model_card_path=model_card)
            self.assertEqual(no_robustness_policy["claim_strength"]["level"], "L3")
            self.assertIn("robustness_eval_missing_or_not_passed", no_robustness_policy["claim_strength"]["blockers"])

            l4_policy = build_claim_policy_report(scan_path=scan_path, holdout_report_path=l4_sized_holdout, source_eval_path=source_eval, model_card_path=model_card)
            self.assertEqual(l4_policy["claim_strength"]["level"], "L3")
            self.assertIn("strong_source_attribution_lane_missing", l4_policy["claim_strength"]["blockers"])
            self.assertTrue(all("provenance" not in phrase.lower() for phrase in l4_policy["claim_strength"]["allowed_phrases"]))
            self.assertFalse(has_affirmative_certainty_language("이 보고서는 로컬 triage 결과이며 법적 확정 판정이 아닙니다."))
            self.assertTrue(has_affirmative_certainty_language("증거상 조작이 확정입니다."))

    def test_reproducibility_package_records_hashes_and_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text('{"records":[]}\n', encoding="utf-8")
            result = root / "scan.json"
            result.write_text('{"summary":{"total":0},"items":[]}\n', encoding="utf-8")
            report = build_reproducibility_package(
                command="python -m deepfake_lens scan samples --json-out scan.json",
                inputs=[manifest],
                artifacts=[result],
                run_id="test-run",
                cwd=Path.cwd(),
            )
            self.assertEqual(report["version"], "deepfake-lens-reproducibility-package-v1")
            self.assertEqual(report["run_id"], "test-run")
            self.assertTrue(report["inputs"][0]["sha256"])
            self.assertTrue(report["artifacts"][0]["sha256"])
            self.assertTrue(report["hashes"]["config_hash"])
            self.assertIn("python_version", report["environment"])
            self.assertIn("available", report["git"])

            out = root / "repro.json"
            md = root / "repro.md"
            payload = write_reproducibility_package(
                out,
                command="python -m deepfake_lens scan samples --json-out scan.json",
                inputs=[manifest],
                artifacts=[result],
                run_id="test-run",
                cwd=Path.cwd(),
            )
            write_reproducibility_markdown(md, payload)
            self.assertIn("deepfake-lens-reproducibility-package-v1", out.read_text(encoding="utf-8"))
            self.assertIn("Config hash", md.read_text(encoding="utf-8"))

            cli_out = root / "repro-cli.json"
            cli_run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "repro-package",
                    "--command",
                    "python -m deepfake_lens scan samples --json-out scan.json",
                    "--input",
                    str(manifest),
                    "--artifact",
                    str(result),
                    "--run-id",
                    "cli-test-run",
                    "--out",
                    str(cli_out),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(cli_run.returncode, 0, cli_run.stderr)
            self.assertIn("cli-test-run", cli_out.read_text(encoding="utf-8"))

    def test_source_attribution_train_eval_split_and_holdout_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            patterns = {
                ("ai", "flux"): lambda x, y: (245, 245, 245) if (x // 4 + y // 4) % 2 == 0 else (18, 20, 24),
                ("ai", "ideogram"): lambda x, y: (20, 210, 120) if (x // 6) % 2 == 0 else (30, 40, 210),
                ("real", "camera"): lambda x, y: (90 + (x % 25), 95 + (y % 19), 105 + ((x + y) % 17)),
            }
            for split in ("train", "test"):
                for (label, source), pattern in patterns.items():
                    folder = root / split / label / source
                    folder.mkdir(parents=True)
                    for index in range(2 if split == "train" else 1):
                        _write_rgb_png(folder / f"{source}-{split}-{index}.png", 64, 64, pattern)

            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            manifest_payload = json.loads(manifest.read_text(encoding="utf-8"))
            holdout_manifest = root / "holdout.json"
            holdout_manifest.write_text(
                json.dumps(
                    {
                        "version": manifest_payload["version"],
                        "summary": {"root": str(root)},
                        "records": [row for row in manifest_payload["records"] if row.get("split") == "test"],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            model_path = root / "split-source-model.json"
            profile = write_source_attribution_model(root, model_path, manifest_path=manifest, split="train")
            self.assertEqual(profile["training_scope"]["split_filter"], ["train"])
            self.assertEqual(profile["training_scope"]["records"], 6)
            self.assertTrue(profile["ready"])

            split_eval = evaluate_source_attribution_model(root, model_path, manifest_path=manifest, split="test")
            self.assertEqual(split_eval["samples"], 3)
            self.assertEqual(split_eval["evaluation_scope"]["training_split_filter"], ["train"])
            self.assertEqual(split_eval["evaluation_scope"]["evaluation_split_filter"], ["test"])
            self.assertFalse(split_eval["evaluation_scope"]["resubstitution"])
            self.assertEqual(split_eval["evaluation_scope"]["overfit_indicator"]["risk"], "low")

            holdout_eval = evaluate_source_attribution_model(root, model_path, holdout_manifest_path=holdout_manifest)
            self.assertEqual(holdout_eval["samples"], 3)
            self.assertTrue(holdout_eval["evaluation_scope"]["holdout"])
            self.assertFalse(holdout_eval["evaluation_scope"]["resubstitution"])

            for (label, source), pattern in patterns.items():
                variant_dir = root / "jpeg_q75" / "test" / label / source
                variant_dir.mkdir(parents=True)
                _write_rgb_png(variant_dir / f"{source}-jpeg.png", 64, 64, pattern)
            robustness_plan = build_source_robustness_plan(root, split="test")
            self.assertEqual(robustness_plan["version"], "source-attribution-robustness-plan-v1")
            self.assertIn("jpeg_q75", robustness_plan["transforms"])
            robustness_eval = evaluate_source_robustness_model(root, model_path, split="test")
            self.assertIn("jpeg_q75", robustness_eval["source_robustness"])
            self.assertEqual(robustness_eval["source_robustness"]["jpeg_q75"]["samples"], 3)
            robustness_plan_path = root / "source-robustness-plan.json"
            write_source_robustness_plan(robustness_plan_path, root, split="test")
            self.assertIn("source-attribution-robustness-plan-v1", robustness_plan_path.read_text(encoding="utf-8"))

            cli_model = root / "cli-split-source-model.json"
            train_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "source-train",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--split",
                    "train",
                    "--out",
                    str(cli_model),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(train_cli.returncode, 0, train_cli.stderr)
            self.assertEqual(json.loads(train_cli.stdout)["training_scope"]["split_filter"], ["train"])

            eval_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "source-eval",
                    str(root),
                    "--holdout-manifest",
                    str(holdout_manifest),
                    "--model",
                    str(cli_model),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(eval_cli.returncode, 0, eval_cli.stderr)
            self.assertTrue(json.loads(eval_cli.stdout)["evaluation_scope"]["holdout"])

            robust_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "source-robustness",
                    str(root),
                    "--split",
                    "test",
                    "--model",
                    str(cli_model),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(robust_cli.returncode, 0, robust_cli.stderr)
            self.assertIn("jpeg_q75", json.loads(robust_cli.stdout)["evaluation"]["source_robustness"])

    def test_png_text_and_compressed_chunks_extract(self) -> None:
        compressed = zlib.compress(b"Steps: 20, Sampler: Euler, CFG scale: 7, Seed: 42")
        data = _png(
            _chunk(b"tEXt", b"workflow\x00{\"class_type\":\"KSampler\"}"),
            _chunk(b"zTXt", b"parameters\x00\x00" + compressed),
        )

        metadata = read_png_metadata(data)

        self.assertIn("KSampler", metadata["png.workflow"])
        self.assertIn("Sampler", metadata["png.parameters"])

    def test_png_compressed_chunks_are_bounded(self) -> None:
        compressed = zlib.compress(b"x" * (2 * 1024 * 1024 + 1))
        data = _png(_chunk(b"zTXt", b"parameters\x00\x00" + compressed))

        metadata = read_png_metadata(data)

        self.assertNotIn("png.parameters", metadata)

    def test_scan_and_report_commands_stay_local_first_under_network_blocker(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")
        docs = Path("docs/deepfake-lens-cli.md").read_text(encoding="utf-8")
        attempts: list[tuple[str, int]] = []
        real_connect = socket.socket.connect

        def blocked_connect(sock: socket.socket, address: tuple[str, int] | str) -> None:
            if isinstance(address, tuple):
                host = address[0]
                port = int(address[1])
                if host not in {"127.0.0.1", "::1", "localhost"}:
                    attempts.append((host, port))
                    raise AssertionError(f"blocked non-loopback connect to {host}:{port}")
            return real_connect(sock, address)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_json = root / "scan.json"
            report_json = root / "case.json"
            stdout = io.StringIO()

            with patch("socket.socket.connect", new=blocked_connect), contextlib.redirect_stdout(stdout):
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                    with self.assertRaises(AssertionError):
                        probe.connect(("203.0.113.10", 443))
                attempts.clear()

                scan_code = cli_main(["scan", str(fixture), "--recursive", "--pixel", "off", "--json-out", str(scan_json), "--format", "json"])
                report_code = cli_main(["report", str(fixture), "--artifact-root", str(root / "case-artifacts"), "--out", str(report_json), "--pixel", "off"])

            self.assertEqual(scan_code, 0)
            self.assertEqual(report_code, 0)
            self.assertEqual(attempts, [])
            scan_payload = json.loads(scan_json.read_text(encoding="utf-8"))
            self.assertGreater(scan_payload["summary"]["total"], 0)
            self.assertEqual(scan_payload["summary"]["total"], len(scan_payload["items"]))
            self.assertEqual(
                json.loads(report_json.read_text(encoding="utf-8"))["version"],
                "deepfake-lens-case-report-v1",
            )
            self.assertTrue(
                "local-first scan/report/benchmark/web review do not upload media" in docs
                or ("local-first" in docs and "local review" in docs.lower() and "no hidden upload" in docs.lower()),
            )
            self.assertIn("network is limited to explicitly named fetch/install/update commands", docs)
            self.assertIn("shareable packages exclude original media by default", docs)

    def test_scan_directory_emits_json(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")

        def blocked_connect(sock: socket.socket, address: tuple[str, int] | str) -> None:
            raise AssertionError(f"network attempted during local scan: {address}")

        with patch("socket.socket.connect", new=blocked_connect):
            summary, items = scan_directory(fixture, recursive=True, pixel_mode="off")
            payload = json.loads(scan_to_json_text(summary, items))

        self.assertGreater(payload["summary"]["total"], 0)
        self.assertEqual(payload["summary"]["total"], len(payload["items"]))
        self.assertTrue(all("path" in item for item in payload["items"]))

    def test_local_scan_does_not_attempt_outbound_network(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")

        with _blocked_outbound_network_attempts() as attempts:
            summary, items = scan_directory(fixture, recursive=True, pixel_mode="off")

        payload = json.loads(scan_to_json_text(summary, items))
        paths = {str(item["path"]) for item in payload["items"]}
        kinds = {str(item["kind"]) for item in payload["items"]}
        self.assertEqual(attempts, [])
        self.assertGreater(payload["summary"]["total"], 0)
        self.assertEqual(payload["summary"]["total"], len(payload["items"]))
        self.assertIn("train/real/camera/sample-real.png", paths)
        self.assertIn("image", kinds)

    def test_missing_scan_path_returns_error_without_external_socket_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing-input"
            stderr = io.StringIO()

            with _blocked_external_socket_attempts() as attempts, contextlib.redirect_stderr(stderr):
                code = cli_main(["scan", str(missing), "--format", "json"])

        self.assertEqual(code, 2)
        self.assertEqual(attempts, [])
        self.assertIn("error:", stderr.getvalue())

    def test_corrupt_png_scan_returns_local_structured_item_without_external_socket_attempts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corrupt = root / "corrupt.png"
            corrupt.write_bytes(b"\x89PNG\r\n\x1a\nbroken")

            with _blocked_external_socket_attempts() as attempts:
                summary, items = scan_directory(root, pixel_mode="off")

        self.assertEqual(attempts, [])
        self.assertEqual(summary.total, 1)
        self.assertEqual(items[0].path, "corrupt.png")
        self.assertEqual(items[0].kind, "image")

    def test_case_report_evidence_package_excludes_source_media_by_default(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")

        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "case-artifacts"

            with _blocked_outbound_network_attempts() as attempts:
                payload = build_case_report(fixture, artifact_root=artifact_root, pixel_mode="off", threshold=50)

            self.assertEqual(attempts, [])
            self.assertEqual(payload["target"]["sha256"], build_path_fingerprint(fixture)["sha256"])
            self.assertEqual(payload["source_media_policy"]["mode"], "hashes_only")
            self.assertEqual(payload["source_media_policy"]["copied_originals"], [])
            self.assertFalse((artifact_root / "original-media").exists())
            self.assertTrue(Path(payload["reproducibility"]["path"]).is_file())

    def test_scan_directory_sorts_candidates_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_png_with_text(
                root / "ai.png",
                "parameters",
                "prompt\nNegative prompt: blur\nSteps: 10, Sampler: Euler, CFG scale: 5, Seed: 9",
            )
            (root / "note.txt").write_text("오늘은 친구와 점심을 먹었다.", encoding="utf-8")
            (root / "movie.mp4").write_bytes(b"not supported")

            summary, items = scan_directory(root)

            self.assertEqual(summary.high, 1)
            self.assertEqual(items[0].name, "ai.png")
            video_item = next(item for item in items if item.name == "movie.mp4")
            self.assertEqual(video_item.kind, "video")
            self.assertEqual(video_item.status, "analyzed")

    def test_png_pixel_experts_flag_repeating_texture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "checker.png"
            _write_rgb_png(path, 64, 64, lambda x, y: (255, 255, 255) if (x // 4 + y // 4) % 2 == 0 else (0, 0, 0))

            result = analyze_image_pixels(path, mode="deep")

            self.assertTrue(result.available)
            self.assertGreaterEqual(result.score, 45)
            self.assertTrue(any(expert.family == "spectral" for expert in result.experts))

    def test_non_png_pixel_analysis_can_fallback_to_ffmpeg_without_pillow(self) -> None:
        try:
            subprocess.run(["ffmpeg", "-version"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            self.skipTest("ffmpeg is not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.jpg"
            payload = bytearray()
            for y in range(16):
                for x in range(16):
                    value = 255 if (x + y) % 2 == 0 else 0
                    payload.extend((value, 32, 255 - value))
            path.write_bytes(b"P6\n16 16\n255\n" + bytes(payload))

            import builtins

            real_import = builtins.__import__

            def fake_import(
                name: str,
                globals_: dict[str, object] | None = None,
                locals_: dict[str, object] | None = None,
                fromlist: tuple[str, ...] = (),
                level: int = 0,
            ) -> ModuleType:
                if name == "PIL" or name.startswith("PIL."):
                    raise ImportError("forced missing Pillow")
                return real_import(name, globals_, locals_, fromlist, level)

            with patch("builtins.__import__", side_effect=fake_import):
                result = analyze_image_pixels(path, mode="fast")

            self.assertTrue(result.available)
            self.assertTrue(any("ffmpeg" in limitation for limitation in result.limitations))

    def test_analyze_file_merges_pixel_signal_and_heatmap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "tile.png"
            heatmap_dir = root / "heatmaps"
            _write_rgb_png(path, 64, 64, lambda x, y: (220, 220, 220) if (x // 8 + y // 8) % 2 == 0 else (30, 30, 30))

            item = analyze_file(path, root=root, pixel_mode="deep", heatmaps=True, heatmap_dir=heatmap_dir)

            assert item.result is not None
            assert item.result.pixel_analysis is not None
            self.assertTrue(item.result.pixel_analysis.available)
            self.assertTrue(item.result.pixel_analysis.heatmap_path)
            heatmap_path = item.result.pixel_analysis.heatmap_path
            assert heatmap_path is not None
            self.assertTrue(Path(heatmap_path).exists())
            self.assertEqual(item.result.band, RiskBand.HIGH)
            self.assertGreaterEqual(item.result.score, 67)
            self.assertTrue(any(signal.title.startswith("픽셀") for signal in item.result.signals))

            cache = root / "scan-cache.json"
            scan_directory(root, pixel_mode="deep", heatmaps=True, heatmap_dir=heatmap_dir, cache_path=cache)
            second_summary, second_items = scan_directory(root, pixel_mode="deep", heatmaps=True, heatmap_dir=heatmap_dir, cache_path=cache)
            cached_item = next(cached for cached in second_items if cached.name == "tile.png")
            self.assertEqual(second_summary.cached, 1)
            assert cached_item.result is not None
            assert cached_item.result.pixel_analysis is not None
            self.assertTrue(cached_item.result.pixel_analysis.tile_map)
            self.assertTrue(cached_item.result.pixel_analysis.heatmap_path)

    def test_deep_pixel_analysis_exposes_all_recent_research_layers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tile.png"
            _write_rgb_png(path, 64, 64, lambda x, y: (245, 245, 245) if (x // 8 + y // 8) % 2 == 0 else (15, 15, 15))
            path.with_suffix(path.suffix + ".ivy.json").write_text(json.dumps({"score": 0.81, "explanation": "synthetic texture"}), encoding="utf-8")

            result = analyze_image_pixels(path, mode="deep")

            self.assertTrue(result.available)
            expert_names = {expert.name for expert in result.experts}
            self.assertIn("difference_in_difference_reconstruction", expert_names)
            self.assertIn("spark_il_spectral_retrieval", expert_names)
            self.assertIn("low_correlation_fractal_signal", expert_names)
            self.assertIn("alpha_blending_compositing", expert_names)
            self.assertIn("safe_pixel_localization", expert_names)
            self.assertIn("vrag_dfd_local_retrieval", expert_names)
            self.assertIn("fuzzy_decision_tree_fusion", expert_names)
            self.assertIn("ivy_xdetector_adapter", expert_names)
            self.assertEqual(result.fusion, "fuzzy_decision_tree_v0")
            self.assertTrue(any("reveal_evidence_chain" in item for item in result.implemented_references))
            self.assertTrue(any("agentfox_explainable_summary" in item for item in result.implemented_references))
            self.assertTrue(any("Ivy-xDetector" in expert.detail for expert in result.experts if expert.available))
            self.assertTrue(result.evidence_chain)

            summary, _ = scan_directory(Path(tmp), pixel_mode="deep")
            self.assertEqual(summary.total, 1)

    def test_dataset_eval_calibrate_train_cache_and_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "train" / "ai" / "stable-diffusion"
            real_dir = root / "train" / "real" / "camera"
            ai_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            _write_rgb_png(ai_dir / "ai.png", 64, 64, lambda x, y: (245, 245, 245) if (x // 8 + y // 8) % 2 == 0 else (15, 15, 15))
            _write_rgb_png(ai_dir / "ai.mask.png", 64, 64, lambda x, y: (255, 255, 255) if x < 40 and y < 40 else (0, 0, 0))
            _write_rgb_png(real_dir / "real.png", 64, 64, lambda x, y: (120 + (x % 5), 118 + (y % 7), 122))
            (ai_dir / "ai.png.model.json").write_text(json.dumps({"score": 0.9}), encoding="utf-8")

            summary, _records = discover_dataset(root)
            self.assertEqual(summary.total, 2)
            self.assertEqual(summary.positive, 1)
            self.assertEqual(summary.negative, 1)

            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            self.assertTrue(manifest.exists())
            manifest_payload = json.loads(manifest.read_text(encoding="utf-8"))
            self.assertEqual(manifest_payload["version"], "deepfake-lens-dataset-manifest-v3")
            self.assertIn("generator", manifest_payload["records"][0])
            ai_record = next(row for row in manifest_payload["records"] if row["label"] == "ai")
            real_record = next(row for row in manifest_payload["records"] if row["label"] == "real")
            self.assertEqual(ai_record["source_label"], "stable-diffusion-a1111")
            self.assertEqual(real_record["source_label"], "real-camera")

            evaluation = evaluate_dataset(root, pixel_mode="deep", localization=True, heatmap_dir=root / "eval-heatmaps")
            self.assertEqual(evaluation["metrics"]["samples"], 2)
            self.assertIn("accuracy", evaluation["metrics"])
            self.assertIn("claim_strength", evaluation)
            self.assertEqual(evaluation["claim_strength"]["level"], "L2")
            self.assertIn("stable-diffusion-a1111", evaluation["source_attribution"]["source_label_counts"])
            self.assertIn("real-camera", evaluation["per_source_label"])
            self.assertIn("false_positives", evaluation["case_summary"])
            self.assertIn("mean_iou", evaluation["localization"])
            eval_html = root / "eval.html"
            case_html = root / "cases.html"
            overlay_html = root / "overlay.html"
            review_jsonl = root / "case-review.jsonl"
            localization_json = root / "localization.json"
            write_eval_html_report(eval_html, evaluation, redact_paths=True)
            write_case_review_html(case_html, evaluation, redact_paths=True)
            write_heatmap_overlay_html(overlay_html, evaluation, redact_paths=True)
            write_case_review_jsonl(review_jsonl, evaluation)
            localization_report = build_localization_benchmark(evaluation)
            write_localization_benchmark(localization_json, evaluation)
            patch_manifest = build_patch_manifest(evaluation, min_tile_score=0, top_k_per_image=2)
            self.assertEqual(patch_manifest["version"], "localization-patch-manifest-v1")
            self.assertGreater(patch_manifest["summary"]["patches"], 0)
            patch_json = root / "patches.json"
            patch_html = root / "patches.html"
            write_patch_manifest(patch_json, evaluation, min_tile_score=0, top_k_per_image=2)
            write_patch_manifest_html(patch_html, patch_manifest, redact_paths=True)
            self.assertIn("localization-patch-manifest-v1", patch_json.read_text(encoding="utf-8"))
            self.assertIn("Deepfake Lens Patch Manifest", patch_html.read_text(encoding="utf-8"))
            self.assertIn("Deepfake Lens Benchmark", eval_html.read_text(encoding="utf-8"))
            self.assertIn("Deepfake Lens Case Review", case_html.read_text(encoding="utf-8"))
            self.assertIn("Heatmap Overlay Review", overlay_html.read_text(encoding="utf-8"))
            self.assertEqual(localization_report["version"], "localization-benchmark-v1")
            self.assertIn("localization-benchmark-v1", localization_json.read_text(encoding="utf-8"))

            manual_review = root / "manual-review.jsonl"
            manual_review.write_text(
                json.dumps(
                    {
                        "case": "false_positive",
                        "status": "label issue",
                        "path": str(ai_dir / "ai.png"),
                        "label": "real",
                        "predicted": "ai",
                        "score": 91,
                        "source": "flux",
                        "note": "metadata confirms generated image",
                    },
                    ensure_ascii=False,
                )
                + "\n"
                + json.dumps(
                    {
                        "case": "false_negative",
                        "status": "model miss",
                        "path": str(ai_dir / "ai.png"),
                        "label": "ai",
                        "predicted": "real",
                        "score": 21,
                        "source": "flux",
                    },
                    ensure_ascii=False,
                )
                + "\n"
                + json.dumps(
                    {
                        "case": "false_positive",
                        "status": "data leakage",
                        "path": str(real_dir / "real.png"),
                        "label": "real",
                        "predicted": "ai",
                        "score": 80,
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            feedback = build_review_feedback(manual_review, root=root)
            self.assertEqual(feedback["version"], "review-feedback-v1")
            self.assertEqual(feedback["summary"]["training_rows"], 2)
            self.assertEqual(feedback["summary"]["label_corrections"], 1)
            self.assertEqual(feedback["summary"]["excluded"], 1)
            feedback_json = root / "review-feedback.json"
            review_csv = root / "review-feedback.csv"
            review_html = root / "review-feedback.html"
            write_review_feedback(feedback_json, feedback)
            write_review_csv(review_csv, feedback)
            write_review_html(review_html, feedback, redact_paths=True)
            review_manifest = build_review_manifest(manual_review, root=root)
            review_manifest_path = root / "review-manifest.json"
            write_review_manifest(review_manifest_path, review_manifest)
            self.assertEqual(review_manifest["records"][0]["label"], "ai")
            self.assertEqual(review_manifest["summary"]["total"], 2)
            review_summary, review_records = load_dataset_manifest(review_manifest_path)
            self.assertEqual(review_summary.total, 2)
            self.assertEqual(len(review_records), 2)
            reviewed_eval = evaluate_dataset(root, pixel_mode="off", manifest_path=review_manifest_path)
            self.assertEqual(reviewed_eval["manifest_path"], str(review_manifest_path))
            self.assertEqual(reviewed_eval["dataset"]["total"], 2)
            reviewed_calibration = calibrate_dataset(root, pixel_mode="off", manifest_path=review_manifest_path)
            self.assertEqual(reviewed_calibration["metrics"]["samples"], 2)
            self.assertEqual(reviewed_calibration["manifest_path"], str(review_manifest_path))
            reviewed_report = build_calibration_report(root, pixel_mode="off", manifest_path=review_manifest_path)
            self.assertEqual(reviewed_report["manifest_path"], str(review_manifest_path))
            reviewed_model = train_portable_baseline(root, pixel_mode="off", manifest_path=review_manifest_path)
            self.assertEqual(reviewed_model["type"], "deepfake-lens-portable-threshold-v1")
            self.assertEqual(reviewed_model["manifest_path"], str(review_manifest_path))
            reviewed_fusion = calibrate_fusion_profile(root, pixel_mode="off", manifest_path=review_manifest_path)
            self.assertEqual(reviewed_fusion["manifest_path"], str(review_manifest_path))
            self.assertIn("component_coverage", reviewed_fusion)
            self.assertIn("Deepfake Lens Review Feedback", review_html.read_text(encoding="utf-8"))

            calibration = calibrate_dataset(root, pixel_mode="deep")
            self.assertIn("threshold", calibration)

            model = train_portable_baseline(root, pixel_mode="deep")
            self.assertEqual(model["type"], "deepfake-lens-portable-threshold-v1")

            cache = root / "scan-cache.json"
            progress = root / "progress.jsonl"
            scan_root = root / "train"
            first_summary, items = scan_directory(scan_root, recursive=True, pixel_mode="deep", cache_path=cache, workers=2, progress_path=progress)
            second_summary, cached_items = scan_directory(scan_root, recursive=True, pixel_mode="deep", cache_path=cache, workers=2)
            self.assertEqual(first_summary.total, 3)
            self.assertEqual(second_summary.cached, 3)
            self.assertEqual(len(cached_items), 3)
            self.assertIn('"event": "finish"', progress.read_text(encoding="utf-8"))
            job_manifest = build_scan_job_manifest(scan_root, cache_path=cache, progress_path=progress, output_path=root / "scan.json", status="complete")
            manifest_path = root / "job.json"
            write_scan_job_manifest(manifest_path, job_manifest)
            loaded_job = load_scan_job_manifest(manifest_path)
            self.assertEqual(loaded_job["version"], "scan-job-manifest-v1")
            append_progress(progress, "manual", note="review")
            self.assertIn('"event": "manual"', progress.read_text(encoding="utf-8"))

            html = root / "report.html"
            pdf = root / "report.pdf"
            heatmap_items = scan_directory(scan_root, recursive=True, pixel_mode="deep", heatmaps=True, heatmap_dir=root / "heatmaps")[1]
            write_html_report(html, second_summary, heatmap_items, redact_paths=True)
            write_pdf_report(pdf, second_summary, items, redact_paths=True)
            self.assertIn("Deepfake Lens Report", html.read_text(encoding="utf-8"))
            self.assertIn("data:image/png;base64", html.read_text(encoding="utf-8"))
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))

            model_profile = root / "external-model.json"
            model_profile.write_text(json.dumps({"type": "score-sidecar-v1", "name": "external fixture"}), encoding="utf-8")
            item = analyze_file(ai_dir / "ai.png", root=root, pixel_mode="off", model_path=model_profile)
            assert item.result is not None
            assert item.result.model_analysis is not None
            self.assertTrue(item.result.model_analysis.available)

            fusion_payload = calibrate_fusion_profile(root, pixel_mode="deep", model_path=model_profile, optimize_weights=True)
            self.assertIn("nonzero_counts", fusion_payload["component_coverage"])
            profile_payload = fusion_payload["profile"]
            fusion_profile = FusionProfile(
                version=str(profile_payload["version"]),
                weights={str(key): float(value) for key, value in dict(profile_payload["weights"]).items()},
                threshold=int(profile_payload["threshold"]),
                unknown_below=int(profile_payload["unknown_below"]),
            )
            fusion_path = root / "fusion-profile.json"
            write_fusion_profile(fusion_path, fusion_profile)
            loaded_fusion = load_fusion_profile(fusion_path)
            assert loaded_fusion is not None
            fused_eval = evaluate_dataset(root, pixel_mode="deep", model_path=model_profile, fusion_profile=loaded_fusion, localization=True, heatmap_dir=root / "fused-heatmaps")
            self.assertEqual(fused_eval["threshold"], loaded_fusion.threshold)
            fused_items = apply_fusion_to_items(items, loaded_fusion)
            self.assertTrue(any(item.result and item.result.signals[0].title == "융합 점수" for item in fused_items))

            web_result = root / "web-result.json"
            web_cache = root / "web-cache.json"
            web_progress = root / "web-progress.jsonl"
            web_payload = _scan_payload(
                urlencode(
                    {
                        "folder": str(scan_root),
                        "recursive": "true",
                        "pixel": "deep",
                        "fusion_profile": str(fusion_path),
                        "save_path": str(web_result),
                        "cache": str(web_cache),
                        "progress_jsonl": str(web_progress),
                        "workers": "2",
                        "checkpoint_every": "1",
                    }
                ),
                default_folder=None,
            )
            self.assertIn("summary", web_payload)
            self.assertEqual(web_payload["summary"]["total"], 3)
            self.assertTrue(web_result.exists())
            self.assertTrue(web_cache.exists())
            self.assertIn('"event": "finish"', web_progress.read_text(encoding="utf-8"))
            reopened = _result_payload(urlencode({"path": str(web_result)}))
            self.assertEqual(reopened["summary"]["total"], 3)
            web_status = _status_payload(urlencode({"progress_jsonl": str(web_progress), "cache": str(web_cache), "scan_json": str(web_result)}))
            self.assertEqual(web_status["version"], "scan-status-v1")
            self.assertEqual(web_status["status"], "complete")
            web_plan = _plan_payload(
                urlencode({"folder": str(scan_root), "recursive": "true", "chunk_dir": str(root / "web-chunks"), "out": str(root / "web-plan.json"), "chunk_size": "2", "max_files": "3", "workers": "2"}),
                default_folder=None,
            )
            self.assertEqual(web_plan["version"], "large-scan-plan-v1")
            self.assertEqual(web_plan["chunk_count"], 2)
            chunk_scan = _scan_payload(urlencode({"folder": str(scan_root), "path_list": web_plan["chunks"][0]["path_list"], "pixel": "off", "max_files": "10"}), default_folder=None)
            self.assertLessEqual(chunk_scan["summary"]["total"], 2)
            web_merge = _merge_payload(urlencode({"reports": str(web_result), "out": str(root / "web-merged.json")}))
            self.assertEqual(web_merge["merge"]["source_report_count"], 1)
            self.assertTrue((root / "web-merged.json").exists())
            web_temporal = _temporal_payload(urlencode({"path": str(web_result), "out": str(root / "web-temporal.json")}))
            self.assertEqual(web_temporal["version"], "temporal-consistency-report-v1")
            self.assertTrue((root / "web-temporal.json").exists())
            compared = _compare_payload(urlencode({"folder": str(scan_root), "recursive": "true", "pixel": "off", "max_files": "2", "model_path": str(model_profile)}), default_folder=None)
            self.assertEqual(compared["version"], "web-model-compare-v1")
            self.assertIn("content_class", compared["comparisons"][0]["scores"][0])
            heatmap_path = next(
                str(row["heatmap_path"])
                for row in fused_eval["items"]
                if isinstance(row, dict) and row.get("heatmap_path")
            )
            heatmap_row = next(row for row in fused_eval["items"] if isinstance(row, dict) and row.get("heatmap_path"))
            self.assertTrue(heatmap_row["tile_map"])
            loc = score_heatmap_against_mask(heatmap_path, ai_dir / "ai.mask.png")
            self.assertTrue(loc["available"])

    def test_local_web_server_serves_index_and_scan_api(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        server = build_server("127.0.0.1", 0, default_folder=fixture_root, allow_lan=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
                html = response.read().decode("utf-8")
            self.assertIn("Deepfake Lens Local", html)

            with urlopen(f"http://127.0.0.1:{port}/api/schema", timeout=5) as response:
                schema = json.loads(response.read().decode("utf-8"))
            token = str(schema["session_token"])
            request = Request(
                f"http://127.0.0.1:{port}/api/scan",
                data=json.dumps({"recursive": True, "pixel": "off", "max_files": 2}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Deepfake-Lens-Token": token},
                method="POST",
            )
            with urlopen(request, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertIn("summary", payload)
            self.assertEqual(payload["folder"], str(fixture_root))
            self.assertLessEqual(payload["summary"]["total"], 2)
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()

    def test_local_web_server_allows_loopback_bind_by_default(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"
        for host in ("127.0.0.1", "localhost"):
            with self.subTest(host=host):
                server = build_server(host, 0, default_folder=fixture_root, allow_lan=False)
                try:
                    self.assertIn(server.server_address[0], {"127.0.0.1", "localhost"})
                finally:
                    server.server_close()

    def test_local_web_server_rejects_nonlocal_bind_without_lan_opt_in(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"

        with self.assertRaisesRegex(ValueError, "local_only_required"):
            build_server("0.0.0.0", 0, default_folder=fixture_root, allow_lan=False)

    def test_web_server_allows_supported_ipv4_loopback_hosts(self) -> None:
        for host in ("127.0.0.1", "localhost"):
            with self.subTest(host=host):
                validate_host(host, allow_lan=False)

    def test_web_server_rejects_unsupported_ipv6_loopback_host(self) -> None:
        with self.assertRaisesRegex(ValueError, "local_only_required"):
            validate_host("::1", allow_lan=False)

    def test_web_server_rejects_non_local_bind_by_default(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"

        for host in ("0.0.0.0", "example.com", ""):
            with self.subTest(host=host):
                with self.assertRaisesRegex(ValueError, "local_only_required"):
                    validate_host(host, allow_lan=False)
                with self.assertRaisesRegex(ValueError, "local_only_required"):
                    build_server(host, 0, default_folder=fixture_root, allow_lan=False)

    def test_web_server_rejects_nonlocal_host_without_lan_flag(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"

        for host in ("0.0.0.0", "example.com"):
            with self.subTest(host=host), self.assertRaisesRegex(ValueError, "local_only_required"):
                build_server(host, 0, default_folder=fixture_root, allow_lan=False)

    def test_local_web_host_guard_allows_loopback_baseline(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"

        for host in ("127.0.0.1", "localhost"):
            with self.subTest(host=host):
                server = build_server(host, 0, default_folder=fixture_root, allow_lan=False)
                try:
                    self.assertGreater(int(server.server_address[1]), 0)
                finally:
                    server.server_close()

    def test_non_local_web_host_binding_fails_closed_by_default(self) -> None:
        fixture_root = Path(__file__).resolve().parents[2] / "fixtures" / "deepfake-lens-sample"

        with self.assertRaisesRegex(ValueError, "local_only_required"):
            build_server("0.0.0.0", 0, default_folder=fixture_root, allow_lan=False)

    def test_scan_report_and_web_review_do_not_require_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "case" / "frame.png"
            source.parent.mkdir(parents=True)
            _write_rgb_png(source, 8, 8, lambda x, y: (10, 20, 30))
            scan_path = root / "scan.json"

            with contextlib.ExitStack() as stack:
                stack.enter_context(patch("socket.create_connection", side_effect=AssertionError("network socket blocked")))
                stack.enter_context(patch("socket.getaddrinfo", side_effect=AssertionError("network resolver blocked")))
                stack.enter_context(patch("urllib.request.urlopen", side_effect=AssertionError("network urlopen blocked")))

                scan_payload = _scan_payload(
                    urlencode({"folder": str(source.parent), "pixel": "off", "max_files": "2", "save_path": str(scan_path)}),
                    default_folder=None,
                )
                report_payload = build_case_report(source, artifact_root=root / "report-artifacts", pixel_mode="off", threshold=50)
                review_payload = _result_payload(urlencode({"path": str(scan_path)}))

            self.assertEqual(scan_payload["summary"]["total"], 1)
            self.assertEqual(report_payload["target"]["sha256"], file_sha256(source))
            self.assertEqual(review_payload["summary"]["total"], 1)

    def test_repro_package_excludes_source_media_by_default_and_requires_explicit_include(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "case" / "source-media.bin"
            source.parent.mkdir(parents=True)
            source_bytes = b"deepfake-lens-source-media-secret"
            source.write_bytes(source_bytes)

            default_payload = build_case_report(source.parent, artifact_root=root / "default-artifacts", pixel_mode="off", threshold=50)
            default_repro = (root / "default-artifacts" / "repro.json").read_bytes()
            self.assertEqual(default_payload["source_media_policy"]["include_original_media"], False)
            self.assertEqual(default_payload["source_media_policy"]["copied_originals"], [])
            self.assertNotIn(source_bytes, default_repro)
            self.assertFalse((root / "default-artifacts" / "original-media" / source.name).exists())

            included_payload = build_case_report(source.parent, artifact_root=root / "included-artifacts", pixel_mode="off", threshold=50, include_original_media=True)
            copied = root / "included-artifacts" / "original-media" / source.name
            self.assertEqual(included_payload["source_media_policy"]["include_original_media"], True)
            self.assertEqual(copied.read_bytes(), source_bytes)

    def test_public_dataset_folder_inference_handles_mirage_labels_and_jpeg_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Mirage-Test"
            real_dir = root / "Animal" / "0_real"
            sd_dir = root / "Animal" / "1_fake" / "sd3.5"
            flux_dir = root / "Human" / "1_fake" / "Flux_xhs_v2"
            real_dir.mkdir(parents=True)
            sd_dir.mkdir(parents=True)
            flux_dir.mkdir(parents=True)
            (root / "SOURCE.txt").write_text("public dataset source metadata", encoding="utf-8")
            (root / "README.md").write_text("dataset card metadata", encoding="utf-8")
            _write_minimal_jpeg(real_dir / "real.jpg", 101, 77)
            _write_minimal_jpeg(sd_dir / "sd.jpg", 320, 180)
            _write_minimal_jpeg(flux_dir / "flux.jpg", 512, 384)

            summary, records = discover_dataset(root)
            by_name = {Path(record.path).name: record for record in records}

            self.assertEqual(summary.total, 3)
            self.assertEqual(summary.positive, 2)
            self.assertEqual(summary.negative, 1)
            self.assertEqual(summary.unknown, 0)
            self.assertEqual(by_name["real.jpg"].label, "real")
            self.assertEqual(by_name["real.jpg"].source_label, "real-camera")
            self.assertEqual(by_name["real.jpg"].width, 101)
            self.assertEqual(by_name["sd.jpg"].label, "ai")
            self.assertEqual(by_name["sd.jpg"].source, "sd3.5")
            self.assertEqual(by_name["sd.jpg"].generator, "sd3.5")
            self.assertEqual(by_name["sd.jpg"].height, 180)
            self.assertEqual(by_name["flux.jpg"].label, "ai")
            self.assertEqual(by_name["flux.jpg"].generator, "Flux_xhs_v2")
            self.assertNotEqual(by_name["flux.jpg"].source_label, "unknown-generator")

    def test_public_manifest_import_presets_map_ntire_and_aigc_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image_dir = root / "test_images"
            image_dir.mkdir()
            _write_minimal_jpeg(image_dir / "real.jpg", 64, 48)
            _write_minimal_jpeg(image_dir / "flux.jpg", 128, 96)
            ntire_csv = root / "ntire-labels.csv"
            ntire_csv.write_text("image_name,label,model\nreal.jpg,0,camera\nflux.jpg,1,Flux_xhs_v2\n", encoding="utf-8")

            ntire_payload = import_manifest(ntire_csv, root=root, preset="ntire")
            ntire_records = ntire_payload["records"]

            self.assertEqual(ntire_payload["import"]["preset"], "ntire")
            self.assertEqual(ntire_records[0]["path"], "test_images/real.jpg")
            self.assertEqual(ntire_records[0]["label"], "real")
            self.assertEqual(ntire_records[1]["label"], "ai")
            self.assertEqual(ntire_records[1]["source"], "NTIRE-RobustAIGenDetection")
            self.assertEqual(ntire_records[1]["generator"], "Flux_xhs_v2")
            self.assertEqual(ntire_records[1]["width"], 128)

            numeric_json = root / "ntire-labels.json"
            numeric_json.write_text(
                json.dumps(
                    [
                        {"image_name": "real.jpg", "label": 0},
                        {"image_name": "flux.jpg", "label": 1, "model": "Flux_xhs_v2"},
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            numeric_payload = import_manifest(numeric_json, root=root, preset="ntire")
            self.assertEqual([row["label"] for row in numeric_payload["records"]], ["real", "ai"])

            aigc_dir = root / "AIGC-Detection-Benchmark" / "val" / "fake" / "midjourney"
            aigc_dir.mkdir(parents=True)
            _write_minimal_jpeg(aigc_dir / "sample.jpg", 55, 44)
            aigc_csv = root / "aigc.csv"
            aigc_csv.write_text(f"path,label,generator\n{aigc_dir.relative_to(root) / 'sample.jpg'},fake,midjourney\n", encoding="utf-8")
            aigc_payload = import_manifest(aigc_csv, root=root, preset="aigc")

            self.assertEqual(aigc_payload["records"][0]["label"], "ai")
            self.assertEqual(aigc_payload["records"][0]["source"], "AIGC-Detection-Benchmark")
            self.assertEqual(aigc_payload["records"][0]["source_label"], "midjourney-niji")

    def test_public_aigc_fetch_writes_reproducible_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            source_dir.mkdir()
            _write_rgb_png(source_dir / "real.png", 8, 8, lambda x, y: (30, 40, 50))
            _write_rgb_png(source_dir / "midjourney.png", 8, 8, lambda x, y: (240, 240, 240))
            rows_payload = {
                "features": [
                    {"name": "label", "type": {"names": ["Real", "Fake"]}},
                    {"name": "generator", "type": {"names": ["Real", "Midjourney"]}},
                ],
                "rows": [
                    {"row_idx": 0, "row": {"image": {"src": (source_dir / "real.png").as_uri(), "width": 8, "height": 8}, "label": 0, "generator": 0}},
                    {"row_idx": 1, "row": {"image": {"src": (source_dir / "midjourney.png").as_uri(), "width": 8, "height": 8}, "label": 1, "generator": 1}},
                ],
            }
            rows_json = root / "rows.json"
            rows_json.write_text(json.dumps(rows_payload), encoding="utf-8")

            dataset_root = root / "aigc"
            summary = download_public_aigc_sample(dataset_root, rows=2, rows_url=rows_json.as_uri(), split="test", allow_local_urls=True)

            self.assertEqual(summary["downloaded"], 2)
            self.assertEqual(summary["labels"], {"ai": 1, "real": 1})
            self.assertTrue(Path(str(summary["csv"])).exists())
            discovered, records = discover_dataset(dataset_root)
            self.assertEqual(discovered.total, 2)
            self.assertEqual({record.label for record in records}, {"ai", "real"})

            imported = import_manifest(Path(str(summary["csv"])), root=dataset_root, preset="aigc")
            self.assertEqual(imported["summary"]["total"], 2)
            self.assertEqual(imported["records"][1]["generator"], "Midjourney")

    def test_public_aigc_fetch_batches_large_row_requests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            source_dir.mkdir()
            real = source_dir / "real.png"
            fake = source_dir / "fake.png"
            _write_rgb_png(real, 8, 8, lambda x, y: (30, 40, 50))
            _write_rgb_png(fake, 8, 8, lambda x, y: (230, 220, 210))
            requested_offsets: list[tuple[int, int]] = []

            def fake_rows_url(url: str, timeout_seconds: float, *, allow_local_urls: bool = False) -> bytes:
                del timeout_seconds
                del allow_local_urls
                from urllib.parse import parse_qs, urlparse

                query = parse_qs(urlparse(url).query)
                offset = int(query["offset"][0])
                length = int(query["length"][0])
                requested_offsets.append((offset, length))
                rows = []
                for row_idx in range(offset, offset + length):
                    label = row_idx % 2
                    rows.append(
                        {
                            "row_idx": row_idx,
                            "row": {
                                "image": {"src": (fake if label else real).as_uri(), "width": 8, "height": 8},
                                "label": label,
                                "generator": label,
                            },
                        }
                    )
                return json.dumps(
                    {
                        "features": [
                            {"name": "label", "type": {"names": ["Real", "Fake"]}},
                            {"name": "generator", "type": {"names": ["Real", "Midjourney"]}},
                        ],
                        "rows": rows,
                    }
                ).encode("utf-8")

            dataset_root = root / "aigc"
            with patch("deepfake_lens.public_data._read_url", side_effect=fake_rows_url):
                summary = download_public_aigc_sample(dataset_root, rows=150, rows_url="https://unit.test/rows", split="test", allow_local_urls=True)

            self.assertEqual(requested_offsets, [(0, 100), (100, 50)])
            self.assertEqual(summary["downloaded"], 150)
            self.assertEqual(len(summary["rows_urls"]), 2)
            imported = import_manifest(Path(str(summary["csv"])), root=dataset_root, preset="aigc")
            self.assertEqual(imported["summary"]["total"], 150)

    def test_hf_public_fetch_records_rows_endpoint_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("deepfake_lens.public_data._read_url", side_effect=OSError("HTTP Error 500")):
                payload = download_public_x_aigd_sample(Path(tmp), rows=4, split="train")

            self.assertEqual(payload["downloaded"], 0)
            self.assertEqual(payload["errors"][0]["stage"], "rows_request")
            self.assertIn("HTTP Error 500", payload["errors"][0]["error"])
            self.assertTrue(Path(str(payload["csv"])).exists())

    def test_public_defactify_fetch_maps_training_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            source_dir.mkdir()
            real = source_dir / "real.jpg"
            sd3 = source_dir / "sd3.jpg"
            _write_minimal_jpeg(real, 16, 16)
            _write_minimal_jpeg(sd3, 16, 16)
            rows_payload = {
                "features": [],
                "rows": [
                    {"row_idx": 0, "row": {"Image": {"src": real.as_uri(), "width": 16, "height": 16}, "Label_A": 0, "Label_B": 0}},
                    {"row_idx": 1, "row": {"Image": {"src": sd3.as_uri(), "width": 16, "height": 16}, "Label_A": 1, "Label_B": 3}},
                ],
            }
            rows_json = root / "rows.json"
            rows_json.write_text(json.dumps(rows_payload), encoding="utf-8")

            dataset_root = root / "defactify"
            summary = download_public_defactify_sample(dataset_root, rows=2, rows_url=rows_json.as_uri(), split="train", allow_local_urls=True)

            self.assertEqual(summary["downloaded"], 2)
            self.assertEqual(summary["labels"], {"ai": 1, "real": 1})
            self.assertEqual(summary["generators"], {"Real": 1, "SD3": 1})
            imported = import_manifest(Path(str(summary["csv"])), root=dataset_root, preset="generic")
            self.assertEqual(imported["summary"]["total"], 2)
            self.assertEqual({record["split"] for record in imported["records"]}, {"train"})

    def test_public_forgespectrum_fetch_infers_label_from_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            fake_dir = source_dir / "fake" / "faces" / "Flux1"
            real_dir = source_dir / "real" / "faces" / "camera"
            fake_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            fake = fake_dir / "fake.jpg"
            real = real_dir / "real.jpg"
            _write_minimal_jpeg(fake, 16, 16)
            _write_minimal_jpeg(real, 16, 16)
            rows_payload = {
                "features": [],
                "rows": [
                    {"row_idx": 0, "row": {"image": {"src": real.as_uri(), "width": 16, "height": 16}}},
                    {"row_idx": 1, "row": {"image": {"src": fake.as_uri(), "width": 16, "height": 16}}},
                ],
            }
            rows_json = root / "rows.json"
            rows_json.write_text(json.dumps(rows_payload), encoding="utf-8")

            dataset_root = root / "forgespectrum"
            summary = download_public_forgespectrum_sample(dataset_root, rows=2, rows_url=rows_json.as_uri(), split="validation", allow_local_urls=True)

            self.assertEqual(summary["downloaded"], 2)
            self.assertEqual(summary["labels"], {"ai": 1, "real": 1})
            self.assertEqual(summary["generators"], {"Flux1": 1, "Real": 1})

    def test_public_x_aigd_fetch_maps_ai_artifact_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            source_dir.mkdir()
            image = source_dir / "artifact.jpg"
            _write_minimal_jpeg(image, 16, 16)
            rows_payload = {
                "features": [],
                "rows": [
                    {
                        "row_idx": 0,
                        "row": {
                            "image": {"src": image.as_uri(), "width": 16, "height": 16},
                            "generator": "FLUX.1_dev-iPhonePhoto-raw",
                            "uid": "sample-uid",
                            "labels": [{"label": "low-level-texture", "points": []}],
                        },
                    }
                ],
            }
            rows_json = root / "rows.json"
            rows_json.write_text(json.dumps(rows_payload), encoding="utf-8")

            dataset_root = root / "x-aigd"
            summary = download_public_x_aigd_sample(dataset_root, rows=1, rows_url=rows_json.as_uri(), split="labeled_test", allow_local_urls=True)

            self.assertEqual(summary["downloaded"], 1)
            self.assertEqual(summary["labels"], {"ai": 1})
            self.assertEqual(summary["generators"], {"FLUX.1_dev-iPhonePhoto-raw": 1})
            csv_text = Path(str(summary["csv"])).read_text(encoding="utf-8")
            self.assertIn("sample-uid", csv_text)
            self.assertIn("low-level-texture", csv_text)

    def test_public_project1_fetch_uses_zip_folder_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_path = root / "processed.zip"
            real_png = root / "real.png"
            fake_png = root / "fake.png"
            _write_rgb_png(real_png, 8, 8, lambda x, y: (10, 20, 30))
            _write_rgb_png(fake_png, 8, 8, lambda x, y: (240, 240, 240))
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.write(real_png, "processed/val/0_real/00000.png")
                archive.write(fake_png, "processed/val/1_fake/00000.png")

            dataset_root = root / "project1"
            summary = download_public_project1_sample(dataset_root, rows=2, split="val", zip_url=archive_path.as_uri(), allow_local_urls=True)

            self.assertEqual(summary["downloaded"], 2)
            self.assertEqual(summary["labels"], {"ai": 1, "real": 1})
            imported = import_manifest(Path(str(summary["csv"])), root=dataset_root, preset="generic")
            self.assertEqual(imported["summary"]["total"], 2)
            self.assertEqual(imported["summary"]["positive"], 1)
            self.assertEqual(imported["summary"]["negative"], 1)

    def test_public_avgen_video_fetch_writes_model_manifest_and_sidecars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            source_dir.mkdir()
            sora = source_dir / "sora.mp4"
            veo = source_dir / "veo.mp4"
            mova = source_dir / "mova.mp4"
            ovi = source_dir / "ovi.mp4"
            large = source_dir / "large.mp4"
            sora.write_bytes(b"sora-video-fixture")
            veo.write_bytes(b"veo-video-fixture")
            mova.write_bytes(b"mova-video-fixture")
            ovi.write_bytes(b"ovi-video-fixture")
            large.write_bytes(b"x" * 128)
            tree_payload = [
                {"type": "file", "path": "Sora_2/animals/sora.mp4", "size": sora.stat().st_size, "download_url": sora.as_uri()},
                {"type": "file", "path": "Veo_3.1_fast/animals/veo.mp4", "size": veo.stat().st_size, "download_url": veo.as_uri()},
                {"type": "file", "path": "MOVA_360p_Emu3.5/animals/mova.mp4", "size": mova.stat().st_size, "download_url": mova.as_uri()},
                {"type": "file", "path": "Ovi_11/animals/ovi.mp4", "size": ovi.stat().st_size, "download_url": ovi.as_uri()},
                {"type": "file", "path": "Kling_2.6/animals/large.mp4", "size": large.stat().st_size, "download_url": large.as_uri()},
            ]
            tree_json = root / "tree.json"
            tree_json.write_text(json.dumps(tree_payload), encoding="utf-8")

            dataset_root = root / "avgen"
            summary = download_public_avgen_video_sample(
                dataset_root,
                models=["Sora_2", "Veo_3.1_fast", "MOVA_360p_Emu3.5", "Ovi_11", "Kling_2.6"],
                categories=["animals"],
                per_model=1,
                api_url=tree_json.as_uri(),
                max_video_bytes=64,
                split="test",
                allow_local_urls=True,
            )

            self.assertEqual(summary["downloaded"], 4)
            self.assertEqual(summary["models"], {"MOVA_360p_Emu3.5": 1, "Ovi_11": 1, "Sora_2": 1, "Veo_3.1_fast": 1})
            self.assertEqual(len(summary["errors"]), 1)
            csv_path = Path(str(summary["csv"]))
            self.assertTrue(csv_path.exists())
            csv_text = csv_path.read_text(encoding="utf-8")
            self.assertIn("openai-gpt-image-dalle-sora", csv_text)
            self.assertIn("google-imagen-gemini-veo", csv_text)
            self.assertIn("mova-video", csv_text)
            self.assertIn("ovi-video", csv_text)
            sidecars = list(dataset_root.rglob("*.mp4.source.json"))
            self.assertEqual(len(sidecars), 4)
            source_labels = {json.loads(sidecar.read_text(encoding="utf-8"))["source_label"] for sidecar in sidecars}
            self.assertTrue({"openai-gpt-image-dalle-sora", "google-imagen-gemini-veo", "mova-video", "ovi-video"}.issubset(source_labels))
            plan = build_video_frame_plan(dataset_root, output_root=root / "frames")
            self.assertEqual(plan["count"], 4)
            self.assertTrue(all(item["label"] == "ai" for item in plan["items"]))

    def test_public_avgen_video_fetch_spreads_samples_across_categories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "source"
            source_dir.mkdir()
            animals_1 = source_dir / "animals_1.mp4"
            animals_2 = source_dir / "animals_2.mp4"
            cooking_1 = source_dir / "cooking_1.mp4"
            cooking_2 = source_dir / "cooking_2.mp4"
            for path in (animals_1, animals_2, cooking_1, cooking_2):
                path.write_bytes(path.stem.encode("utf-8"))
            tree_payload = [
                {"type": "file", "path": "Sora_2/animals/animals_1.mp4", "size": animals_1.stat().st_size, "download_url": animals_1.as_uri()},
                {"type": "file", "path": "Sora_2/animals/animals_2.mp4", "size": animals_2.stat().st_size, "download_url": animals_2.as_uri()},
                {"type": "file", "path": "Sora_2/cooking/cooking_1.mp4", "size": cooking_1.stat().st_size, "download_url": cooking_1.as_uri()},
                {"type": "file", "path": "Sora_2/cooking/cooking_2.mp4", "size": cooking_2.stat().st_size, "download_url": cooking_2.as_uri()},
            ]
            tree_json = root / "tree.json"
            tree_json.write_text(json.dumps(tree_payload), encoding="utf-8")

            summary = download_public_avgen_video_sample(
                root / "avgen",
                models=["Sora_2"],
                categories=["animals", "cooking"],
                per_model=2,
                api_url=tree_json.as_uri(),
                split="test",
                allow_local_urls=True,
            )

            self.assertEqual(summary["downloaded"], 2)
            self.assertEqual(summary["categories"], {"animals": 1, "cooking": 1})

    def test_evaluation_reports_pixel_coverage_and_recommended_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "ai" / "flux"
            real_dir = root / "real" / "camera"
            ai_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            _write_rgb_png(ai_dir / "ai.png", 32, 32, lambda x, y: (250, 250, 250) if (x // 4 + y // 4) % 2 == 0 else (10, 10, 10))
            _write_rgb_png(real_dir / "real.png", 32, 32, lambda x, y: (90 + x % 10, 95 + y % 10, 100))

            evaluation = evaluate_dataset(root, pixel_mode="deep")

            self.assertEqual(evaluation["metrics"]["samples"], 2)
            self.assertIn("recommended_calibration", evaluation)
            self.assertIn("metrics_at_recommended_threshold", evaluation)
            self.assertEqual(evaluation["pixel_coverage"]["image_samples"], 2)
            self.assertGreaterEqual(evaluation["pixel_coverage"]["available"], 2)
            self.assertEqual(evaluation["runtime_environment"]["claim_readiness"], "pixel_claimable")
            self.assertIn("generator", evaluation["items"][0])
            self.assertIn("TPR@FPR", " ".join(evaluation["metric_notes"]))
            report = build_calibration_report(root, pixel_mode="off", target_false_positive_rate=0.10)
            self.assertEqual(report["recommended_calibration"]["target_false_positive_rate"], 0.10)
            self.assertIn("runtime_environment", report)
            holdout_report = build_holdout_calibration_report(root, pixel_mode="off", calibration_split="ai", test_split="real")
            self.assertIn("quality_gate", holdout_report)
            self.assertIn("claim_strength", holdout_report)

            model_profile = root / "score-profile.json"
            model_profile.write_text(
                json.dumps({"name": "fixture neural detector", "score_map": {str(ai_dir / "ai.png"): 0.92, str(real_dir / "real.png"): 0.08}}),
                encoding="utf-8",
            )
            model_eval = evaluate_dataset(root, pixel_mode="off", model_path=model_profile)
            self.assertEqual(model_eval["external_model_coverage"]["available"], 2)
            self.assertEqual(model_eval["external_model_coverage"]["coverage"], 1.0)
            self.assertTrue(all(row["external_model_available"] for row in model_eval["items"]))
            auto_eval = evaluate_dataset(root, pixel_mode="off", model_path=model_profile, auto_threshold=True, calibration_target_false_positive_rate=0.0)
            self.assertEqual(auto_eval["threshold_source"], "auto_calibration")
            self.assertTrue(auto_eval["auto_threshold_applied"])
            self.assertLess(auto_eval["threshold"], 67)
            self.assertEqual(auto_eval["metrics"]["recall"], 1.0)
            self.assertEqual(auto_eval["metrics"]["false_positive_rate"], 0.0)
            self.assertIn("threshold_operating_points", auto_eval)
            self.assertIn("score_distribution", auto_eval)
            self.assertIn("calibration_readiness", auto_eval)
            model_report = build_calibration_report(root, pixel_mode="off", model_path=model_profile)
            self.assertEqual(model_report["external_model_coverage"]["available"], 2)
            self.assertEqual(model_report["evaluation_threshold_source"], "auto_calibration")
            cli_eval = root / "auto-eval.json"
            cli_calibration = root / "auto-calibration.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "eval",
                    str(root),
                    "--pixel",
                    "off",
                    "--model-path",
                    str(model_profile),
                    "--auto-threshold",
                    "--target-fpr",
                    "0",
                    "--json-out",
                    str(cli_eval),
                    "--calibration-out",
                    str(cli_calibration),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"recall": 1.0', completed.stdout)
            self.assertEqual(json.loads(cli_eval.read_text(encoding="utf-8"))["threshold_source"], "auto_calibration")
            self.assertTrue(json.loads(cli_calibration.read_text(encoding="utf-8"))["applied_to_evaluation"])

    def test_auto_threshold_does_not_apply_to_positive_only_eval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "ai" / "sora"
            ai_dir.mkdir(parents=True)
            first = ai_dir / "first.png"
            second = ai_dir / "second.png"
            _write_rgb_png(first, 8, 8, lambda x, y: (240, 240, 240))
            _write_rgb_png(second, 8, 8, lambda x, y: (245, 245, 245))
            model_profile = root / "score-profile.json"
            model_profile.write_text(
                json.dumps({"name": "positive-only profile", "score_map": {str(first): 0.40, str(second): 0.35}}),
                encoding="utf-8",
            )

            evaluation = evaluate_dataset(root, pixel_mode="off", model_path=model_profile, auto_threshold=True)

            self.assertFalse(evaluation["auto_threshold_applied"])
            self.assertEqual(evaluation["threshold"], 67)
            self.assertIn("auto_threshold_requires_positive_and_negative_reference_samples", evaluation["auto_threshold_blockers"])

    def test_holdout_threshold_and_local_pixel_detector_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for split in ("train", "val", "test"):
                ai_dir = root / split / "ai" / "stable-diffusion"
                real_dir = root / split / "real" / "camera"
                ai_dir.mkdir(parents=True)
                real_dir.mkdir(parents=True)
                for index in range(2):
                    _write_rgb_png(
                        ai_dir / f"ai-{split}-{index}.png",
                        64,
                        64,
                        lambda x, y, offset=index: (245, 245, 245) if ((x + offset) // 4 + y // 4) % 2 == 0 else (8, 8, 8),
                    )
                    _write_rgb_png(
                        real_dir / f"real-{split}-{index}.png",
                        64,
                        64,
                        lambda x, y, offset=index: (118 + ((x + offset) % 5), 116 + (y % 7), 120 + ((x + y) % 3)),
                    )

            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            model_path = root / "pixel-detector.json"
            profile = write_pixel_detector_model(root, model_path, manifest_path=manifest, split="train", target_false_positive_rate=0.0)
            self.assertEqual(profile["type"], DETECTOR_MODEL_TYPE)
            self.assertTrue(profile["ready"])
            self.assertEqual(profile["training_scope"]["split_filter"], ["train"])
            self.assertIn("threshold_operating_points", profile)
            self.assertGreater(len(profile["classes"]["ai"]["prototypes"]), 0)
            self.assertNotIn("basename", profile["classes"]["ai"]["prototypes"][0])
            ai_prediction = predict_pixel_detector(profile, root / "test" / "ai" / "stable-diffusion" / "ai-test-0.png")
            real_prediction = predict_pixel_detector(profile, root / "test" / "real" / "camera" / "real-test-0.png")
            self.assertGreater(ai_prediction.score, real_prediction.score)
            self.assertIn("prototype_knn", ai_prediction.detail)

            test_eval = evaluate_dataset(root, pixel_mode="off", model_path=model_path, manifest_path=manifest, split="test")
            self.assertEqual(test_eval["split_filter"], ["test"])
            self.assertEqual(test_eval["threshold_source"], "model_profile")
            self.assertEqual(test_eval["external_model_coverage"]["coverage"], 1.0)
            self.assertGreaterEqual(test_eval["metrics"]["samples"], 4)

            holdout = build_holdout_calibration_report(
                root,
                pixel_mode="off",
                model_path=model_path,
                manifest_path=manifest,
                calibration_split="val",
                test_split="test",
                target_false_positive_rate=0.0,
            )
            self.assertEqual(holdout["version"], "holdout-calibration-report-v1")
            self.assertEqual(holdout["test_evaluation"]["threshold_source"], "holdout_calibration")
            self.assertEqual(holdout["calibration"]["split_filter"], ["val"])
            self.assertIn("quality_gate", holdout)

            cli_model = root / "cli-pixel-detector.json"
            cli_eval = root / "cli-pixel-detector-eval.json"
            train_cli = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "train-detector",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--split",
                    "train",
                    "--out",
                    str(cli_model),
                    "--eval-split",
                    "test",
                    "--eval-out",
                    str(cli_eval),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"ready": true', train_cli.stdout)
            self.assertEqual(json.loads(cli_eval.read_text(encoding="utf-8"))["split_filter"], ["test"])

            calibration = root / "holdout-calibration.json"
            calibration_eval = root / "holdout-eval.json"
            holdout_report = root / "holdout-report.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "calibrate",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--pixel",
                    "off",
                    "--model-path",
                    str(cli_model),
                    "--split",
                    "val",
                    "--eval-split",
                    "test",
                    "--out",
                    str(calibration),
                    "--eval-out",
                    str(calibration_eval),
                    "--holdout-report-out",
                    str(holdout_report),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertEqual(json.loads(calibration.read_text(encoding="utf-8"))["split_filter"], ["val"])
            self.assertEqual(json.loads(calibration_eval.read_text(encoding="utf-8"))["threshold_source"], "holdout_calibration")
            self.assertEqual(json.loads(holdout_report.read_text(encoding="utf-8"))["test_split"], ["test"])

    def test_pixel_detector_profile_version_mismatch_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "image.png"
            _write_rgb_png(image, 16, 16, lambda x, y: (120, x * 8 % 255, y * 8 % 255))
            profile = {
                "type": DETECTOR_MODEL_TYPE,
                "feature_version": "local-distributional-forensics-v1",
                "ready": True,
                "classes": {
                    "ai": {"centroid": [1.0], "prototypes": []},
                    "real": {"centroid": [0.0], "prototypes": []},
                },
            }

            prediction = predict_pixel_detector(profile, image)

            self.assertFalse(prediction.available)
            self.assertIn("feature version", prediction.detail)

    def test_public_smoke_report_summarizes_generator_misses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eval_path = root / "eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "threshold": 67,
                        "recommended_calibration": {"threshold": 36},
                        "metrics": {"auroc": 0.60},
                        "metrics_at_recommended_threshold": {"recall": 0.5},
                        "pixel_coverage": {"coverage": 1.0},
                        "runtime_environment": {"claim_readiness": "pixel_claimable"},
                        "items": [
                            {"path": "real/a.png", "label": "real", "score": 10, "generator": "Real"},
                            {"path": "ai/midjourney.png", "label": "ai", "score": 20, "generator": "Midjourney"},
                            {"path": "ai/sdxl.png", "label": "ai", "score": 80, "generator": "SDXL"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            report = build_public_smoke_report(eval_path)
            self.assertEqual(report["version"], "deepfake-lens-public-smoke-report-v1")
            self.assertEqual(report["summary"]["not_detected_generators"], 1)
            self.assertTrue(report["active_learning"]["action_required"])
            self.assertEqual(report["active_learning"]["manifest_rows"][0]["generator"], "Midjourney")

            out = root / "public-smoke.json"
            md = root / "public-smoke.md"
            write_public_smoke_report(out, eval_path)
            write_public_smoke_markdown(md, report)
            self.assertIn("deepfake-lens-public-smoke-report-v1", out.read_text(encoding="utf-8"))
            self.assertIn("Midjourney", md.read_text(encoding="utf-8"))

            cli_out = root / "cli-public-smoke.json"
            completed = subprocess.run(
                [sys.executable, "-m", "deepfake_lens", "public-smoke-report", "--eval", str(eval_path), "--out", str(cli_out)],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"not_detected_generators": 1', completed.stdout)

    def test_failure_loop_builds_retest_plan_from_eval_misses(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eval_path = root / "aigc-eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "dataset": {"root": str(root / "data"), "total": 4, "positive": 2, "negative": 2},
                        "manifest_path": str(root / "manifest.json"),
                        "threshold": 67,
                        "threshold_source": "default",
                        "recommended_calibration": {"threshold": 36},
                        "metrics": {"samples": 4, "recall": 0.5, "false_positive_rate": 0.0},
                        "metrics_at_recommended_threshold": {"samples": 4, "recall": 1.0, "false_positive_rate": 0.0},
                        "items": [
                            {"path": "real/a.png", "label": "real", "predicted": "real", "score": 10, "generator": "Real"},
                            {"path": "real/b.png", "label": "real", "predicted": "real", "score": 30, "generator": "Real"},
                            {"path": "fake/adm.png", "label": "ai", "predicted": "real", "score": 24, "generator": "ADM"},
                            {"path": "fake/adm-second.png", "label": "ai", "predicted": "real", "score": 28, "generator": "ADM"},
                            {"path": "fake/sdxl.png", "label": "ai", "predicted": "ai", "score": 88, "generator": "SDXL"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            report = build_failure_retest_report([eval_path], artifact_root=root / "failure-loop", max_cases=1)
            self.assertEqual(report["version"], "deepfake-lens-failure-retest-loop-v1")
            self.assertEqual(report["aggregate"]["false_negative_count"], 2)
            self.assertEqual(report["aggregate"]["missed_generators"][0]["generator"], "ADM")
            self.assertEqual(report["aggregate"]["missed_generators"][0]["false_negatives"], 2)
            self.assertEqual(len(report["failures"][0]["false_negatives"]), 1)
            self.assertTrue(any(action["kind"] == "auto_threshold_retest" for action in report["recommended_actions"]))

            out = root / "failure-loop.json"
            md = root / "failure-loop.md"
            write_failure_retest_report(out, report)
            write_failure_retest_markdown(md, report)
            self.assertIn("deepfake-lens-failure-retest-loop-v1", out.read_text(encoding="utf-8"))
            self.assertIn("ADM", md.read_text(encoding="utf-8"))

            cli_out = root / "cli-failure-loop.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "failure-loop",
                    "--eval",
                    str(eval_path),
                    "--out",
                    str(cli_out),
                    "--md-out",
                    str(root / "cli-failure-loop.md"),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"false_negative_count": 2', completed.stdout)

    def test_model_improvement_plan_prioritizes_external_detectors_from_public_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public_smoke = root / "public-smoke.json"
            public_smoke.write_text(
                json.dumps(
                    {
                        "version": "deepfake-lens-public-smoke-report-v1",
                        "metrics": {"samples": 100, "auroc": 0.60, "average_precision": 0.65, "recall": 0.0},
                        "metrics_at_recommended_threshold": {"recall": 0.24, "false_positive_rate": 0.02},
                        "pixel_coverage": {"coverage": 1.0},
                        "generators": [
                            {"generator": "Midjourney", "samples": 4, "missed_recommended_threshold": 4, "average_score": 20.0, "status": "not_detected"},
                            {"generator": "SDXL", "samples": 4, "missed_recommended_threshold": 2, "average_score": 42.0, "status": "partial"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            source_eval = root / "source-eval.json"
            source_eval.write_text(
                json.dumps(
                    {
                        "ready": True,
                        "evaluation_scope": {"resubstitution": False},
                        "metrics": {"top1_accuracy": 0.08, "top3_accuracy": 0.61, "classified_rate": 0.12, "unknown_reject_rate": 0.88},
                    }
                ),
                encoding="utf-8",
            )

            plan = build_model_improvement_plan(public_smoke_path=public_smoke, source_eval_path=source_eval, artifact_root=root / "improve")
            keys = [row["key"] for row in plan["priority_order"]]
            self.assertEqual(keys[:5], ["aide-iclr-2025", "cospy-cvpr-2025", "bfree-cvpr-2025", "nonescape-2026", "dda-neurips-2025"])
            self.assertIn("Midjourney", plan["current_baseline"]["missed_generators"])
            self.assertTrue(any("benchmark" in command for command in plan["implementation_commands"]))
            self.assertIn("mirage-aaai-2026", {row["key"] for row in plan["reference_targets"]})
            self.assertIn("hedge-ntire-2026", {row["key"] for row in plan["reference_targets"]})

            out = root / "model-improve.json"
            md = root / "model-improve.md"
            write_model_improvement_plan(out, public_smoke_path=public_smoke, source_eval_path=source_eval, artifact_root=root / "improve")
            write_model_improvement_markdown(md, plan)
            self.assertIn("model-improvement-plan-v1", out.read_text(encoding="utf-8"))
            self.assertIn("CO-SPY", md.read_text(encoding="utf-8"))

            cli_out = root / "cli-model-improve.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "model-improve",
                    "--public-smoke",
                    str(public_smoke),
                    "--source-eval",
                    str(source_eval),
                    "--out",
                    str(cli_out),
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('"top_candidate": "aide-iclr-2025"', completed.stdout)

    def test_public_dataset_source_catalog_filters_and_writes(self) -> None:
        catalog = list_dataset_sources(modality="image")
        self.assertEqual(catalog["version"], "deepfake-lens-dataset-sources-v1")
        self.assertGreaterEqual(catalog["count"], 10)
        keys = {str(row["key"]) for row in catalog["sources"] if isinstance(row, dict)}
        self.assertIn("cifake", keys)
        self.assertIn("genimage", keys)
        self.assertIn("community-forensics-small", keys)
        self.assertIn("synthetic-face-sdxl-instantid-bench", keys)

        text_catalog = list_dataset_sources(modality="text")
        text_keys = {str(row["key"]) for row in text_catalog["sources"] if isinstance(row, dict)}
        self.assertIn("mage", text_keys)
        self.assertIn("raid-text", text_keys)

        p0_catalog = list_dataset_sources(priority="P0-core")
        self.assertTrue(all(row["priority"] == "P0-core" for row in p0_catalog["sources"] if isinstance(row, dict)))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            json_path = root / "dataset-sources.json"
            md_path = root / "dataset-sources.md"
            write_dataset_sources_json(json_path, modality="video")
            write_dataset_sources_markdown(md_path, query="RAID")
            self.assertIn("deepfake-lens-dataset-sources-v1", json_path.read_text(encoding="utf-8"))
            self.assertIn("Deepfake Lens Dataset Sources", md_path.read_text(encoding="utf-8"))
            self.assertIn("raid", md_path.read_text(encoding="utf-8").lower())

    def test_dataset_acquisition_plan_closes_source_verification_gaps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = build_dataset_acquisition_plan(
                query="cifake",
                data_root=root / "data",
                artifact_root=root / "artifacts",
            )
            self.assertEqual(plan["version"], "deepfake-lens-dataset-acquisition-plan-v1")
            self.assertEqual(plan["source_count"], 1)
            self.assertTrue(plan["verification_gaps_addressed"])
            source = plan["sources"][0]
            self.assertEqual(source["key"], "cifake")
            self.assertTrue(str(source["terms_record_path"]).endswith("terms.json"))
            self.assertTrue(str(source["checksum_manifest_path"]).endswith("checksums.sha256"))
            self.assertIn("--fingerprints", "\n".join(str(command) for command in source["commands"]))
            self.assertIn("--checksum-out", "\n".join(str(command) for command in source["commands"]))
            self.assertIn("label_sample_reviewed", source["acquisition_status_template"])

            json_path = root / "acquisition.json"
            md_path = root / "acquisition.md"
            write_dataset_acquisition_plan(json_path, query="cifake", data_root=root / "data", artifact_root=root / "artifacts")
            write_dataset_acquisition_plan_markdown(md_path, query="cifake", data_root=root / "data", artifact_root=root / "artifacts")
            self.assertIn("deepfake-lens-dataset-acquisition-plan-v1", json_path.read_text(encoding="utf-8"))
            self.assertIn("Verification Gaps Addressed", md_path.read_text(encoding="utf-8"))

    def test_asset_inventory_schema_validates_required_commercial_fields(self) -> None:
        schema = asset_inventory_schema()
        self.assertEqual(schema["version"], "deepfake-lens-asset-inventory-schema-v1")
        self.assertIn("commercial_use", schema["required_fields"])
        self.assertIn("dry-run-only", schema["install_modes"])
        self.assertIn("unsupported", schema["install_modes"])

        complete_record = {
            "asset_type": "model-checkpoint",
            "name": "Fixture detector",
            "url": "https://example.test/model",
            "license": "MIT",
            "checksum_sha256": "a" * 64,
            "version_or_date": "2026-05-29",
            "citation": "Fixture et al. 2026",
            "local_path": "models/fixture.onnx",
            "redistribution": "not_allowed",
            "install_mode": "user-provided",
            "commercial_use": "needs_review",
        }
        valid = validate_asset_inventory([complete_record])
        self.assertTrue(valid["valid"])
        self.assertEqual(valid["record_count"], 1)
        self.assertEqual(valid["blockers"], [])

        incomplete_record = {
            **complete_record,
            "url": "",
            "license": "",
            "checksum_sha256": "",
            "install_mode": "surprise-download",
        }
        invalid = validate_asset_inventory([incomplete_record])
        self.assertFalse(invalid["valid"])
        self.assertIn("record 1 missing required field: url", invalid["blockers"])
        self.assertIn("record 1 missing required field: license", invalid["blockers"])
        self.assertIn("record 1 missing required field: checksum_sha256", invalid["blockers"])
        self.assertIn("record 1 has unsupported install_mode: surprise-download", invalid["blockers"])

    def test_benchmark_scaffold_writes_support_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scaffold = build_benchmark_scaffold(
                modality="image",
                data_root=root / "data",
                artifact_root=root / "artifacts",
            )
            self.assertEqual(scaffold["version"], "deepfake-lens-benchmark-scaffold-v1")
            summary = scaffold["support_summary"]
            self.assertIn("cifake", summary["comes_out"])
            self.assertIn("chameleon-aide", summary["does_not_come_out"])
            matrix = scaffold["source_support_matrix"]
            cifake = next(row for row in matrix if row["key"] == "cifake")
            self.assertTrue(str(cifake["required_artifacts"]["manifest"]).endswith("manifest.json"))
            self.assertIn("source-eval", "\n".join(str(command) for command in cifake["commands"]))

            json_path = root / "benchmark-scaffold.json"
            md_path = root / "support-matrix.md"
            write_benchmark_scaffold(json_path, query="cifake", data_root=root / "data", artifact_root=root / "artifacts")
            write_benchmark_support_matrix_markdown(md_path, query="cifake", data_root=root / "data", artifact_root=root / "artifacts")
            self.assertIn("deepfake-lens-benchmark-scaffold-v1", json_path.read_text(encoding="utf-8"))
            self.assertIn("Comes Out", md_path.read_text(encoding="utf-8"))

            ntire = build_ntire_transform_matrix(data_root=root / "data", artifact_root=root / "ntire", samples_per_cell=3)
            self.assertEqual(ntire["version"], "deepfake-lens-ntire-style-transform-matrix-v1")
            self.assertEqual(ntire["dimension_count"], 42)
            self.assertEqual(ntire["generator_group_count"] * ntire["transform_count"], 42)
            self.assertTrue(ntire["claim_gate"]["requires_open_set_metrics"])
            self.assertIn("open_set_false_attribution_rate", ntire["matrix"][0]["scoring"]["source_attribution"])
            ntire_json = root / "ntire-matrix.json"
            ntire_md = root / "ntire-matrix.md"
            write_ntire_transform_matrix(ntire_json, data_root=root / "data", artifact_root=root / "ntire")
            write_ntire_transform_matrix_markdown(ntire_md, data_root=root / "data", artifact_root=root / "ntire")
            self.assertIn("deepfake-lens-ntire-style-transform-matrix-v1", ntire_json.read_text(encoding="utf-8"))
            self.assertIn("Dimensions: 42", ntire_md.read_text(encoding="utf-8"))

    def test_commercial_dataset_matrix_covers_required_modalities_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            matrix = build_commercial_dataset_matrix(data_root=root / "data", artifact_root=root / "artifacts")

            self.assertEqual(matrix["version"], "deepfake-lens-commercial-dataset-matrix-v1")
            lanes = {str(row["lane"]) for row in matrix["lanes"] if isinstance(row, dict)}
            self.assertGreaterEqual(
                lanes,
                {"image", "video", "audio", "provenance", "watermark", "hard_examples"},
            )
            dry_run_sources = {str(row["source_key"]) for row in matrix["dry_run_fetches"] if isinstance(row, dict)}
            self.assertIn("aigc-detection-benchmark", dry_run_sources)
            self.assertIn("avgen-bench", dry_run_sources)
            self.assertIn("asvspoof5-2024", dry_run_sources)
            self.assertTrue(all(row["network_writes"] == "disabled" for row in matrix["dry_run_fetches"] if isinstance(row, dict)))

            dry_run = build_dataset_fetch_dry_run("asvspoof5-2024", out_root=root / "data" / "asvspoof5-2024")
            self.assertEqual(dry_run["source_key"], "asvspoof5-2024")
            self.assertEqual(dry_run["modality"], "audio")
            self.assertIn("license_note", dry_run)

            matrix_path = root / "commercial-dataset-matrix.json"
            write_commercial_dataset_matrix(matrix_path, data_root=root / "data", artifact_root=root / "artifacts")
            self.assertIn("deepfake-lens-commercial-dataset-matrix-v1", matrix_path.read_text(encoding="utf-8"))

    def test_split_manifest_validation_rejects_leakage_and_path_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "split-manifest.json"
            duplicate_hash = "a" * 64
            manifest.write_text(
                json.dumps(
                    {
                        "version": "fixture-split-manifest-v1",
                        "records": [
                            {
                                "path": "calibration/ai/sample.png",
                                "label": "ai",
                                "split": "calibration",
                                "fingerprint": duplicate_hash,
                                "label_source": "official_manifest",
                            },
                            {
                                "path": "held-out/ai/sample-copy.png",
                                "label": "ai",
                                "split": "held-out",
                                "fingerprint": duplicate_hash,
                                "label_source": "official_manifest",
                            },
                            {
                                "path": "regression/fake/path-only.png",
                                "label": "fake",
                                "split": "regression",
                                "fingerprint": "b" * 64,
                                "label_source": "path",
                            },
                            {
                                "path": "train/unknown/no-label.png",
                                "split": "train",
                                "fingerprint": "c" * 64,
                                "label_source": "official_manifest",
                            },
                        ],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

            validation = validate_split_manifest(manifest)
            self.assertFalse(validation["valid"])
            self.assertIn("split_leakage", validation["blocker_codes"])
            self.assertIn("path_labeled_data", validation["blocker_codes"])
            self.assertIn("unlabeled_data", validation["blocker_codes"])
            self.assertIn("calibration", validation["split_policy"]["required_disjoint_splits"])
            self.assertIn("held-out", validation["split_policy"]["required_disjoint_splits"])

            out = root / "split-validation.json"
            write_split_manifest_validation(manifest, out)
            self.assertIn("deepfake-lens-split-manifest-validation-v1", out.read_text(encoding="utf-8"))

            benchmark_json = root / "benchmark.json"
            benchmark_validation = root / "benchmark-validation.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = cli_main(
                    [
                        "benchmark",
                        str(root),
                        "--manifest",
                        str(manifest),
                        "--validate-manifest",
                        "--manifest-validation-out",
                        str(benchmark_validation),
                        "--json-out",
                        str(benchmark_json),
                    ]
                )
            self.assertEqual(exit_code, 1)
            self.assertFalse(benchmark_json.exists())
            self.assertIn("path_labeled_data", benchmark_validation.read_text(encoding="utf-8"))
            self.assertIn("split_leakage", stdout.getvalue())

    def test_dataset_source_verification_uses_lightweight_url_and_local_reference_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "local-source").mkdir()
            server = ThreadingHTTPServer(("127.0.0.1", 0), _DatasetSourceHTTPHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                source = DatasetSource(
                    key="local-fixture",
                    name="Local Fixture",
                    priority="P0-core",
                    modalities=("image",),
                    access="local-test",
                    url=f"http://127.0.0.1:{server.server_port}/dataset",
                    size_note="tiny",
                    license_note="local",
                    fit="verifier test",
                    download_hint="none",
                    local_reference="local-source",
                )
                payload = verify_dataset_sources(sources=[source], root=root, timeout_seconds=2)
                self.assertEqual(payload["version"], "deepfake-lens-dataset-source-verification-v1")
                self.assertEqual(payload["summary"]["reachable"], 1)
                self.assertEqual(payload["summary"]["local_reference_present"], 1)
                self.assertEqual(payload["summary"]["source_health_passed"], 1)
                self.assertEqual(payload["summary"]["claimable"], 0)
                self.assertTrue(payload["sources"][0]["source_health_passed"])
                self.assertTrue(payload["sources"][0]["acquisition_required"])
                self.assertFalse(payload["sources"][0]["claimable"])
                self.assertIn("accepted terms", payload["sources"][0]["readiness_blockers"][0])

                out = root / "verification.json"
                write_dataset_source_verification(out, sources=[source], root=root, timeout_seconds=2)
                self.assertIn("local-fixture", out.read_text(encoding="utf-8"))
            finally:
                server.shutdown()
                thread.join(timeout=2)
                server.server_close()

    def test_hard_example_mining_collects_cases_and_recommendations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eval_path = root / "eval.json"
            eval_path.write_text(
                json.dumps(
                    {
                        "case_summary": {
                            "false_positives": [{"path": "real/a.png", "label": "real", "predicted_label": "ai"}],
                            "false_negatives": [{"path": "ai/b.png", "label": "ai", "predicted_label": "real"}],
                        }
                    }
                ),
                encoding="utf-8",
            )
            source_eval_path = root / "source-eval.json"
            source_eval_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {"path": "ai/c.png", "expected": "flux-bfl", "predicted": "ideogram", "correct": False, "confidence": 0.91},
                            {"path": "ai/d.png", "expected": "openai", "predicted": "unknown", "correct": False, "confidence": 0.12, "unknown": True},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            report = build_hard_example_report(eval_path=eval_path, source_eval_path=source_eval_path)
            self.assertEqual(report["version"], "deepfake-lens-hard-example-report-v1")
            self.assertEqual(report["summary"]["false_positives"], 1)
            self.assertEqual(report["summary"]["false_negatives"], 1)
            self.assertEqual(report["summary"]["source_confusions"], 2)
            self.assertTrue(report["active_learning_manifest"])
            self.assertTrue(any("Collect at least" in item for item in report["recommendations"]))

            out = root / "hard-examples.json"
            md = root / "hard-examples.md"
            write_hard_example_report(out, eval_path=eval_path, source_eval_path=source_eval_path)
            write_hard_example_markdown(md, report)
            self.assertIn("deepfake-lens-hard-example-report-v1", out.read_text(encoding="utf-8"))
            self.assertIn("Active Learning Rows", md.read_text(encoding="utf-8"))

            cli_out = root / "cli-hard-examples.json"
            completed = subprocess.run(
                [sys.executable, "-m", "deepfake_lens", "hard-examples", "--eval", str(eval_path), "--source-eval", str(source_eval_path), "--out", str(cli_out)],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 2)
            self.assertIn('"source_confusions": 2', completed.stdout)
            self.assertIn('"release_gate_status": "blocked"', completed.stdout)
            self.assertIn("deepfake-lens-hard-example-report-v1", cli_out.read_text(encoding="utf-8"))

    def test_dataset_audit_split_robustness_registry_video_and_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "ai" / "flux"
            real_dir = root / "real" / "camera"
            ai_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            _write_rgb_png(ai_dir / "ai.png", 8, 8, lambda x, y: (255, 255, 255))
            _write_rgb_png(ai_dir / "ai_copy.png", 8, 8, lambda x, y: (255, 255, 255))
            _write_rgb_png(real_dir / "real.png", 8, 8, lambda x, y: (10, 20, 30))

            manifest = root / "manifest.json"
            write_manifest(root, manifest, include_fingerprints=True)
            self.assertIn("fingerprint", manifest.read_text(encoding="utf-8"))
            checksums = write_checksum_manifest(root, root / "checksums.sha256")
            self.assertEqual(checksums["version"], "deepfake-lens-checksum-manifest-v1")
            self.assertGreaterEqual(checksums["count"], 3)
            self.assertIn("real/camera/real.png", (root / "checksums.sha256").read_text(encoding="utf-8"))
            schema = ground_truth_schema()
            self.assertEqual(schema["version"], "deepfake-lens-ground-truth-schema-v1")
            self.assertIn("source_label", schema["recommended_fields"])
            schema_path = root / "schema.json"
            write_ground_truth_schema(schema_path)
            self.assertIn("ground-truth-schema-v1", schema_path.read_text(encoding="utf-8"))

            audit = audit_dataset(root)
            self.assertTrue(audit.duplicate_groups)
            self.assertTrue(audit.perceptual_duplicate_groups)
            self.assertIn("license_coverage", audit.metadata_coverage)
            self.assertIn("source_label_coverage", audit.metadata_coverage)
            fingerprint = perceptual_fingerprint(ai_dir / "ai.png")
            self.assertEqual(hamming_distance(fingerprint, perceptual_fingerprint(ai_dir / "ai_copy.png")), 0)
            audit_path = root / "audit.json"
            write_audit(root, audit_path)
            self.assertTrue(audit_path.exists())

            import_csv = root / "import.csv"
            import_csv.write_text(
                "path,label,split,source,generator,license\n"
                f"{(ai_dir / 'ai.png').relative_to(root)},ai,train,flux,flux,local-license\n"
                f"{(real_dir / 'real.png').relative_to(root)},real,train,camera,camera,local-license\n",
                encoding="utf-8",
            )
            imported = import_manifest(import_csv, root=root)
            self.assertEqual(imported["records"][0]["label"], "ai")
            self.assertEqual(imported["records"][0]["source_label"], "flux-bfl")
            imported_path = root / "imported.json"
            write_imported_manifest(import_csv, imported_path, root=root)
            self.assertIn("deepfake-lens-dataset-manifest-v3", imported_path.read_text(encoding="utf-8"))
            imported_summary, imported_records = load_dataset_manifest(imported_path)
            self.assertEqual(imported_summary.total, 2)
            self.assertEqual(len(imported_records), 2)
            self.assertEqual(imported_summary.source_labels["flux-bfl"], 1)
            self.assertEqual(imported_records[0].source_label, "flux-bfl")
            manifest_eval = evaluate_dataset(root, pixel_mode="off", manifest_path=imported_path)
            self.assertEqual(manifest_eval["dataset"]["total"], 2)
            self.assertEqual(manifest_eval["items"][0]["source_label"], "flux-bfl")
            manifest_calibration = calibrate_dataset(root, pixel_mode="off", manifest_path=imported_path)
            self.assertEqual(manifest_calibration["metrics"]["samples"], 2)
            self.assertEqual(manifest_calibration["manifest_path"], str(imported_path))
            manifest_benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[None], manifest_path=imported_path)
            self.assertEqual(manifest_benchmark["manifest_path"], str(imported_path))
            manifest_plan = build_neural_training_plan(root, output_dir=root / "manifest-training", manifest_path=imported_path)
            self.assertEqual(manifest_plan["summary"]["total"], 2)
            self.assertIn("source_label_counts", manifest_plan)

            provenance = build_provenance_report(root)
            self.assertEqual(provenance["version"], "dataset-provenance-report-v1")
            provenance_json = root / "provenance.json"
            provenance_html = root / "provenance.html"
            write_provenance_report(provenance_json, provenance)
            write_provenance_html(provenance_html, provenance)
            self.assertIn("Dataset Provenance", provenance_html.read_text(encoding="utf-8"))

            split = plan_dataset_splits(root, train_ratio=0.6, val_ratio=0.2, test_ratio=0.2, seed="fixture")
            self.assertEqual(split["summary"]["total"], 3)
            split_path = root / "split.json"
            write_split_plan(root, split_path, train_ratio=0.6, val_ratio=0.2, test_ratio=0.2, seed="fixture")
            self.assertTrue(split_path.exists())

            robust = build_robustness_plan(root)
            self.assertTrue(robust["transforms"])
            robust_path = root / "robust.json"
            write_robustness_plan(root, robust_path)
            self.assertTrue(robust_path.exists())
            robustness_eval = evaluate_robustness_dataset(root, pixel_mode="off")
            self.assertIn("robustness_transforms", robustness_eval)

            redteam = build_red_team_suite(root, manifest_path=manifest)
            self.assertEqual(redteam["version"], "deepfake-lens-red-team-suite-v1")
            self.assertEqual(redteam["scenario_count"], 6)
            self.assertTrue(any(row["key"] == "c2pa_tampered" for row in redteam["scenarios"]))
            self.assertIn("duplicate_groups", redteam["leakage_checks"])
            redteam_json = root / "redteam.json"
            redteam_md = root / "redteam.md"
            write_red_team_suite(redteam_json, root, manifest_path=manifest)
            write_red_team_suite_markdown(redteam_md, redteam)
            self.assertIn("deepfake-lens-red-team-suite-v1", redteam_json.read_text(encoding="utf-8"))
            self.assertIn("Red-Team Suite", redteam_md.read_text(encoding="utf-8"))

            registry = list_detector_candidates(focus="benchmark")
            self.assertGreaterEqual(registry["count"], 1)
            registry_path = root / "models.json"
            write_detector_registry(registry_path, focus="benchmark")
            self.assertIn("detector-registry-v1", registry_path.read_text(encoding="utf-8"))
            adapter_plan = build_adapter_plan("aide-iclr-2025", root / "aide.onnx")
            self.assertIn("validation_commands", adapter_plan)
            adapter_path = root / "adapter-plan.json"
            write_adapter_plan(adapter_path, "aide-iclr-2025", root / "aide.onnx")
            self.assertIn("detector-adapter-plan-v1", adapter_path.read_text(encoding="utf-8"))
            adapter_matrix = build_adapter_matrix(["aide-iclr-2025", "spai-cvpr-2025", "dual-path-2026"])
            self.assertEqual(adapter_matrix["count"], 3)
            adapter_matrix_path = root / "adapter-matrix.json"
            write_adapter_matrix(adapter_matrix_path, ["aide-iclr-2025", "spai-cvpr-2025"])
            self.assertIn("detector-adapter-matrix-v1", adapter_matrix_path.read_text(encoding="utf-8"))
            validation_suite = build_adapter_validation_suite(root, keys=["aide-iclr-2025", "spai-cvpr-2025"], checkpoint_dir=root)
            self.assertEqual(validation_suite["version"], "adapter-validation-suite-v1")
            self.assertIn("fail_closed_checks", validation_suite["candidates"][0])
            validation_path = root / "validation-suite.json"
            write_adapter_validation_suite(validation_path, root, keys=["aide-iclr-2025"], checkpoint_dir=root)
            self.assertIn("adapter-validation-suite-v1", validation_path.read_text(encoding="utf-8"))
            zero_shot = build_zero_shot_benchmark_plan(root, keys=["aide-iclr-2025", "clide-wacv-2026", "unigendet-2026"], checkpoint_dir=root, artifact_root=root / "zero-shot")
            self.assertEqual(zero_shot["version"], "external-detector-zero-shot-plan-v1")
            self.assertEqual(zero_shot["count"], 3)
            self.assertTrue(any(row["profile_status"] == "watchlist_only" for row in zero_shot["rows"]))
            self.assertIn("license_status", zero_shot["rows"][0])
            self.assertIn("asset_inventory", zero_shot["rows"][0])
            self.assertIn("speed_class", zero_shot["rows"][0])
            zero_shot_path = root / "zero-shot-plan.json"
            write_zero_shot_benchmark_plan(zero_shot_path, root, keys=["aide-iclr-2025"], checkpoint_dir=root, artifact_root=root / "zero-shot")
            self.assertIn("external-detector-zero-shot-plan-v1", zero_shot_path.read_text(encoding="utf-8"))
            profile_pack = write_profile_pack(root / "profiles", checkpoint_dir=root)
            self.assertEqual(profile_pack["version"], "model-profile-pack-v1")
            profile_keys = {profile["key"] for profile in profile_pack["profiles"]}
            self.assertIn("nonescape-2026", profile_keys)
            self.assertIn("dda-neurips-2025", profile_keys)
            self.assertIn("lida-cvpr-2026", profile_keys)
            self.assertIn("d3qe-iccv-2025", profile_keys)
            self.assertIn("dual-path-2026", profile_keys)
            self.assertIn("clide-wacv-2026", profile_keys)
            self.assertIn("community-forensics-vit-onnx", profile_keys)
            self.assertIn("bombek-siglip-dinov2-hf", profile_keys)
            self.assertTrue(all(profile["readiness"]["fail_closed"] for profile in profile_pack["profiles"]))
            self.assertTrue((root / "profiles" / "strong-open-detectors-stack.json").exists())
            self.assertTrue((root / "profiles" / "hf-local-cached-stack.json").exists())
            self.assertTrue((root / "profiles" / "source-attribution-lida-fsd-stack.json").exists())
            self.assertTrue((root / "profiles" / "ar-specialist-d3qe-stack.json").exists())
            self.assertTrue((root / "profiles" / "aide-spai-fsd-stack.json").exists())
            self.assertTrue((root / "profiles" / "aide-spai-dual-clide-stack.json").exists())

            audio_registry = list_detector_candidates(media="audio")
            audio_keys = {row["key"] for row in audio_registry["candidates"] if isinstance(row, dict)}
            self.assertIn("wavlm-deepfake-audio-forensics-hf", audio_keys)
            self.assertIn("deepfense-asv19-wavlm-aasist", audio_keys)
            self.assertIn("sonar-icml-2026", audio_keys)
            self.assertIn("audioseal-watermark", audio_keys)
            audio_profile = build_audio_runtime_profile("wavlm-deepfake-audio-forensics-hf")
            self.assertEqual(audio_profile["type"], "deepfake-lens-audio-model-v1")
            self.assertEqual(audio_profile["runtime"], "hf-audio-classification")
            self.assertTrue(audio_profile["local_files_only"])
            audio_profile_path = root / "audio-profile.json"
            write_audio_runtime_profile(audio_profile_path, "wavlm-deepfake-audio-forensics-hf")
            self.assertIn("deepfake-lens-audio-model-v1", audio_profile_path.read_text(encoding="utf-8"))
            audio_pack = write_audio_profile_pack(root / "audio-profiles")
            audio_pack_keys = {profile["key"] for profile in audio_pack["profiles"]}
            self.assertIn("deepfense-codecfake-wavlm-aasist", audio_pack_keys)
            self.assertIn("havic-cvpr-2026", audio_pack_keys)
            self.assertTrue(all(profile["readiness"]["fail_closed"] for profile in audio_pack["profiles"]))
            audio_adapter_plan = build_adapter_plan("deepfense-asv19-wavlm-aasist")
            self.assertIn("--audio-profile-out", audio_adapter_plan["profile_command"])
            self.assertIn("asset_inventory_schema", audio_adapter_plan)

            video = root / "clip.mp4"
            video.write_bytes(b"not a real video")
            plan = build_video_frame_plan(root, output_root=root / "frames")
            self.assertEqual(plan["count"], 1)
            video_plan = root / "video-plan.json"
            write_video_frame_plan(root, video_plan, frame_root=root / "frames")
            self.assertTrue(video_plan.exists())

            release = build_release_checklist(Path.cwd())
            self.assertTrue(release["entrypoint_present"])
            self.assertTrue(release["ready_for_local_smoke"])
            self.assertFalse(release["ready_for_model_release"])
            self.assertFalse(release["ready_for_source_attribution"])
            self.assertIn("profile_inventory_evidence", release)
            self.assertTrue(release["ready_for_local_first"])
            self.assertFalse(release["ready"])
            self.assertEqual(release["model_benchmark_evidence"]["claimable_rows"], 0)
            self.assertIn("source_attribution_evidence", release)
            self.assertIn("benchmark_artifact_checks", release)
            self.assertEqual(release["local_first_dependency_evidence"]["version"], "local-first-dependency-check-v1")
            self.assertTrue(any("source-robustness" in command for command in release["commands"]))
            self.assertEqual(release["missing_files"], [])
            pipx_check = build_pipx_install_check(Path.cwd())
            self.assertEqual(pipx_check["version"], "pipx-install-check-v1")
            pipx_path = root / "pipx.json"
            write_pipx_install_check(Path.cwd(), pipx_path)
            self.assertIn("pipx-install-check-v1", pipx_path.read_text(encoding="utf-8"))

    def test_release_profile_inventory_gate_fails_enabled_profiles_missing_source_license_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "artifacts" / "model-profiles"
            profile_dir.mkdir(parents=True)
            manifest = root / "artifacts" / "manifest.json"
            manifest.write_text(json.dumps({"version": "fixture-manifest-v1"}), encoding="utf-8")
            profile = build_runtime_profile("aide-iclr-2025", root / "aide.onnx", runtime="onnx")
            profile["enabled"] = True
            profile["source_url"] = ""
            profile["license"] = {"status": "", "source_url": ""}
            profile["checkpoint_sha256"] = ""
            (profile_dir / "aide-runtime-profile.json").write_text(json.dumps(profile), encoding="utf-8")

            profile_inventory_evidence = getattr(release_module, "_profile_inventory_evidence", None)
            self.assertIsNotNone(profile_inventory_evidence, "_profile_inventory_evidence must validate enabled runtime profile metadata")
            assert profile_inventory_evidence is not None
            evidence = profile_inventory_evidence(root)

            self.assertFalse(evidence["ready"])
            self.assertEqual(evidence["enabled_profiles"], 1)
            self.assertIn("missing required field: url", "\n".join(str(blocker) for blocker in evidence["blockers"]))
            self.assertIn("missing required field: license", "\n".join(str(blocker) for blocker in evidence["blockers"]))
            self.assertIn("missing required field: checksum_sha256", "\n".join(str(blocker) for blocker in evidence["blockers"]))
            bundle = write_release_bundle(Path.cwd(), root / "bundle")
            self.assertEqual(bundle["version"], "release-artifact-bundle-v1")

            release_root = root / "release-root"
            release_artifacts = release_root / "artifacts"
            release_artifacts.mkdir(parents=True)
            holdout_report = release_artifacts / "holdout-report.json"
            holdout_report.write_text(
                json.dumps(
                    {
                        "version": "holdout-calibration-report-v1",
                        "root": str(root),
                        "manifest_path": str(manifest),
                        "calibration_split": ["val"],
                        "test_split": ["test"],
                        "test_evaluation": {
                            "threshold": 52,
                            "threshold_source": "holdout_calibration",
                            "metrics": {
                                "samples": 200,
                                "true_positive": 90,
                                "false_positive": 10,
                                "true_negative": 90,
                                "false_negative": 10,
                                "recall": 0.9,
                                "false_positive_rate": 0.1,
                                "auroc": 0.8,
                                "average_precision": 0.8,
                            },
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            claim_policy = release_artifacts / "claim-policy.json"
            claim_payload = write_claim_policy_report(claim_policy, holdout_report_path=holdout_report)
            claim_hash = claim_payload["claim_strength"]["evidence_basis"]["artifact_sha256"]["eval:holdout_report"]
            release_bundle_dir = release_artifacts / "claim-strength" / "release"
            release_bundle_dir.mkdir(parents=True)
            bundle_manifest = release_bundle_dir / "sha256-manifest.json"
            bundle_manifest.write_text(
                json.dumps({"version": "deepfake-lens-claim-artifact-bundle-v1", "artifacts": [{"name": "holdout-report.json", "sha256": "wrong"}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            mismatch = _claim_strength_evidence(release_root)
            self.assertIn("claim-strength bundle hash mismatch for eval:holdout_report", mismatch["blockers"])

            bundle_manifest.write_text(
                json.dumps({"version": "deepfake-lens-claim-artifact-bundle-v1", "artifacts": [{"name": "holdout-report.json", "sha256": claim_hash}]}, ensure_ascii=False),
                encoding="utf-8",
            )
            missing_artifact = _claim_strength_evidence(release_root)
            self.assertIn("claim-strength bundle artifact missing for eval:holdout_report: holdout-report.json", missing_artifact["blockers"])

            (release_bundle_dir / "holdout-report.json").write_bytes(holdout_report.read_bytes())
            matched = _claim_strength_evidence(release_root)
            self.assertTrue(matched["ready"])

            expired_payload = json.loads(claim_policy.read_text(encoding="utf-8"))
            expired_payload["claim_strength"]["expires_at"] = "2000-01-01"
            claim_policy.write_text(json.dumps(expired_payload, ensure_ascii=False), encoding="utf-8")
            expired = _claim_strength_evidence(release_root)
            self.assertIn("claim_strength is expired or missing expires_at", expired["blockers"])

    def test_video_frame_manifest_eval_and_video_level_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_video = root / "test" / "ai" / "sora" / "fake.mp4"
            real_video = root / "test" / "real" / "camera" / "real.mp4"
            fake_video.parent.mkdir(parents=True)
            real_video.parent.mkdir(parents=True)
            fake_video.write_bytes(b"synthetic video placeholder")
            real_video.write_bytes(b"real video placeholder")

            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root)
            self.assertEqual(plan["count"], 2)
            self.assertTrue(any(item["label"] == "ai" for item in plan["items"]))
            self.assertTrue(any(item["label"] == "real" for item in plan["items"]))

            score_map = {}
            for item in plan["items"]:
                frame_dir = Path(str(item["frame_dir"]))
                frame_dir.mkdir(parents=True)
                label = str(item["label"])
                for index in range(1, 3):
                    frame = frame_dir / f"frame-{index:06d}.png"
                    if label == "ai":
                        _write_rgb_png(frame, 8, 8, lambda x, y: (255, 240, 235))
                        score_map[str(frame)] = 0.90
                    else:
                        _write_rgb_png(frame, 8, 8, lambda x, y: (10, 20, 30))
                        score_map[str(frame)] = 0.10

            manifest = build_video_frame_manifest(plan)
            self.assertEqual(manifest["summary"]["total"], 4)
            self.assertEqual(manifest["summary"]["positive"], 2)
            self.assertEqual(manifest["summary"]["negative"], 2)
            self.assertTrue(any(record["video_path"].endswith(".mp4") for record in manifest["records"]))
            manifest_path = root / "video-frame-manifest.json"
            write_video_frame_manifest(manifest_path, plan)
            self.assertIn("video-frames", manifest_path.read_text(encoding="utf-8"))

            profile_path = root / "video-score-map.json"
            profile_path.write_text(json.dumps({"name": "fixture frame detector", "score_map": score_map}), encoding="utf-8")
            eval_payload = evaluate_dataset(
                frame_root,
                pixel_mode="off",
                model_path=profile_path,
                manifest_path=manifest_path,
                threshold_override=50,
            )
            self.assertEqual(eval_payload["metrics"]["true_positive"], 2)
            self.assertIn("sora", eval_payload["per_generator_calibration"])

            report = build_video_detection_report(plan, eval_payload, threshold=50)
            self.assertEqual(report["metrics"]["true_positive"], 1)
            self.assertEqual(report["metrics"]["true_negative"], 1)
            self.assertEqual(report["frame_count"], 4)
            report_path = root / "video-report.json"
            write_video_detection_report(report_path, plan, eval_payload, threshold=50)
            self.assertIn("video-detection-report-v1", report_path.read_text(encoding="utf-8"))
            fake_report = next(video for video in report["videos"] if video["label"] == "ai")
            self.assertGreaterEqual(fake_report["timeline"]["top_k_mean_score"], 50)
            self.assertGreaterEqual(fake_report["timeline"]["suspicious_frame_count"], 1)
            self.assertIsNotNone(fake_report["top_frames"][0]["timestamp_seconds"])
            self.assertIn("temporal_motion", fake_report)

    def test_video_report_records_sampling_hashes_metadata_profile_scores_and_limitations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_video = root / "test" / "ai" / "sora" / "fake.mp4"
            real_video = root / "test" / "real" / "camera" / "real.mp4"
            fake_video.parent.mkdir(parents=True)
            real_video.parent.mkdir(parents=True)
            fake_video.write_bytes(b"synthetic video placeholder")
            real_video.write_bytes(b"real video placeholder")

            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root, sample_every_seconds=1.5)
            self.assertEqual(plan["sampling_policy"]["sample_every_seconds"], 1.5)
            score_map = {}
            expected_hashes = set()
            for item in plan["items"]:
                frame_dir = Path(str(item["frame_dir"]))
                frame_dir.mkdir(parents=True)
                label = str(item["label"])
                for index in range(1, 3):
                    frame = frame_dir / f"frame-{index:06d}.png"
                    if label == "ai":
                        _write_rgb_png(frame, 8, 8, lambda x, y: (255, 240, 235))
                        score_map[str(frame)] = {"score": 90, "profile": "video-fixture-detector", "source": "sora"}
                    else:
                        _write_rgb_png(frame, 8, 8, lambda x, y: (10, 20, 30))
                        score_map[str(frame)] = {"score": 10, "profile": "video-fixture-detector", "source": "camera"}
                    expected_hashes.add(file_sha256(frame))

            manifest_path = root / "video-frame-manifest.json"
            manifest = write_video_frame_manifest(manifest_path, plan)
            self.assertTrue({record["frame_sha256"] for record in manifest["records"]}.issubset(expected_hashes))
            self.assertTrue(all("sample_timestamp_seconds" in record for record in manifest["records"]))
            self.assertTrue(all(record["sampling_policy"]["strategy"] == "fixed_interval_ffmpeg_fps" for record in manifest["records"]))

            profile_path = root / "video-score-map.json"
            profile_path.write_text(json.dumps({"name": "fixture frame detector", "candidate_key": "video-fixture", "score_map": score_map}), encoding="utf-8")
            eval_payload = evaluate_dataset(
                frame_root,
                pixel_mode="off",
                model_path=profile_path,
                manifest_path=manifest_path,
                threshold_override=50,
            )
            report = build_video_detection_report(plan, eval_payload, threshold=50)
            fake_report = next(video for video in report["videos"] if video["label"] == "ai")
            real_report = next(video for video in report["videos"] if video["label"] == "real")

            self.assertEqual(report["sampling_policy"]["sample_every_seconds"], 1.5)
            self.assertEqual(fake_report["evidence_class"], "generated_video")
            self.assertEqual(real_report["evidence_class"], "real_video")
            self.assertEqual(fake_report["sampled_timestamps"], [0.0, 1.5])
            self.assertTrue(set(fake_report["frame_hashes"]).issubset(expected_hashes))
            self.assertIn("metadata_anomalies", fake_report)
            self.assertEqual(fake_report["profile_scores"][0]["profile"], "fixture frame detector")
            self.assertIn("limitations", fake_report)
            self.assertIn("frame_sha256", fake_report["top_frames"][0])

    def test_video_cli_writes_manifest_eval_and_report_with_sampling_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_video = root / "test" / "ai" / "sora" / "fake.mp4"
            real_video = root / "test" / "real" / "camera" / "real.mp4"
            fake_video.parent.mkdir(parents=True)
            real_video.parent.mkdir(parents=True)
            fake_video.write_bytes(b"synthetic video placeholder")
            real_video.write_bytes(b"real video placeholder")

            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root, sample_every_seconds=1.25)
            score_map = {}
            expected_hashes = set()
            for item in plan["items"]:
                frame_dir = Path(str(item["frame_dir"]))
                frame_dir.mkdir(parents=True)
                label = str(item["label"])
                for index in range(1, 3):
                    frame = frame_dir / f"frame-{index:06d}.png"
                    if label == "ai":
                        _write_rgb_png(frame, 8, 8, lambda x, y: (250, 235, 240))
                        score_map[str(frame)] = 88
                    else:
                        _write_rgb_png(frame, 8, 8, lambda x, y: (20, 30, 40))
                        score_map[str(frame)] = 8
                    expected_hashes.add(file_sha256(frame))

            profile_path = root / "video-score-map.json"
            profile_path.write_text(json.dumps({"name": "fixture cli detector", "candidate_key": "video-cli", "score_map": score_map}), encoding="utf-8")
            plan_out = root / "video-plan.json"
            manifest_out = root / "video-frame-manifest.json"
            eval_out = root / "video-frame-eval.json"
            report_out = root / "video-report.json"

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                exit_code = cli_main(
                    [
                        "video",
                        str(root),
                        "--out",
                        str(plan_out),
                        "--frame-root",
                        str(frame_root),
                        "--sample-every",
                        "1.25",
                        "--manifest-out",
                        str(manifest_out),
                        "--eval-out",
                        str(eval_out),
                        "--video-report-out",
                        str(report_out),
                        "--pixel",
                        "off",
                        "--model-path",
                        str(profile_path),
                        "--threshold",
                        "50",
                    ]
                )

            self.assertEqual(exit_code, 0)
            self.assertTrue(plan_out.exists())
            self.assertTrue(manifest_out.exists())
            self.assertTrue(eval_out.exists())
            report = json.loads(report_out.read_text(encoding="utf-8"))
            fake_report = next(video for video in report["videos"] if video["label"] == "ai")

            self.assertEqual(report["sampling_policy"]["sample_every_seconds"], 1.25)
            self.assertEqual(report["metrics"]["samples"], 2)
            self.assertEqual(fake_report["sampled_timestamps"], [0.0, 1.25])
            self.assertTrue(set(fake_report["frame_hashes"]).issubset(expected_hashes))
            self.assertEqual(fake_report["profile_scores"][0]["profile"], "fixture cli detector")

    def test_video_report_marks_unreadable_video_without_frames_as_unsupported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            corrupt = root / "test" / "ai" / "broken" / "clip.mp4"
            corrupt.parent.mkdir(parents=True)
            corrupt.write_bytes(b"not a decodable video")

            plan = build_video_frame_plan(root, output_root=root / "frames")
            report = build_video_detection_report(plan, {"threshold": 67, "items": [], "metrics": {"samples": 0}}, threshold=67)
            row = report["videos"][0]

            self.assertEqual(row["predicted"], "unsupported")
            self.assertEqual(row["evidence_class"], "unsupported")
            self.assertEqual(report["metrics"]["samples"], 0)
            self.assertTrue(any("No extracted frames" in limitation for limitation in row["limitations"]))

    def test_video_runtime_profiles_declare_video_contract_and_manifest_benchmark(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key in ("dfd-video-clip-vit-hf", "stall-video-2026"):
                profile = build_runtime_profile(key, root / f"{key}.pth")
                contract = profile["profile_contract"]

                self.assertEqual(contract["input_format"]["media"], "video")
                self.assertIn(".mp4", contract["input_format"]["supported_extensions"])
                self.assertEqual(contract["input_format"]["sampling"]["strategy"], "bounded_frame_or_clip_sampling")
                self.assertIn("sampled_timestamps", contract["output_schema"]["required_fields"])
                self.assertEqual(contract["fail_closed_code"], "optional_dependency_missing")

            fake_video = root / "test" / "ai" / "sora" / "fake.mp4"
            real_video = root / "test" / "real" / "camera" / "real.mp4"
            fake_video.parent.mkdir(parents=True)
            real_video.parent.mkdir(parents=True)
            fake_video.write_bytes(b"synthetic video placeholder")
            real_video.write_bytes(b"real video placeholder")
            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root)
            score_map = {}
            for item in plan["items"]:
                frame_dir = Path(str(item["frame_dir"]))
                frame_dir.mkdir(parents=True)
                label = str(item["label"])
                for index in range(1, 3):
                    frame = frame_dir / f"frame-{index:06d}.png"
                    if label == "ai":
                        _write_rgb_png(frame, 8, 8, lambda x, y: (255, 240, 235))
                        score_map[str(frame)] = 90
                    else:
                        _write_rgb_png(frame, 8, 8, lambda x, y: (10, 20, 30))
                        score_map[str(frame)] = 10
            manifest_path = root / "video-frame-manifest.json"
            write_video_frame_manifest(manifest_path, plan)
            profile_path = root / "video-score-map.json"
            profile_path.write_text(json.dumps({"name": "fixture frame detector", "candidate_key": "video-fixture", "score_map": score_map}), encoding="utf-8")

            benchmark = run_benchmark(frame_root, pixel_modes=["off"], model_paths=[profile_path], manifest_path=manifest_path)
            row = next(item for item in benchmark["rows"] if item.get("model_path"))

            self.assertEqual(benchmark["manifest_path"], str(manifest_path))
            self.assertEqual(row["profile_id"], "video-fixture")
            self.assertEqual(row["samples"], 4)
            self.assertIn("false_negative_rate", row)
            self.assertIn("hard_examples", row)

    def test_video_temporal_motion_signal_can_lift_generated_like_sequence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "test" / "ai" / "smooth-video" / "generated.mp4"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"synthetic video placeholder")

            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root)
            frame_dir = Path(str(plan["items"][0]["frame_dir"]))
            frame_dir.mkdir(parents=True)
            score_map = {}
            for index, base in enumerate((80, 81, 82, 83), start=1):
                frame = frame_dir / f"frame-{index:06d}.png"
                _write_rgb_png(frame, 16, 16, lambda x, y, value=base: (value + (x % 2), value + (y % 2), value))
                score_map[str(frame)] = 0.18

            manifest_path = root / "video-frame-manifest.json"
            write_video_frame_manifest(manifest_path, plan)
            profile_path = root / "low-frame-score.json"
            profile_path.write_text(json.dumps({"name": "low frame detector", "score_map": score_map}), encoding="utf-8")
            eval_payload = evaluate_dataset(
                frame_root,
                pixel_mode="off",
                model_path=profile_path,
                manifest_path=manifest_path,
                threshold_override=67,
            )

            report = build_video_detection_report(plan, eval_payload, threshold=67)

            row = report["videos"][0]
            self.assertLess(row["frame_score"], 67)
            self.assertGreaterEqual(row["temporal_motion_score"], 67)
            self.assertEqual(row["predicted"], "ai")
            self.assertEqual(report["metrics"]["true_positive"], 1)
            self.assertTrue(row["temporal_motion"]["signals"])

    def test_video_high_raw_pixel_score_is_diagnostic_only_without_temporal_support(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "test" / "ai" / "pixel-strong-video" / "generated.mp4"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"synthetic video placeholder")

            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root)
            frame_dir = Path(str(plan["items"][0]["frame_dir"]))
            frame_dir.mkdir(parents=True)
            frame = frame_dir / "frame-000001.png"
            _write_rgb_png(frame, 8, 8, lambda x, y: (255, 240, 235))
            manifest = build_video_frame_manifest(plan)
            eval_payload = {
                "threshold": 67,
                "items": [
                    {
                        "path": str(Path(str(frame_dir.name)) / frame.name),
                        "label": "ai",
                        "score": 47,
                        "pixel_score": 72,
                    }
                ],
                "metrics": {"samples": 1},
            }

            report = build_video_detection_report(plan, eval_payload, threshold=67)

            row = report["videos"][0]
            self.assertEqual(manifest["summary"]["positive"], 1)
            self.assertEqual(row["frame_score"], 47)
            self.assertEqual(row["frame_pixel_score"], 72)
            self.assertEqual(row["high_raw_pixel_score"], 72)
            self.assertEqual(row["predicted"], "real")
            self.assertEqual(report["metrics"]["false_negative"], 1)

    def test_video_temporal_motion_signal_handles_near_static_generated_sequence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "test" / "ai" / "near-static-video" / "generated.mp4"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"synthetic video placeholder")

            frame_root = root / "frames"
            plan = build_video_frame_plan(root, output_root=frame_root)
            frame_dir = Path(str(plan["items"][0]["frame_dir"]))
            frame_dir.mkdir(parents=True)
            score_map = {}
            for index, base in enumerate((80, 80, 81, 81, 80), start=1):
                frame = frame_dir / f"frame-{index:06d}.png"
                _write_rgb_png(frame, 16, 16, lambda x, y, value=base: (value, value, value))
                score_map[str(frame)] = 0.12

            manifest_path = root / "video-frame-manifest.json"
            write_video_frame_manifest(manifest_path, plan)
            profile_path = root / "low-frame-score.json"
            profile_path.write_text(json.dumps({"name": "low frame detector", "score_map": score_map}), encoding="utf-8")
            eval_payload = evaluate_dataset(
                frame_root,
                pixel_mode="off",
                model_path=profile_path,
                manifest_path=manifest_path,
                threshold_override=67,
            )

            report = build_video_detection_report(plan, eval_payload, threshold=67)

            row = report["videos"][0]
            self.assertLess(row["frame_score"], 67)
            self.assertGreaterEqual(row["temporal_motion_score"], 67)
            self.assertEqual(row["predicted"], "ai")
            self.assertTrue(any("near-static" in signal for signal in row["temporal_motion"]["signals"]))

    def test_video_plan_uses_source_sidecar_for_generator_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            video = root / "test" / "ai" / "neutral-folder" / "clip.mp4"
            video.parent.mkdir(parents=True)
            video.write_bytes(b"video placeholder")
            video.with_suffix(video.suffix + ".source.json").write_text(
                json.dumps(
                    {
                        "tool": "Seedance_2",
                        "provider": "ByteDance",
                        "source_label": "bytedance-seedance",
                        "source_family": "image-video-generator",
                        "source_confidence": "high",
                    }
                ),
                encoding="utf-8",
            )

            plan = build_video_frame_plan(root, output_root=root / "frames")

            self.assertEqual(plan["count"], 1)
            item = plan["items"][0]
            self.assertEqual(item["generator"], "Seedance_2")
            self.assertEqual(item["source_label"], "bytedance-seedance")
            self.assertEqual(item["source_family"], "image-video-generator")

    def test_case_report_records_hashes_evidence_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "ai" / "stable-diffusion" / "sample.png"
            image.parent.mkdir(parents=True)
            _write_png_with_text(
                image,
                "parameters",
                "prompt: ocean city\nSteps: 30, Sampler: DPM++ 2M, CFG scale: 7, Seed: 1234, Model hash: abc123",
            )

            artifact_root = root / "artifacts"
            payload = build_case_report(image, artifact_root=artifact_root, pixel_mode="off", threshold=50)
            self.assertEqual(payload["version"], "deepfake-lens-case-report-v1")
            self.assertIn("claim_strength", payload)
            self.assertIn("claim_strength_level", payload["verdict"])
            self.assertIn("claim_level", payload["verdict"])
            self.assertIn("evidence_basis", payload["verdict"])
            self.assertIn("limitations", payload["verdict"])
            self.assertIn("recommended_wording", payload["verdict"])
            self.assertEqual(payload["analysis"]["threshold"], 50)
            self.assertEqual(payload["target"]["sha256"], file_sha256(image))
            self.assertEqual(build_path_fingerprint(image)["sha256"], payload["target"]["sha256"])
            self.assertIn(payload["verdict"]["label"], {"likely_ai_or_manipulated", "suspicious", "verified_provenance"})
            self.assertTrue(any(card["category"] == "metadata" for card in payload["evidence_cards"]))
            self.assertTrue(Path(payload["reproducibility"]["path"]).exists())

            json_path = artifact_root / "case.json"
            md_path = artifact_root / "case.md"
            html_path = artifact_root / "case.html"
            write_case_report_json(json_path, payload)
            write_case_report_markdown(md_path, payload)
            write_case_report_html(html_path, payload)
            self.assertIn("SHA-256", md_path.read_text(encoding="utf-8"))
            self.assertIn("Deepfake Lens Evidence Report", html_path.read_text(encoding="utf-8"))

            bounded = build_case_report(image, artifact_root=root / "bounded-artifacts", pixel_mode="off", threshold=500)
            self.assertEqual(bounded["analysis"]["threshold"], 101)

    def test_case_report_records_hashes_and_evidence_package(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")

        with tempfile.TemporaryDirectory() as tmp:
            artifact_root = Path(tmp) / "case-artifacts"

            with _blocked_outbound_network_attempts() as attempts:
                payload = build_case_report(fixture, artifact_root=artifact_root, pixel_mode="off", threshold=50)

            self.assertEqual(attempts, [])
            self.assertEqual(payload["target"]["sha256"], build_path_fingerprint(fixture)["sha256"])
            self.assertEqual(payload["source_media_policy"]["mode"], "hashes_only")
            self.assertEqual(payload["source_media_policy"]["copied_originals"], [])
            self.assertFalse((artifact_root / "original-media").exists())
            self.assertTrue(Path(payload["reproducibility"]["path"]).is_file())

    def test_case_report_package_baseline_records_fixture_hashes_without_source_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "fixture"
            fixture.mkdir()
            fixture_files = (
                fixture / "README.md",
                fixture / "notes.txt",
                fixture / "sample.png",
            )
            fixture_files[0].write_text("owned case-report fixture\n", encoding="utf-8")
            fixture_files[1].write_text("As an AI language model, I can help.\n", encoding="utf-8")
            _write_rgb_png(fixture_files[2], 8, 8, lambda x, y: (10, 20, 30))

            artifact_root = root / "case-artifacts"

            payload = build_case_report(fixture, artifact_root=artifact_root, pixel_mode="off", threshold=50)

            self.assertEqual(payload["target"]["sha256"], build_path_fingerprint(fixture)["sha256"])
            artifact_names = {path.name for path in artifact_root.iterdir()}
            self.assertIn("repro.json", artifact_names)
            self.assertIn("scan.json", artifact_names)
            self.assertIn("video-report.json", artifact_names)
            self.assertIn("video-frame-manifest.json", artifact_names)
            self.assertIn("video-frame-eval.json", artifact_names)
            self.assertIn("frames", artifact_names)
            repro = json.loads((artifact_root / "repro.json").read_text(encoding="utf-8"))
            self.assertEqual(repro["inputs"][0]["kind"], "directory")
            self.assertEqual(repro["inputs"][0]["file_count"], len(fixture_files))
            self.assertTrue(repro["inputs"][0]["sha256"])
            self.assertFalse((artifact_root / "original-media").exists())

    def test_evidence_package_excludes_source_media_by_default(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            default_payload = build_case_report(fixture, artifact_root=root / "default", pixel_mode="off", threshold=50)
            default_repro = json.loads((root / "default" / "repro.json").read_text(encoding="utf-8"))

            self.assertEqual(default_payload["source_media_policy"]["include_original_media"], False)
            self.assertEqual(default_payload["source_media_policy"]["mode"], "hashes_only")
            self.assertEqual(default_payload["source_media_policy"]["copied_originals"], [])
            self.assertTrue(default_repro["inputs"][0]["sha256"])
            self.assertTrue(default_repro["artifacts"][0]["sha256"])
            self.assertNotIn("original-media", default_repro["artifacts"][0]["path"])
            self.assertFalse((root / "default" / "original-media" / "README.md").exists())

    def test_evidence_package_includes_source_media_only_with_explicit_flag(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            included_payload = build_case_report(fixture, artifact_root=root / "included", pixel_mode="off", threshold=50, include_original_media=True)
            included_repro = json.loads((root / "included" / "repro.json").read_text(encoding="utf-8"))

            self.assertEqual(included_payload["source_media_policy"]["include_original_media"], True)
            self.assertEqual(included_payload["source_media_policy"]["mode"], "copied_to_artifact_root")
            self.assertEqual(included_payload["source_media_policy"]["copied_originals"][0]["relative_path"], "README.md")
            self.assertTrue(any(record["path"].endswith("original-media") for record in included_repro["artifacts"]))
            self.assertTrue((root / "included" / "original-media" / "README.md").is_file())

    def test_report_cli_copies_source_files_only_with_explicit_flag(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            default_artifacts = root / "default"
            included_artifacts = root / "included"

            default_exit = cli_main(
                [
                    "report",
                    str(fixture),
                    "--artifact-root",
                    str(default_artifacts),
                    "--out",
                    str(root / "default.json"),
                    "--pixel",
                    "off",
                ]
            )
            included_exit = cli_main(
                [
                    "report",
                    str(fixture),
                    "--artifact-root",
                    str(included_artifacts),
                    "--out",
                    str(root / "included.json"),
                    "--pixel",
                    "off",
                    "--include-original-media",
                ]
            )

            self.assertEqual(default_exit, 0)
            self.assertEqual(included_exit, 0)
            self.assertFalse((default_artifacts / "original-media" / "README.md").exists())
            self.assertTrue((included_artifacts / "original-media" / "README.md").is_file())

    def test_case_report_handles_video_frames_and_score_map_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = root / "cases"
            fake_video = cases / "test" / "ai" / "sora" / "fake.mp4"
            real_video = cases / "test" / "real" / "camera" / "real.mp4"
            fake_video.parent.mkdir(parents=True)
            real_video.parent.mkdir(parents=True)
            fake_video.write_bytes(b"fake video placeholder")
            real_video.write_bytes(b"real video placeholder")

            artifact_root = root / "artifacts"
            frame_root = artifact_root / "frames"
            plan = build_video_frame_plan(cases, output_root=frame_root, sample_every_seconds=1.5)
            score_map = {}
            for item in plan["items"]:
                frame_dir = Path(str(item["frame_dir"]))
                frame_dir.mkdir(parents=True)
                label = str(item["label"])
                for index in range(1, 4):
                    frame = frame_dir / f"frame-{index:06d}.png"
                    if label == "ai" and index >= 2:
                        _write_rgb_png(frame, 8, 8, lambda x, y: (245, 240, 235))
                        score_map[str(frame.resolve())] = {"score": 0.92, "source": "sora", "source_confidence": 0.84}
                    else:
                        _write_rgb_png(frame, 8, 8, lambda x, y: (12, 24, 36))
                        score_map[str(frame.resolve())] = 0.12

            profile = root / "frame-score-map.json"
            profile.write_text(json.dumps({"name": "case video fixture", "score_map": score_map}), encoding="utf-8")
            payload = build_case_report(
                cases,
                artifact_root=artifact_root,
                pixel_mode="off",
                model_path=profile,
                video_sample_seconds=1.5,
                threshold=50,
                extract_videos=False,
            )

            self.assertEqual(payload["video"]["report"]["metrics"]["true_positive"], 1)
            self.assertEqual(payload["video"]["report"]["metrics"]["true_negative"], 1)
            fake_row = next(video for video in payload["video"]["report"]["videos"] if video["label"] == "ai")
            self.assertEqual(fake_row["timeline"]["suspicious_frame_count"], 2)
            self.assertEqual(fake_row["timeline"]["first_suspicious_timestamp_seconds"], 1.5)
            self.assertTrue(any(card["category"] == "video" for card in payload["evidence_cards"]))
            self.assertTrue(Path(payload["artifacts"]["repro_artifact"]).exists())

    def test_case_report_preserves_scan_rows_when_frame_eval_manifest_is_unusable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cases = root / "cases"
            fake_video = cases / "test" / "ai" / "sora" / "fake.mp4"
            fake_video.parent.mkdir(parents=True)
            fake_video.write_bytes(b"fake video placeholder")

            artifact_root = root / "artifacts"
            frame_root = artifact_root / "frames"
            plan = build_video_frame_plan(cases, output_root=frame_root, sample_every_seconds=1.0)
            for item in plan["items"]:
                frame_dir = Path(str(item["frame_dir"]))
                frame_dir.mkdir(parents=True)
                _write_rgb_png(frame_dir / "frame-000001.png", 8, 8, lambda x, y: (250, 244, 238))

            with patch("deepfake_lens.case_report.evaluate_dataset", side_effect=ValueError("manifest unavailable")):
                payload = build_case_report(
                    cases,
                    artifact_root=artifact_root,
                    pixel_mode="fast",
                    video_sample_seconds=1.0,
                    threshold=50,
                    extract_videos=False,
                )

            video_report = payload["video"]["report"]
            self.assertEqual(payload["video"]["plan_count"], 1)
            self.assertEqual(video_report["videos"][0]["frame_count"], 1)
            self.assertIn("manifest unavailable", (artifact_root / "video-frame-eval.json").read_text(encoding="utf-8"))

    def test_scan_dedupe_skips_large_files_and_optional_runtime_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("As an AI language model, I can help.", encoding="utf-8")
            (root / "b.txt").write_text("As an AI language model, I can help.", encoding="utf-8")
            (root / "big.txt").write_text("x" * 2048, encoding="utf-8")

            summary, items = scan_directory(root, dedupe=True, max_file_bytes=1024)

            self.assertEqual(summary.total, 3)
            self.assertEqual(summary.duplicates, 1)
            self.assertEqual(summary.skipped, 1)
            self.assertTrue(any(item.duplicate_of in {"a.txt", "b.txt"} for item in items))

            hash_db = root / "hash-db.json"
            first_summary, _ = scan_directory(root, dedupe=True, hash_db_path=hash_db, max_file_bytes=1024)
            second_summary, _ = scan_directory(root, dedupe=True, hash_db_path=hash_db, max_file_bytes=1024)
            self.assertGreaterEqual(first_summary.duplicates, 1)
            self.assertGreaterEqual(second_summary.duplicates, 2)
            self.assertTrue(hash_db.exists())

            image = root / "image.png"
            _write_rgb_png(image, 8, 8, lambda x, y: (255, 255, 255))
            model = root / "detector.onnx"
            model.write_bytes(b"not an onnx model")
            item = analyze_file(image, root=root, model_path=model)
            assert item.result is not None
            assert item.result.model_analysis is not None
            self.assertFalse(item.result.model_analysis.available)

    def test_external_command_stack_ocr_calibration_and_temporal_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "train" / "ai" / "flux"
            real_dir = root / "train" / "real" / "camera"
            ai_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            ai_image = ai_dir / "frame-000001.png"
            real_image = real_dir / "frame-000002.png"
            _write_rgb_png(ai_image, 8, 8, lambda x, y: (240, 240, 240))
            _write_rgb_png(real_image, 8, 8, lambda x, y: (20, 30, 40))

            runner = root / "runner.py"
            runner.write_text(
                "import json, sys\n"
                "from pathlib import Path\n"
                "Path(sys.argv[2]).write_text(json.dumps({"
                "'score': 0.88, 'source': 'flux', 'source_confidence': 0.91, 'source_scores': {'flux': 0.91}"
                "}), encoding='utf-8')\n",
                encoding="utf-8",
            )
            command_profile = root / "command-profile.json"
            command_profile.write_text(
                json.dumps(
                    {
                        "type": "deepfake-lens-runtime-profile-v1",
                        "name": "command fixture",
                        "runtime": "external-command",
                        "allow_external_command": True,
                        "command_template": f"{sys.executable} runner.py {{image}} {{output_json}}",
                    }
                ),
                encoding="utf-8",
            )

            item = analyze_file(ai_image, root=root, model_path=command_profile)
            assert item.result is not None
            assert item.result.model_analysis is not None
            self.assertTrue(item.result.model_analysis.available)
            self.assertEqual(item.result.model_analysis.score, 88)
            self.assertEqual(item.result.source_attribution_label, "flux")
            self.assertEqual(item.result.content_class, "ai_generated")

            profile_check = validate_model_profile(command_profile, root)
            self.assertTrue(profile_check["available"])
            profile_check_path = root / "profile-check.json"
            write_model_profile_check(profile_check_path, command_profile, root)
            self.assertIn("model-profile-check-v1", profile_check_path.read_text(encoding="utf-8"))

            fsd_profile = build_runtime_profile("fsd-cvpr-2025", runtime="fsd")
            fsd_path = root / "fsd-profile.json"
            fsd_path.write_text(json.dumps(fsd_profile), encoding="utf-8")
            fsd_check = validate_model_profile(fsd_path, ai_image)
            self.assertEqual(fsd_check["version"], "model-profile-check-v1")
            if not fsd_check["available"]:
                self.assertIn("FSD", str(fsd_check["detail"]))

            hf_profile = build_runtime_profile("bombek-siglip-dinov2-hf", runtime="huggingface-image-classification")
            hf_profile_path = root / "hf-profile.json"
            hf_profile_path.write_text(json.dumps(hf_profile), encoding="utf-8")
            hf_check = validate_model_profile(hf_profile_path, ai_image)
            self.assertEqual(hf_check["version"], "model-profile-check-v1")
            if not hf_check["available"]:
                self.assertIn("Hugging Face", str(hf_check["detail"]))

            onnx_profile = build_runtime_profile("ai-source-detector-onnx", root / "ai-source-detector.onnx")
            self.assertEqual(onnx_profile["positive_indices"], [0, 1, 2, 4])
            self.assertEqual(onnx_profile["negative_indices"], [3])
            self.assertEqual(onnx_profile["output_labels"][3], "real")
            onnx_path = root / "ai-source-profile.json"
            onnx_path.write_text(json.dumps(onnx_profile), encoding="utf-8")
            (root / "ai-source-detector.onnx").write_bytes(b"mock")
            with patch("deepfake_lens.model_adapter._preprocess_image", return_value="pixels"), patch(
                "deepfake_lens.model_adapter._run_onnx",
                return_value=[2.0, 0.0, 1.0, -1.0, 0.5],
            ):
                onnx_result = analyze_external_model(ai_image, onnx_path)
            assert onnx_result is not None
            self.assertTrue(onnx_result.available)
            self.assertGreaterEqual(onnx_result.score, 90)
            self.assertEqual(onnx_result.source_attribution, "stable_diffusion")
            self.assertIn("midjourney", onnx_result.source_scores)

            low_profile = root / "low-score-profile.json"
            low_profile.write_text(json.dumps({"name": "low fixture", "score_map": {str(ai_image): 20}}), encoding="utf-8")
            stack = build_model_stack_profile([f"{command_profile}:1", f"{low_profile}:1"], name="fixture stack")
            self.assertEqual(stack["type"], "deepfake-lens-model-stack-v1")
            stack_path = root / "stack.json"
            write_model_stack_profile(stack_path, [f"{command_profile}:1", f"{low_profile}:1"], name="fixture stack")
            stacked = analyze_file(ai_image, root=root, model_path=stack_path)
            assert stacked.result is not None
            assert stacked.result.model_analysis is not None
            self.assertEqual(stacked.result.model_analysis.score, 54)
            self.assertEqual(stacked.result.source_attribution_label, "flux")

            real_image.with_suffix(real_image.suffix + ".ocr.txt").write_text("As an AI language model, I can provide a balanced approach.", encoding="utf-8")
            ocr_item = analyze_file(real_image, root=root)
            assert ocr_item.result is not None
            self.assertTrue(any(signal.title == "이미지 OCR 텍스트 AI 문체" for signal in ocr_item.result.signals))

            map_profile = root / "map-profile.json"
            map_profile.write_text(json.dumps({"name": "map fixture", "score_map": {str(ai_image): 0.9, str(real_image): 0.1}}), encoding="utf-8")
            mapped_item = analyze_file(ai_image, root=root, model_path=map_profile)
            assert mapped_item.result is not None
            self.assertGreaterEqual(mapped_item.result.score, 90)
            self.assertTrue(any(signal.title.startswith("외부 모델") for signal in mapped_item.result.signals))
            calibration = calibrate_dataset(root, pixel_mode="off", model_path=map_profile)
            self.assertIn("threshold", calibration)

            scan_payload = {
                "items": [
                    {"path": "clip/frame-000001.png", "result": {"score": 12, "band": "low", "source_attribution_label": ""}},
                    {"path": "clip/frame-000002.png", "result": {"score": 91, "band": "high", "source_attribution_label": "flux"}},
                    {"path": "clip/frame-000003.png", "result": {"score": 18, "band": "low", "source_attribution_label": ""}},
                ]
            }
            temporal = build_temporal_consistency_report(scan_payload)
            self.assertEqual(temporal["flagged_groups"], 1)
            temporal_path = root / "temporal.json"
            write_temporal_consistency_report(temporal_path, scan_payload)
            self.assertIn("temporal-consistency-report-v1", temporal_path.read_text(encoding="utf-8"))

    def test_external_model_low_scores_do_not_add_suspicion_signal(self) -> None:
        for score in (0, 20, 44, 64):
            with self.subTest(score=score):
                signal = _model_evidence_signal(ExternalModelAnalysis(True, score, "low", "fixture", "low external score"))
                self.assertIsNone(signal)

        signal = _model_evidence_signal(ExternalModelAnalysis(True, 65, "medium", "fixture", "model threshold met"))
        self.assertIsNotNone(signal)
        assert signal is not None
        self.assertEqual(signal.weight, 65)

    def test_external_model_low_source_attribution_does_not_force_ai_class(self) -> None:
        low_model = ExternalModelAnalysis(True, 64, "low", "fixture", "low external score", source_attribution="flux")
        self.assertEqual(
            _content_class(20, RiskBand.LOW, source_guess=SourceGuess.unknown(), model_analysis=low_model),
            "camera_or_human_likely",
        )

        threshold_model = ExternalModelAnalysis(True, 65, "medium", "fixture", "threshold met", source_attribution="flux")
        self.assertEqual(
            _content_class(20, RiskBand.LOW, source_guess=SourceGuess.unknown(), model_analysis=threshold_model),
            "ai_generated",
        )

    def test_model_stack_relative_members_are_profile_relative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "profile-root"
            cwd = Path(tmp) / "cwd"
            root.mkdir()
            cwd.mkdir()
            image = root / "image.png"
            _write_rgb_png(image, 8, 8, lambda x, y: (240, 240, 240))
            (root / "member.json").write_text(json.dumps({"name": "profile member", "score_map": {str(image): 90}}), encoding="utf-8")
            (cwd / "member.json").write_text(json.dumps({"name": "cwd member", "score_map": {str(image): 20}}), encoding="utf-8")
            stack_path = root / "stack.json"
            write_model_stack_profile(stack_path, ["member.json:1"], name="relative stack")

            with patch("deepfake_lens.model_adapter.Path.cwd", return_value=cwd):
                result = analyze_external_model(image, stack_path)

            self.assertIsNotNone(result)
            assert result is not None
            self.assertTrue(result.available)
            self.assertEqual(result.score, 90)

    def test_model_stack_missing_profile_relative_member_does_not_fall_back_to_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "profile-root"
            cwd = Path(tmp) / "cwd"
            root.mkdir()
            cwd.mkdir()
            image = root / "image.png"
            _write_rgb_png(image, 8, 8, lambda x, y: (240, 240, 240))
            (cwd / "member.json").write_text(json.dumps({"name": "cwd member", "score_map": {str(image): 20}}), encoding="utf-8")
            stack_path = root / "stack.json"
            write_model_stack_profile(stack_path, ["member.json:1"], name="relative stack")

            with patch("deepfake_lens.model_adapter.Path.cwd", return_value=cwd):
                result = analyze_external_model(image, stack_path)

            self.assertIsNotNone(result)
            assert result is not None
            self.assertFalse(result.available)
            self.assertIn("no available model stack members", result.detail)
            self.assertTrue(any("member.json" in limitation for limitation in result.limitations))

    def test_checkpoint_path_is_profile_relative_not_cwd_relative(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "profile-root"
            cwd = Path(tmp) / "cwd"
            root.mkdir()
            cwd.mkdir()
            (cwd / "model.onnx").write_bytes(b"not the profile model")

            with patch("deepfake_lens.model_adapter.Path.cwd", return_value=cwd):
                checkpoint = model_adapter._checkpoint_path({"checkpoint": "model.onnx"}, base_dir=root)

            self.assertEqual(checkpoint, root / "model.onnx")

    def test_runtime_fallback_preserves_primary_failure_context(self) -> None:
        primary = ExternalModelAnalysis(
            False,
            0,
            "unavailable",
            "primary",
            "onnx checkpoint was not found: primary.onnx",
            limitations=["Use an absolute checkpoint path or a path relative to the model profile."],
        )
        fallback = ExternalModelAnalysis(True, 72, "medium", "fallback", "fallback supplied score=72")
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "image.png"
            _write_rgb_png(image, 8, 8, lambda x, y: (240, 240, 240))
            with patch("deepfake_lens.model_adapter._try_runtime_fallbacks", return_value=fallback):
                result = model_adapter._with_runtime_fallback({}, image, Path(tmp), primary)

        self.assertTrue(result.available)
        self.assertEqual(result.score, 72)
        self.assertIn("primary failure", result.detail)
        self.assertTrue(any("primary failure" in limitation for limitation in result.limitations))

    def test_runtime_profile_currently_records_license_source_checksum_and_fail_closed_state(self) -> None:
        profile = build_runtime_profile("nonescape-2026", "checkpoints/nonescape-mini-v0.onnx")

        self.assertEqual(profile["source_url"], "https://github.com/e3ntity/nonescape")
        self.assertEqual(profile["license"]["status"], "must_review_upstream_terms")
        self.assertFalse(profile["license"]["verified"])
        self.assertEqual(profile["license"]["source_url"], profile["source_url"])
        self.assertIn("dependency_status", profile)
        self.assertIn("claim_ceiling", profile)
        self.assertEqual(profile["checkpoint_sha256"], "")
        self.assertTrue(profile["readiness"]["fail_closed"])
        self.assertIn("upstream license and checkpoint redistribution terms recorded", profile["readiness"]["required_evidence"])
        self.assertIn("checkpoint SHA-256 recorded when a checkpoint is used", profile["readiness"]["required_evidence"])

    def test_image_runtime_profiles_declare_commercial_contract_and_claim_ceiling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key in ("aide-iclr-2025", "nonescape-2026", "universal-fake-detect-cvpr-2023", "fsd-cvpr-2025"):
                profile = build_runtime_profile(key, root / f"{key}.onnx")
                contract = profile["profile_contract"]
                inventory = profile["asset_inventory"][0]

                self.assertEqual(contract["install_mode"], inventory["install_mode"])
                self.assertEqual(contract["license_status"], inventory["license"])
                self.assertIn("checksum", contract["checksum_requirement"])
                self.assertEqual(contract["input_format"]["media"], "image")
                self.assertIn(".png", contract["input_format"]["supported_extensions"])
                self.assertEqual(contract["output_schema"]["score_range"], [0, 100])
                self.assertIn("available", contract["output_schema"]["required_fields"])
                self.assertEqual(contract["fail_closed_code"], "optional_dependency_missing")
                self.assertTrue(str(contract["claim_ceiling"]).startswith("L2"))

            universal = build_runtime_profile("universal-fake-detect-cvpr-2023", root / "universal.pth")
            self.assertEqual(universal["runtime"], "external-command")
            self.assertIn("CLIP:ViT-L/14", universal["notes"][0])
            self.assertIn("UniversalFakeDetect", universal["source_url"])

    def test_optional_image_runtime_missing_dependencies_fail_closed_with_actionable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "image.png"
            _write_rgb_png(image, 8, 8, lambda x, y: (240, 240, 240))
            fsd_profile = build_runtime_profile("fsd-cvpr-2025", runtime="fsd")
            fsd_path = root / "fsd-profile.json"
            fsd_path.write_text(json.dumps(fsd_profile), encoding="utf-8")

            profile_check = validate_model_profile(fsd_path, image)

            if not profile_check["available"]:
                self.assertEqual(profile_check["failure_code"], "optional_dependency_missing")
                self.assertIn("Install", " ".join(str(item) for item in profile_check["limitations"]))

    def test_image_benchmark_rows_include_operating_metrics_and_hard_examples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "ai"
            real_dir = root / "real"
            ai_dir.mkdir()
            real_dir.mkdir()
            ai_low = ai_dir / "ai-low.png"
            ai_high = ai_dir / "ai-high.png"
            real_low = real_dir / "real-low.png"
            real_high = real_dir / "real-high.png"
            for path, value in ((ai_low, 240), (ai_high, 245), (real_low, 10), (real_high, 15)):
                _write_rgb_png(path, 8, 8, lambda x, y, value=value: (value, value, value))
            profile_path = root / "score-profile.json"
            profile_path.write_text(
                json.dumps(
                    {
                        "name": "fixture score map",
                        "candidate_key": "fixture-score-map",
                        "score_map": {
                            str(ai_low): 20,
                            str(ai_high): 90,
                            str(real_low): 10,
                            str(real_high): 90,
                        },
                    }
                ),
                encoding="utf-8",
            )

            benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[profile_path])
            row = benchmark["rows"][0]

            self.assertEqual(row["profile_id"], "fixture-score-map")
            self.assertIn("claim_level", row)
            self.assertIn("auroc", row)
            self.assertIn("accuracy", row)
            self.assertIn("false_positive_rate", row)
            self.assertIn("false_negative_rate", row)
            self.assertIn("threshold", row)
            self.assertEqual({item["type"] for item in row["hard_examples"]}, {"false_positive", "false_negative"})

    def test_models_cli_writes_image_profile_pack_validation_and_model_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "profiles"
            validation_path = root / "adapter-validation-suite.json"
            stdout = io.StringIO()

            with contextlib.redirect_stdout(stdout):
                exit_code = cli_main(
                    [
                        "models",
                        "--profile-pack-dir",
                        str(profile_dir),
                        "--validation-suite-out",
                        str(validation_path),
                        "--validation-root",
                        str(root),
                        "--validation-candidates",
                        "universal-fake-detect-cvpr-2023,nonescape-2026",
                        "--checkpoint-dir",
                        str(root),
                    ]
                )

            self.assertEqual(exit_code, 0)
            pack = json.loads((profile_dir / "profile-pack.json").read_text(encoding="utf-8"))
            profile_by_key = {profile["key"]: profile for profile in pack["profiles"]}
            self.assertIn("universal-fake-detect-cvpr-2023", profile_by_key)
            universal_profile = profile_by_key["universal-fake-detect-cvpr-2023"]
            universal_card_path = Path(universal_profile["model_card_path"])
            self.assertTrue(universal_card_path.exists())
            self.assertIn(str(universal_card_path), {card["path"] for card in pack["model_cards"]})

            universal_card = json.loads(universal_card_path.read_text(encoding="utf-8"))
            self.assertEqual(universal_card["version"], "deepfake-lens-model-data-card-v1")
            self.assertEqual(universal_card["model"]["candidate_key"], "universal-fake-detect-cvpr-2023")
            self.assertEqual(universal_card["model"]["runtime"], "external-command")
            self.assertTrue(universal_card["model"]["claim_ceiling"].startswith("L2"))
            self.assertEqual(universal_card["model"]["profile_contract"]["fail_closed_code"], "optional_dependency_missing")

            validation = json.loads(validation_path.read_text(encoding="utf-8"))
            commands = "\n".join(validation["commands"])
            self.assertIn("models --check-profile", commands)
            self.assertIn("benchmark", commands)

    def test_asset_inventory_accepts_enabled_commercial_asset_with_complete_license_metadata(self) -> None:
        record = {
            "asset_type": "model-checkpoint",
            "name": "Nonescape mini ONNX",
            "enabled": True,
            "url": "https://github.com/e3ntity/nonescape",
            "license": "Apache-2.0",
            "checksum_sha256": "0" * 64,
            "version_or_date": "2026-05-01",
            "citation": "Nonescape open-source AI image detector, 2026",
            "local_path": "checkpoints/nonescape-mini-v0.onnx",
            "redistribution": "allowed",
            "install_mode": "bundled",
            "commercial_use": "allowed",
        }

        inventory = validate_asset_inventory([record])

        self.assertTrue(inventory["valid"])
        self.assertEqual(inventory["record_count"], 1)
        self.assertEqual(inventory["blockers"], [])

    def test_asset_inventory_distinguishes_install_modes(self) -> None:
        records = [
            _asset_inventory_fixture("bundled-model", "bundled"),
            _asset_inventory_fixture("user-checkpoint", "user-provided"),
            _asset_inventory_fixture("gated-detector", "manual-gated"),
            _asset_inventory_fixture("dry-run-profile", "dry-run-only"),
            _asset_inventory_fixture("unsupported-watchlist", "unsupported"),
        ]

        inventory = validate_asset_inventory(records)

        self.assertTrue(inventory["valid"])
        self.assertNotIn("record 1 is not automatically installable: bundled", inventory["warnings"])
        self.assertNotIn("record 2 is not automatically installable: user-provided", inventory["warnings"])
        self.assertIn("record 3 is not automatically installable: manual-gated", inventory["warnings"])
        self.assertIn("record 4 is not automatically installable: dry-run-only", inventory["warnings"])
        self.assertIn("record 5 is not automatically installable: unsupported", inventory["warnings"])

    def test_release_gate_fails_when_enabled_profile_missing_license_checksum_or_source_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profile_dir = root / "artifacts" / "model-profiles"
            profile_dir.mkdir(parents=True)
            (profile_dir / "incomplete-runtime-profile.json").write_text(
                json.dumps(
                    {
                        "type": "deepfake-lens-runtime-profile-v1",
                        "name": "Incomplete enabled profile",
                        "candidate_key": "incomplete-enabled-profile",
                        "enabled": True,
                        "profile_status": "enabled",
                        "source_url": "",
                        "license": {"status": ""},
                        "checkpoint_sha256": "",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            profile_inventory_evidence = getattr(release_module, "_profile_inventory_evidence", None)
            self.assertIsNotNone(profile_inventory_evidence, "_profile_inventory_evidence must validate enabled runtime profile metadata")
            assert profile_inventory_evidence is not None
            evidence = profile_inventory_evidence(root)

            self.assertFalse(evidence["ready"])
            blockers = "\n".join(str(blocker) for blocker in evidence["blockers"])
            self.assertIn("missing required field: url", blockers)
            self.assertIn("missing required field: license", blockers)
            self.assertIn("missing required field: checksum_sha256", blockers)

    def test_large_scan_plan_path_lists_merge_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "library"
            root.mkdir()
            (root / "a.txt").write_text("As an AI language model, I can help.", encoding="utf-8")
            (root / "b.md").write_text("오늘은 친구와 점심을 먹었다.", encoding="utf-8")
            (root / "c.txt").write_text("결론적으로 다양한 관점에서 접근해야 합니다.", encoding="utf-8")
            _write_rgb_png(root / "d.png", 8, 8, lambda x, y: (255, 255, 255))
            _write_rgb_png(root / "e.png", 8, 8, lambda x, y: (10, 20, 30))
            (root / "d.png.ocr.txt").write_text("sidecar should not become a plan item", encoding="utf-8")

            plan_path = root / "plan.json"
            plan = write_large_scan_plan(plan_path, root, chunk_dir=root / "chunks", recursive=True, chunk_size=2, workers=2, checkpoint_every=1)

            self.assertEqual(plan["version"], "large-scan-plan-v1")
            self.assertEqual(plan["total_files"], 5)
            self.assertEqual(plan["chunk_count"], 3)
            self.assertIn("--path-list", plan["chunks"][0]["command"])

            reports = []
            for chunk in plan["chunks"]:
                path_list = load_path_list(chunk["path_list"])
                summary, items = scan_directory(
                    root,
                    recursive=True,
                    path_list=path_list,
                    cache_path=Path(chunk["cache_path"]),
                    checkpoint_every=1,
                    progress_path=Path(chunk["progress_jsonl"]),
                    workers=2,
                )
                result_path = Path(chunk["result_json"])
                result_path.parent.mkdir(parents=True, exist_ok=True)
                result_path.write_text(scan_to_json_text(summary, items) + "\n", encoding="utf-8")
                reports.append(result_path)

            merged = merge_scan_reports(reports)
            self.assertEqual(merged["summary"]["total"], 5)
            merged_path = root / "merged.json"
            write_merged_scan_report(merged_path, reports)
            self.assertIn("scan-merge-v1", merged_path.read_text(encoding="utf-8"))
            status_path = root / "status.json"
            write_scan_status(status_path, build_scan_status(scan_json_path=merged_path))
            self.assertIn("scan-status-v1", status_path.read_text(encoding="utf-8"))

    def test_collection_benchmark_runtime_profile_training_and_security(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ai_dir = root / "train" / "ai" / "flux"
            real_dir = root / "train" / "real" / "camera"
            ai_dir.mkdir(parents=True)
            real_dir.mkdir(parents=True)
            _write_rgb_png(ai_dir / "ai.png", 8, 8, lambda x, y: (255, 255, 255))
            _write_rgb_png(real_dir / "real.png", 8, 8, lambda x, y: (10, 20, 30))

            collection = build_collection_plan(root)
            self.assertGreaterEqual(len(collection["targets"]), 2)
            collection_path = root / "collection.json"
            write_collection_plan(root, collection_path)
            self.assertTrue(collection_path.exists())

            profile = build_runtime_profile("aide-iclr-2025", root / "aide.onnx", runtime="onnx")
            self.assertEqual(profile["runtime"], "onnx")
            self.assertTrue(profile["readiness"]["fail_closed"])
            self.assertIn("models --check-profile result saved", profile["readiness"]["required_evidence"])
            nonescape = build_runtime_profile("nonescape-2026", root / "nonescape-mini-v0.onnx")
            self.assertEqual(nonescape["runtime"], "onnx")
            self.assertEqual(nonescape["adapter_family"], "nonescape-efficientnet-v2-mini")
            self.assertIn("Nonescape ONNX/safetensors input shape", " ".join(str(item) for item in nonescape["readiness"]["required_evidence"]))
            nonescape_safetensors = build_runtime_profile(
                "nonescape-2026",
                root / "nonescape-mini-v0.safetensors",
                allow_external_command=True,
            )
            self.assertEqual(nonescape_safetensors["runtime"], "external-command")
            self.assertTrue(nonescape_safetensors["allow_external_command"])
            self.assertIn("{python}", nonescape_safetensors["command_template"])
            self.assertIn("scripts/nonescape_score.py", nonescape_safetensors["command_template"])
            self.assertTrue(nonescape_safetensors["repo_path"])
            hf_profile = build_runtime_profile("bombek-siglip-dinov2-hf", runtime="huggingface-image-classification")
            self.assertEqual(hf_profile["runtime"], "huggingface-image-classification")
            self.assertTrue(hf_profile["local_files_only"])
            ai_source_profile = build_runtime_profile("ai-source-detector-onnx", root / "ai-source-detector-onnx.onnx")
            self.assertEqual(ai_source_profile["runtime"], "onnx")
            self.assertEqual(ai_source_profile["mean"], [0.5, 0.5, 0.5])
            self.assertEqual(ai_source_profile["output_labels"], ["stable_diffusion", "midjourney", "dalle", "real", "other_ai"])
            community_forensics = build_runtime_profile("community-forensics-vit-onnx", root / "community-forensics-vit-onnx.onnx")
            self.assertEqual(community_forensics["runtime"], "onnx")
            self.assertEqual(community_forensics["input_size"], 384)
            self.assertEqual(community_forensics["resize_size"], 440)
            self.assertTrue(community_forensics["center_crop"])
            self.assertEqual(community_forensics["score_activation"], "softmax")
            self.assertEqual(community_forensics["positive_indices"], [1])
            self.assertEqual(community_forensics["negative_indices"], [0])
            capcheck_onnx = build_runtime_profile("capcheck-ai-image-onnx", root / "capcheck.onnx")
            self.assertEqual(capcheck_onnx["positive_indices"], [1])
            smogy_onnx = build_runtime_profile("smogy-ai-images-onnx", root / "smogy.onnx")
            self.assertEqual(smogy_onnx["negative_indices"], [1])
            deepfake_real_onnx = build_runtime_profile("ai-vs-deepfake-real-onnx", root / "ai-vs-deepfake-real.onnx")
            self.assertEqual(deepfake_real_onnx["output_labels"], ["Artificial", "Deepfake", "Real"])
            profile_path = root / "runtime-profile.json"
            write_runtime_profile(profile_path, "aide-iclr-2025", root / "aide.onnx")
            self.assertIn("runtime-profile-v1", profile_path.read_text(encoding="utf-8"))

            benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[None], max_files=2, localization=True)
            self.assertEqual(len(benchmark["rows"]), 1)
            self.assertIn("protocol", benchmark)
            self.assertIn("average_precision", benchmark["rows"][0])
            self.assertIn("quality_gate", benchmark["rows"][0])
            suite = run_benchmark_suite([root], pixel_modes=["off"], model_paths=[None], max_files=2)
            self.assertEqual(suite["version"], "benchmark-suite-v1")
            self.assertIn("aggregates", suite)
            benchmark_path = root / "benchmark.json"
            benchmark_md = root / "benchmark.md"
            benchmark_html = root / "benchmark.html"
            suite_path = root / "benchmark-suite.json"
            write_benchmark(benchmark_path, benchmark)
            write_benchmark_markdown(benchmark_md, benchmark)
            write_benchmark_html(benchmark_html, benchmark)
            write_benchmark_suite(suite_path, suite)
            self.assertIn("Deepfake Lens Benchmark", benchmark_md.read_text(encoding="utf-8"))
            self.assertIn("Benchmark Matrix", benchmark_html.read_text(encoding="utf-8"))
            self.assertIn("benchmark-suite-v1", suite_path.read_text(encoding="utf-8"))
            tile_payload = analyze_image_tiles(ai_dir / "ai.png", max_side=64, heatmap_path=root / "tile-heatmap.png")
            self.assertEqual(tile_payload["version"], "tile-analysis-v1")
            self.assertTrue((root / "tile-heatmap.png").exists())
            calibration_report = build_calibration_report(root, pixel_mode="off")
            self.assertEqual(calibration_report["version"], "calibration-report-v1")
            calibration_report_path = root / "calibration-report.json"
            write_calibration_report(calibration_report_path, calibration_report)
            self.assertIn("per_source", calibration_report_path.read_text(encoding="utf-8"))

            perf = run_performance_check(root, pixel_mode="off", max_files=10)
            self.assertGreaterEqual(perf["summary"]["total"], 2)
            self.assertGreater(perf["files_per_second"], 0)
            perf_path = root / "perf.json"
            write_performance_check(perf_path, perf)
            self.assertIn("performance-check-v1", perf_path.read_text(encoding="utf-8"))
            perf_matrix = run_performance_matrix(root, pixel_modes=["off"], workers=[1], runs=2, max_files=10)
            self.assertEqual(perf_matrix["version"], "performance-matrix-v1")
            perf_md = root / "perf.md"
            write_performance_markdown(perf_md, perf_matrix)
            self.assertIn("Performance Matrix", perf_md.read_text(encoding="utf-8"))
            mixed_summary, mixed_items = scan_directory(root, recursive=True, pixel_mode="off", cache_path=root / "scan-cache.json", checkpoint_every=1)
            mixed = build_mixed_folder_report(mixed_summary, mixed_items)
            self.assertEqual(mixed["version"], "mixed-folder-report-v1")
            mixed_path = root / "mixed.json"
            write_mixed_folder_report(mixed_path, mixed_summary, mixed_items)
            self.assertIn("by_kind", mixed_path.read_text(encoding="utf-8"))
            job = _start_job_payload(urlencode({"folder": str(root), "recursive": "true", "pixel": "off"}), default_folder=None)
            status = _job_status_payload(urlencode({"id": str(job["job_id"])}))
            for _ in range(19):
                status = _job_status_payload(urlencode({"id": str(job["job_id"])}))
                if status.get("status") == "complete":
                    break
                time.sleep(0.05)
            self.assertEqual(status.get("status"), "complete", status)

            plan = build_neural_training_plan(root, output_dir=root / "training")
            self.assertIn("runtime_profile", plan["artifacts"])
            training_path = root / "training-plan.json"
            write_neural_training_plan(root, training_path, output_dir=root / "training")
            self.assertTrue(training_path.exists())
            train_manifest = root / "train-manifest.json"
            write_manifest(root, train_manifest)
            dry_run = subprocess.run(
                [
                    sys.executable,
                    "experiments/train_detector.py",
                    "--manifest",
                    str(train_manifest),
                    "--dry-run",
                    "--out",
                    str(root / "dry-run"),
                ],
                cwd=Path.cwd(),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry_run.returncode, 0, dry_run.stderr)
            dry_payload = json.loads((root / "dry-run" / "dry-run.json").read_text(encoding="utf-8"))
            self.assertTrue(dry_payload["verification"]["ready"])

            security = build_security_check(Path.cwd())
            self.assertTrue(security["checks"])
            self.assertTrue(security["passed"])
            local_first = build_local_first_dependency_check(Path.cwd())
            self.assertTrue(local_first["passed"])
            self.assertTrue(any(check["name"] == "runtime package dependencies stay local-only and minimal" for check in local_first["checks"]))
            self.assertEqual(security["local_first_dependency_check"]["version"], "local-first-dependency-check-v1")
            security_path = root / "security.json"
            write_security_check(Path.cwd(), security_path)
            self.assertTrue(security_path.exists())

    def test_relative_manifest_paths_do_not_double_prefix_root(self) -> None:
        fixture = Path("fixtures/deepfake-lens-sample")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "fixture-manifest.json"
            write_manifest(fixture, manifest)
            summary, records = load_dataset_manifest(manifest, root=fixture)
            self.assertGreater(summary.total, 0)
            self.assertTrue(any(Path(record.path).exists() for record in records))

            evaluation = evaluate_dataset(
                fixture,
                pixel_mode="deep",
                manifest_path=manifest,
                localization=True,
                heatmap_dir=root / "heatmaps",
            )
            patch_manifest = build_patch_manifest(evaluation, min_tile_score=0, top_k_per_image=2)
            self.assertGreater(patch_manifest["summary"]["patches"], 0)

    def test_audio_analysis_scans_model_sidecar_and_case_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "fake" / "elevenlabs-sample.wav"
            _write_wav(audio, seconds=0.5)
            audio.with_suffix(audio.suffix + ".audio-model.json").write_text(
                json.dumps({"score": 91, "label": "spoof", "raw_scores": {"bonafide": 0.04, "spoof": 0.96}}),
                encoding="utf-8",
            )
            profile = root / "audio-profile.json"
            profile.write_text(
                json.dumps(
                    {
                        "type": "deepfake-lens-audio-model-v1",
                        "name": "sidecar-audio-test-model",
                        "limitations": ["test profile only"],
                    }
                ),
                encoding="utf-8",
            )

            model_result = analyze_audio_model(audio, profile)
            assert model_result is not None
            self.assertTrue(model_result.available)
            self.assertEqual(model_result.score, 91)

            clean_audio = root / "real" / "plain-tone.wav"
            _write_wav(clean_audio, seconds=0.5)
            clean_audio_result = analyze_audio_file(clean_audio)
            clean_metadata_evidence = [row for row in clean_audio_result["evidence"] if row.get("type") == "metadata"]
            self.assertFalse(clean_metadata_evidence)
            clean_audio.unlink()

            audio_result = analyze_audio_file(audio, model_path=profile)
            self.assertEqual(audio_result["score"], 91)
            self.assertEqual(audio_result["predicted"], "ai")
            self.assertTrue(audio_result["top_segments"])

            item = analyze_file(audio, root=root, model_path=profile)
            self.assertEqual(item.kind, "audio")
            assert item.result is not None
            self.assertEqual(item.result.band, RiskBand.HIGH)
            self.assertIn("audio_forensic", item.result.explanation)
            self.assertEqual(item.result.audio_analysis["score"], 91)

            summary, items = scan_directory(root, recursive=True, model_path=profile)
            self.assertEqual(summary.analyzed, 1)
            self.assertEqual(items[0].kind, "audio")

            report = build_case_report(
                audio,
                artifact_root=root / "case-artifacts",
                model_path=profile,
                extract_videos=False,
            )
            self.assertEqual(report["target"]["media_kind"], "audio")
            self.assertTrue(report["audio"]["summary"]["count"] >= 1)
            self.assertTrue(any(card["category"] == "audio" for card in report["evidence_cards"]))

            cli_out = root / "audio-report.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "audio",
                    audio,
                    "--model-path",
                    profile,
                    "--out",
                    cli_out,
                ],
                cwd=Path.cwd(),
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn("ai_or_suspicious", completed.stdout)
            self.assertEqual(json.loads(cli_out.read_text(encoding="utf-8"))["summary"]["max_score"], 91)

    def test_audio_report_includes_codec_taxonomy_profile_evidence_and_limitations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "fake" / "elevenlabs-generated.wav"
            _write_wav(audio, seconds=0.5)
            audio.with_suffix(audio.suffix + ".audio-model.json").write_text(
                json.dumps({"score": 92, "label": "generated speech", "raw_scores": {"bonafide": 0.03, "spoof": 0.97}}),
                encoding="utf-8",
            )
            profile = root / "audio-profile.json"
            profile.write_text(
                json.dumps(
                    {
                        "type": "deepfake-lens-audio-model-v1",
                        "name": "taxonomy-audio-test-model",
                        "limitations": ["test profile only"],
                    }
                ),
                encoding="utf-8",
            )

            result = analyze_audio_file(audio, model_path=profile, threshold=50)
            self.assertEqual(result["predicted"], "ai")
            self.assertEqual(result["evidence_class"], "generated_speech")
            self.assertEqual(result["codec"]["sample_rate"], 16000)
            self.assertGreater(result["codec"]["duration_seconds"], 0)
            self.assertIn("rms", result["signal"])
            self.assertEqual(result["profile_evidence"]["model"], "taxonomy-audio-test-model")
            self.assertTrue(result["limitations"])
            self.assertIn("voice_conversion", result["taxonomy"]["supported_classes"])
            self.assertIn("replay_spoof", result["taxonomy"]["supported_classes"])

    def test_audio_missing_hf_profile_dependency_fails_closed_with_actionable_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "sample.wav"
            _write_wav(audio, seconds=0.25)
            profile = build_audio_runtime_profile("wavlm-deepfake-audio-forensics-hf")

            result = analyze_audio_model(audio, root / "missing-profile.json")
            assert result is not None
            self.assertFalse(result.available)
            self.assertEqual(result.failure_code, "profile_unreadable")

            profile_path = root / "wavlm-profile.json"
            profile_path.write_text(json.dumps(profile), encoding="utf-8")
            model_result = analyze_audio_model(audio, profile_path)
            assert model_result is not None
            self.assertFalse(model_result.available)
            self.assertEqual(model_result.failure_code, "optional_dependency_missing")
            self.assertIn("profile_contract", profile)
            self.assertEqual(profile["profile_contract"]["input_format"]["media"], "audio")

    def test_audio_benchmark_rows_include_spoof_metrics_operating_points_and_audio_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / "test" / "fake" / "generated.wav"
            real = root / "test" / "real" / "bonafide.wav"
            _write_wav(fake, frequency=660.0, seconds=0.25)
            _write_wav(real, frequency=220.0, seconds=0.25)
            fake.with_suffix(fake.suffix + ".audio-model.json").write_text(json.dumps({"score": 89, "label": "generated speech"}), encoding="utf-8")
            real.with_suffix(real.suffix + ".audio-model.json").write_text(json.dumps({"score": 7, "label": "bonafide"}), encoding="utf-8")
            profile = root / "profile.json"
            profile.write_text(json.dumps({"type": "deepfake-lens-audio-model-v1", "name": "audio-benchmark-test"}), encoding="utf-8")
            manifest = root / "manifest.json"
            write_manifest(root, manifest)

            benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[profile], manifest_path=manifest)
            row = next(item for item in benchmark["rows"] if item.get("model_path"))

            self.assertEqual(row["profile_id"], "audio-benchmark-test")
            self.assertIn("equal_error_rate", row)
            self.assertEqual(row["spoof_metrics"]["metric_name"], "equal_error_rate")
            self.assertTrue(row["threshold_operating_points"])
            self.assertEqual(row["audio_summary"]["samples"], 2)
            self.assertIn("generated_speech", row["audio_summary"]["classes"])
            self.assertIn("bonafide_or_inconclusive", row["audio_summary"]["classes"])
            self.assertIn("claim_level", row)

    def test_audio_report_marks_corrupt_audio_as_unsupported_with_parse_reason(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            audio = root / "fake" / "broken.wav"
            audio.parent.mkdir(parents=True)
            audio.write_bytes(b"not a wav")

            result = analyze_audio_file(audio, threshold=50)
            self.assertEqual(result["predicted"], "unsupported")
            self.assertEqual(result["evidence_class"], "unsupported")
            self.assertIn("parse", result["taxonomy"]["reason"].lower())
            self.assertTrue(result["codec"]["parse_error"])

    def test_audio_dataset_sources_and_manifest_eval_path(self) -> None:
        sources = list_dataset_sources(modality="audio")
        keys = {str(row["key"]) for row in sources["sources"] if isinstance(row, dict)}
        self.assertIn("asvspoof-2021-df", keys)
        self.assertIn("asvspoof5-2024", keys)
        self.assertIn("mlaad", keys)
        self.assertIn("wavefake", keys)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / "fake" / "spoof.wav"
            real = root / "real" / "bonafide.wav"
            _write_wav(fake, frequency=660.0, seconds=0.25)
            _write_wav(real, frequency=220.0, seconds=0.25)
            fake.with_suffix(fake.suffix + ".audio-model.json").write_text(json.dumps({"score": 87, "label": "spoof"}), encoding="utf-8")
            real.with_suffix(real.suffix + ".audio-model.json").write_text(json.dumps({"score": 8, "label": "bonafide"}), encoding="utf-8")
            profile = root / "profile.json"
            profile.write_text(json.dumps({"type": "deepfake-lens-audio-model-v1", "name": "audio-eval-test"}), encoding="utf-8")
            manifest = root / "manifest.json"
            write_manifest(root, manifest)
            payload = evaluate_dataset(root, pixel_mode="off", model_path=profile, manifest_path=manifest)
            self.assertEqual(payload["metrics"]["samples"], 2)
            self.assertEqual(payload["metrics"]["false_negative"], 0)
            self.assertEqual(payload["metrics"]["false_positive"], 0)

    def test_claim_policy_characterizes_existing_uncalibrated_phrase_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan_path = root / "scan.json"
            scan_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "path": "sample.png",
                                "result": {
                                    "ai_score": 82,
                                    "source_guess": {"label": "Flux", "confidence": "medium"},
                                    "content_provenance": {"available": True, "status": "present_unverified"},
                                },
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            payload = build_claim_policy_report(scan_path=scan_path)
            strength = payload["claim_strength"]

            self.assertEqual(payload["max_allowed_level"], "source_hint")
            self.assertEqual(strength["level"], "L2")
            self.assertIn("내부 triage 기준으로 AI/조작 의심 후보입니다.", strength["allowed_phrases"])
            self.assertIn("confirmed AI-generated", strength["forbidden_phrases"])
            self.assertIn("eval_path", strength["evidence_basis"])
            self.assertIn("missing_heldout_eval_artifact", strength["blockers"])

    def test_claim_policy_and_case_report_expose_product_claim_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "ai" / "flux" / "sample.png"
            image.parent.mkdir(parents=True)
            _write_png_with_text(
                image,
                "parameters",
                "prompt: city\nSteps: 20, Sampler: Euler, CFG scale: 7, Model hash: abc123",
            )

            report = build_case_report(image, artifact_root=root / "case-artifacts", pixel_mode="off", threshold=50)
            policy = report["claim_policy"]

            for surface in (policy, report, report["verdict"]):
                self.assertIn("claim_level", surface)
                self.assertIn("evidence_basis", surface)
                self.assertIn("limitations", surface)
                self.assertIn("recommended_wording", surface)

            self.assertEqual(policy["claim_level"], "L2")
            self.assertEqual(report["claim_level"], "L2")
            self.assertEqual(report["verdict"]["claim_level"], "L2")
            self.assertIn("내부 triage 기준으로 AI/조작 의심 후보입니다.", policy["recommended_wording"])
            self.assertIn("missing_heldout_eval_artifact", policy["limitations"])
            self.assertIn("eval_path", policy["evidence_basis"])
            self.assertFalse(has_affirmative_certainty_language(" ".join(policy["recommended_wording"])))


def _write_png_with_text(path: Path, key: str, value: str) -> None:
    path.write_bytes(_png(_chunk(b"tEXt", key.encode("latin-1") + b"\x00" + value.encode("utf-8"))))


def _asset_inventory_fixture(key: str, install_mode: str) -> dict[str, object]:
    return {
        "asset_type": "model-checkpoint",
        "name": key.replace("-", " ").title(),
        "enabled": install_mode not in {"dry-run-only", "unsupported"},
        "url": f"https://example.test/{key}",
        "license": {"id": "Apache-2.0", "url": f"https://example.test/{key}/LICENSE"},
        "checksum_sha256": "1" * 64,
        "version_or_date": "2026-05-01",
        "citation": f"{key} fixture citation",
        "local_path": f"checkpoints/{key}.onnx",
        "redistribution": "allowed" if install_mode == "bundled" else "not_allowed",
        "install_mode": install_mode,
        "commercial_use": "allowed" if install_mode in {"bundled", "user-provided"} else "needs_review",
    }


def _write_rgb_png(path: Path, width: int, height: int, pixel_at) -> None:
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            row.extend(pixel_at(x, y))
        rows.append(bytes(row))
    compressed = zlib.compress(b"".join(rows))
    ihdr = _chunk(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ihdr + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b""))


def _write_minimal_jpeg(path: Path, width: int, height: int) -> None:
    sof0 = (
        b"\xff\xc0"
        + (11).to_bytes(2, "big")
        + b"\x08"
        + height.to_bytes(2, "big")
        + width.to_bytes(2, "big")
        + b"\x01\x01\x11\x00"
    )
    path.write_bytes(b"\xff\xd8" + sof0 + b"\xff\xd9")


def _write_wav(path: Path, *, frequency: float = 440.0, seconds: float = 0.5, sample_rate: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame_count = int(seconds * sample_rate)
    frames = bytearray()
    for index in range(frame_count):
        value = int(0.35 * 32767 * math.sin(2 * math.pi * frequency * index / sample_rate))
        frames.extend(struct.pack("<h", value))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(bytes(frames))


def _png(*chunks: bytes) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr = _chunk(b"IHDR", (1).to_bytes(4, "big") + (1).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
    return signature + ihdr + b"".join(chunks) + _chunk(b"IEND", b"")


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return len(payload).to_bytes(4, "big") + kind + payload + b"\x00\x00\x00\x00"


class _DatasetSourceHTTPHandler(BaseHTTPRequestHandler):
    def do_HEAD(self) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/plain")
        self.end_headers()

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args) -> None:
        return


if __name__ == "__main__":
    unittest.main()
