from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from collections.abc import Mapping, Sequence
from pathlib import Path

from deepfake_lens.benchmark import run_benchmark
from deepfake_lens.calibration_contract import calibration_status, split_filter_id
from deepfake_lens.claims import build_claim_policy_report
from deepfake_lens.evaluate import build_holdout_calibration_report, calibrate_dataset, evaluate_dataset
from deepfake_lens.release import _benchmark_artifact_checks


class CalibrationTask10Test(unittest.TestCase):
    def test_calibration_contract_is_deterministic_for_same_manifest_and_scores(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            manifest = Path(tmp) / "manifest.json"
            model = Path(tmp) / "score-profile.json"
            records = _write_dataset(root, manifest, val_pairs=4, test_pairs=2)
            _write_score_profile(model, records)

            first = calibrate_dataset(root, pixel_mode="off", model_path=model, manifest_path=manifest, split="val", target_false_positive_rate=0.05)
            second = calibrate_dataset(root, pixel_mode="off", model_path=model, manifest_path=manifest, split="val", target_false_positive_rate=0.05)
            relative_status = calibration_status(
                _mapping(first.get("calibration_contract")),
                expected_manifest_path=Path(os.path.relpath(manifest)),
            )

        self.assertEqual(_canonical_json(first), _canonical_json(second))
        contract = _mapping(first.get("calibration_contract"))
        self.assertRegex(str(contract["manifest_sha256"]), r"^[0-9a-f]{64}$")
        self.assertEqual(contract["split_filter"], ["val"])
        self.assertEqual(contract["media"], "image")
        self.assertIn("profile_id", contract)
        self.assertEqual(first["split_id"], contract["split_id"])
        self.assertEqual(split_filter_id(["test", "val"]), split_filter_id(["val", "test"]))
        self.assertEqual(relative_status["status"], "current")

    def test_stale_calibration_contract_blocks_l3_claim_strength(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"records": [{"path": "a.png", "label": "ai", "split": "val"}]}, sort_keys=True), encoding="utf-8")
            holdout = root / "holdout-report.json"
            _write_strong_holdout_report(holdout, manifest)

            fresh = build_claim_policy_report(holdout_report_path=holdout)
            missing_contract = root / "missing-contract-holdout.json"
            missing_payload = json.loads(holdout.read_text(encoding="utf-8"))
            missing_payload.pop("calibration_contract")
            missing_payload["calibration_status"] = {"status": "missing", "reasons": ["calibration_contract_missing"]}
            missing_contract.write_text(json.dumps(missing_payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            missing = build_claim_policy_report(holdout_report_path=missing_contract)
            forged_no_rows = root / "forged-no-rows-holdout.json"
            forged_payload = json.loads(holdout.read_text(encoding="utf-8"))
            forged_payload["test_evaluation"].pop("items")
            forged_no_rows.write_text(json.dumps(forged_payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            forged = build_claim_policy_report(holdout_report_path=forged_no_rows)
            manifest.write_text(json.dumps({"records": [{"path": "b.png", "label": "real", "split": "val"}]}, sort_keys=True), encoding="utf-8")
            stale = build_claim_policy_report(holdout_report_path=holdout)

        fresh_strength = _mapping(fresh.get("claim_strength"))
        missing_strength = _mapping(missing.get("claim_strength"))
        forged_strength = _mapping(forged.get("claim_strength"))
        stale_strength = _mapping(stale.get("claim_strength"))
        self.assertEqual(fresh_strength["level"], "L3")
        self.assertLess(_claim_rank(str(missing_strength["level"])), _claim_rank("L3"))
        self.assertIn("missing_calibration", _sequence(missing_strength.get("blockers")))
        self.assertLess(_claim_rank(str(forged_strength["level"])), _claim_rank("L3"))
        self.assertIn("holdout_eval_rows_missing", _sequence(forged_strength.get("blockers")))
        self.assertLess(_claim_rank(str(stale_strength["level"])), _claim_rank("L3"))
        self.assertIn("stale_calibration", _sequence(stale_strength.get("blockers")))

    def test_same_split_auto_threshold_never_claimable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"records": [{"path": "a.png", "label": "ai", "split": "test"}]}, sort_keys=True), encoding="utf-8")
            same_split = root / "same-split-auto-threshold.json"
            _write_same_split_auto_threshold_holdout_report(same_split, manifest)

            report = build_claim_policy_report(holdout_report_path=same_split)

        strength = _mapping(report.get("claim_strength"))
        self.assertLess(_claim_rank(str(strength["level"])), _claim_rank("L3"))
        self.assertIn("same_split_auto_threshold", _sequence(strength.get("blockers")))

    def test_metric_confidence_gates_downgrade_claim_strength(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"records": [{"path": "a.png", "label": "ai", "split": "val"}]}, sort_keys=True), encoding="utf-8")
            weak_metrics = root / "weak-metric-confidence-holdout.json"
            _write_metric_confidence_miss_holdout_report(weak_metrics, manifest)

            report = build_claim_policy_report(holdout_report_path=weak_metrics)

        strength = _mapping(report.get("claim_strength"))
        blockers = _sequence(strength.get("blockers"))
        self.assertLess(_claim_rank(str(strength["level"])), _claim_rank("L3"))
        self.assertIn("expected_calibration_error_above_0.05", blockers)
        self.assertIn("false_negative_rate_above_0.20", blockers)
        self.assertIn("false_positive_rate_above_0.10", blockers)
        self.assertIn("recall_lower_confidence_bound_below_0.80", blockers)

    def test_threshold_profile_confidence_lower_bound_downgrades_claim_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"records": [{"path": "a.png", "label": "ai", "split": "val"}]}, sort_keys=True), encoding="utf-8")
            weak_profile = root / "threshold-profile-ci-miss-holdout.json"
            _write_threshold_profile_ci_miss_holdout_report(weak_profile, manifest)

            report = build_claim_policy_report(holdout_report_path=weak_profile)

        strength = _mapping(report.get("claim_strength"))
        blockers = _sequence(strength.get("blockers"))
        self.assertLess(_claim_rank(str(strength["level"])), _claim_rank("L3"))
        self.assertIn("recall_lower_confidence_bound_below_0.80", blockers)

    def test_holdout_calibration_report_contains_threshold_profile_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            manifest = Path(tmp) / "manifest.json"
            model = Path(tmp) / "score-profile.json"
            records = _write_dataset(root, manifest, val_pairs=12, test_pairs=12)
            _write_score_profile(model, records)

            report = build_holdout_calibration_report(
                root,
                pixel_mode="off",
                model_path=model,
                manifest_path=manifest,
                calibration_split="val",
                test_split="test",
            )

        profile = _mapping(report.get("threshold_profile"))
        updated_metrics = _mapping(profile.get("updated_metrics"))
        sample_counts = _mapping(profile.get("sample_counts"))
        intervals = _mapping(profile.get("confidence_intervals"))

        self.assertEqual(profile["source_split"], ["val"])
        self.assertEqual(profile["held_out_split"], ["test"])
        self.assertIn("calibration", sample_counts)
        self.assertIn("held_out", sample_counts)
        self.assertIn("reliability_bins", updated_metrics)
        self.assertIn("recall", intervals)
        self.assertIn("lower", _mapping(intervals.get("recall")))

    def test_calibrate_cli_holdout_report_exposes_task9_gate_observables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            manifest = Path(tmp) / "manifest.json"
            model = Path(tmp) / "score-profile.json"
            records = _write_dataset(root, manifest, val_pairs=12, test_pairs=12)
            _write_score_profile(model, records)
            calibration = Path(tmp) / "calibration.json"
            holdout_eval = Path(tmp) / "holdout-eval.json"
            holdout_report = Path(tmp) / "holdout-report.json"

            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "calibrate",
                    str(root),
                    "--pixel",
                    "off",
                    "--model-path",
                    str(model),
                    "--manifest",
                    str(manifest),
                    "--split",
                    "val",
                    "--eval-split",
                    "test",
                    "--out",
                    str(calibration),
                    "--eval-out",
                    str(holdout_eval),
                    "--holdout-report-out",
                    str(holdout_report),
                ],
                check=True,
                cwd=Path(__file__).resolve().parents[2],
                stdout=subprocess.DEVNULL,
            )

            report = _mapping(json.loads(holdout_report.read_text(encoding="utf-8")))

        self.assertEqual(report["status"], "computed")
        self.assertEqual(report["threshold_source"], "holdout_calibration")
        self.assertIn("confidence_intervals", report)
        self.assertIn("reliability_bins", json.dumps(report))
        self.assertIn("brier_score", json.dumps(report))

    def test_calibrate_cli_rejects_hidden_final_threshold_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            manifest = Path(tmp) / "manifest.json"
            model = Path(tmp) / "score-profile.json"
            records = _write_dataset(root, manifest, val_pairs=12, test_pairs=12)
            hidden_records = [
                {**record, "split": "hidden-final" if record["split"] == "val" else record["split"]}
                for record in records
            ]
            manifest.write_text(json.dumps({"records": hidden_records}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            _write_score_profile(model, hidden_records)
            calibration = Path(tmp) / "hidden-final-calibration.json"

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "calibrate",
                    str(root),
                    "--pixel",
                    "off",
                    "--model-path",
                    str(model),
                    "--manifest",
                    str(manifest),
                    "--split",
                    "hidden-final",
                    "--out",
                    str(calibration),
                ],
                check=False,
                cwd=Path(__file__).resolve().parents[2],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )

        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("hidden-final data is report-only", completed.stderr)
        self.assertFalse(calibration.exists())

    def test_scan_benchmark_and_release_load_calibration_contracts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "dataset"
            manifest = work / "manifest.json"
            model = work / "score-profile.json"
            records = _write_dataset(root, manifest, val_pairs=3, test_pairs=2)
            _write_score_profile(model, records)
            calibration = work / "calibration.json"
            calibration.write_text(
                _canonical_json(calibrate_dataset(root, pixel_mode="off", model_path=model, manifest_path=manifest, split="val")),
                encoding="utf-8",
            )

            scan_out = work / "scan.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "scan",
                    str(root),
                    "--recursive",
                    "--model-path",
                    str(model),
                    "--calibration",
                    str(calibration),
                    "--json-out",
                    str(scan_out),
                    "--format",
                    "json",
                ],
                check=True,
                cwd=Path(__file__).resolve().parents[2],
                stdout=subprocess.DEVNULL,
            )
            scan_payload = json.loads(scan_out.read_text(encoding="utf-8"))
            benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[model], manifest_path=manifest, calibration_path=calibration, split="test")
            relative_benchmark = run_benchmark(
                root,
                pixel_modes=["off"],
                model_paths=[model],
                manifest_path=Path(os.path.relpath(manifest)),
                calibration_path=Path(os.path.relpath(calibration)),
                split="test",
            )
            alternate_manifest = work / "alternate-manifest.json"
            alternate_manifest.write_text(json.dumps({"records": records}, sort_keys=True) + "\n", encoding="utf-8")
            stale_benchmark = run_benchmark(root, pixel_modes=["off"], model_paths=[model], manifest_path=alternate_manifest, calibration_path=calibration, split="test")
            eval_calibration = work / "eval-calibration.json"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "eval",
                    str(root),
                    "--manifest",
                    str(manifest),
                    "--split",
                    "test",
                    "--pixel",
                    "off",
                    "--model-path",
                    str(model),
                    "--calibration",
                    str(calibration),
                    "--calibration-out",
                    str(eval_calibration),
                ],
                check=True,
                cwd=Path(__file__).resolve().parents[2],
                stdout=subprocess.DEVNULL,
            )
            eval_calibration_payload = _mapping(json.loads(eval_calibration.read_text(encoding="utf-8")))
            release_root = _write_release_artifacts(work, calibration, manifest)
            release_check = _benchmark_artifact_checks(release_root)

        scan_calibration = _mapping(_mapping(scan_payload).get("calibration"))
        benchmark_row = _mapping(_sequence(benchmark.get("rows"))[0])
        relative_benchmark_row = _mapping(_sequence(relative_benchmark.get("rows"))[0])
        stale_benchmark_row = _mapping(_sequence(stale_benchmark.get("rows"))[0])
        release_contract = _mapping(release_check.get("calibration_contract"))
        self.assertTrue(scan_calibration["loaded"])
        self.assertEqual(scan_calibration["threshold_source"], "calibration")
        self.assertEqual(benchmark_row["threshold_source"], "calibration")
        self.assertEqual(_mapping(benchmark_row.get("calibration_status"))["status"], "current")
        self.assertEqual(_mapping(relative_benchmark_row.get("calibration_status"))["status"], "current")
        self.assertEqual(_mapping(stale_benchmark_row.get("calibration_status"))["status"], "stale")
        self.assertIn("calibration_status_stale", _sequence(_mapping(stale_benchmark_row.get("quality_gate")).get("issues")))
        self.assertEqual(_sequence(_mapping(eval_calibration_payload.get("calibration_contract")).get("split_filter")), ["test"])
        self.assertTrue(release_contract["ready"])

    def test_wave9_calibration_v2_blocks_same_split_threshold_and_reports_operating_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            manifest = Path(tmp) / "manifest.json"
            model = Path(tmp) / "score-profile.json"
            records = _write_dataset(root, manifest, val_pairs=12, test_pairs=12)
            _write_score_profile(model, records)

            evaluation = evaluate_dataset(
                root,
                pixel_mode="off",
                model_path=model,
                manifest_path=manifest,
                split="test",
                auto_threshold=True,
                calibration_target_false_positive_rate=0.05,
            )
            benchmark = run_benchmark(
                root,
                pixel_modes=["off"],
                model_paths=[model],
                manifest_path=manifest,
                split="test",
                auto_threshold=True,
                target_false_positive_rate=0.05,
            )

        self.assertFalse(evaluation["auto_threshold_applied"])
        self.assertIn("auto_threshold_requires_distinct_calibration_split", _sequence(evaluation["auto_threshold_blockers"]))
        operating_point = _mapping(evaluation["calibration_operating_point"])
        split_policy = _mapping(operating_point["split_policy"])
        self.assertEqual(operating_point["initial_threshold"], 67)
        self.assertEqual(operating_point["active_threshold"], 67)
        self.assertEqual(operating_point["target_false_positive_rate"], 0.05)
        self.assertEqual(operating_point["l3_target_false_positive_rate"], 0.10)
        self.assertEqual(split_policy["leakage_status"], "blocked_same_split")
        intervals = _mapping(evaluation["confidence_intervals"])
        for key in ("auroc_95ci", "average_precision_95ci", "false_positive_rate_95ci", "false_negative_rate_95ci", "equal_error_rate_95ci"):
            self.assertIn(key, intervals)
        manual_review = _mapping(evaluation["manual_review"])
        self.assertFalse(manual_review["required"])

        row = _mapping(_sequence(benchmark["rows"])[0])
        self.assertEqual(row["active_threshold"], evaluation["threshold"])
        self.assertEqual(row["target_false_positive_rate"], 0.05)
        self.assertIn("calibration_operating_point", row)
        self.assertIn("confidence_intervals", row)
        self.assertIn("manual_review", row)


def _write_dataset(root: Path, manifest: Path, *, val_pairs: int, test_pairs: int) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for split, pairs in (("val", val_pairs), ("test", test_pairs)):
        for index in range(pairs):
            records.append(_write_record(root, split, "ai", index))
            records.append(_write_record(root, split, "real", index))
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"records": records}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return records


def _write_record(root: Path, split: str, label: str, index: int) -> dict[str, str]:
    path = root / split / label / f"{label}-{index}.png"
    _write_rgb_png(path, color=(240, 64, 64) if label == "ai" else (64, 96, 160))
    return {"path": str(path), "label": label, "split": split, "source": "task10"}


def _write_score_profile(path: Path, records: list[dict[str, str]]) -> None:
    score_map = {record["path"]: 0.92 if record["label"] == "ai" else 0.08 for record in records}
    path.write_text(json.dumps({"name": "task10 profile", "profile_id": "task10-profile", "score_map": score_map}, indent=2), encoding="utf-8")


def _write_strong_holdout_report(path: Path, manifest: Path) -> None:
    manifest_sha = _sha256(manifest)
    path.write_text(
        json.dumps(
            {
                "version": "holdout-calibration-report-v1",
                "root": str(path.parent),
                "manifest_path": str(manifest),
                "calibration_split": ["val"],
                "test_split": ["test"],
                "calibration_contract": {
                    "version": "calibration-contract-v1",
                    "manifest_path": str(manifest),
                    "manifest_sha256": manifest_sha,
                    "split_filter": ["val"],
                    "split_id": "sha256:calibration",
                    "media": "image",
                    "profile_id": "task10-profile",
                    "threshold": 50,
                },
                "test_evaluation": {
                    "threshold": 50,
                    "threshold_source": "holdout_calibration",
                    "metrics": {
                        "samples": 200,
                        "true_positive": 100,
                        "false_positive": 0,
                        "true_negative": 100,
                        "false_negative": 0,
                        "precision": 1.0,
                        "recall": 1.0,
                        "false_positive_rate": 0.0,
                        "auroc": 0.99,
                        "average_precision": 0.99,
                    },
                    "items": _holdout_items(true_positive=100, false_positive=0, true_negative=100, false_negative=0),
                },
            },
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_same_split_auto_threshold_holdout_report(path: Path, manifest: Path) -> None:
    manifest_sha = _sha256(manifest)
    path.write_text(
        json.dumps(
            {
                "version": "holdout-calibration-report-v1",
                "root": str(path.parent),
                "manifest_path": str(manifest),
                "calibration_split": ["test"],
                "test_split": ["test"],
                "calibration_contract": {
                    "version": "calibration-contract-v1",
                    "manifest_path": str(manifest),
                    "manifest_sha256": manifest_sha,
                    "split_filter": ["test"],
                    "split_id": "sha256:same-split",
                    "media": "image",
                    "profile_id": "task10-profile",
                    "threshold": 50,
                },
                "test_evaluation": {
                    "threshold": 50,
                    "threshold_source": "auto_calibration",
                    "auto_threshold": True,
                    "auto_threshold_applied": True,
                    "auto_threshold_blockers": [],
                    "calibration_operating_point": {
                        "split_policy": {
                            "calibration_split": ["test"],
                            "evaluation_split": ["test"],
                            "leakage_status": "same_split_leakage",
                            "same_split_threshold_claim_allowed": False,
                        }
                    },
                    "metrics": {
                        "samples": 200,
                        "true_positive": 100,
                        "false_positive": 0,
                        "true_negative": 100,
                        "false_negative": 0,
                        "precision": 1.0,
                        "recall": 1.0,
                        "false_positive_rate": 0.0,
                        "auroc": 0.99,
                        "average_precision": 0.99,
                    },
                    "items": _holdout_items(true_positive=100, false_positive=0, true_negative=100, false_negative=0),
                },
            },
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_metric_confidence_miss_holdout_report(path: Path, manifest: Path) -> None:
    manifest_sha = _sha256(manifest)
    path.write_text(
        json.dumps(
            {
                "version": "holdout-calibration-report-v1",
                "root": str(path.parent),
                "manifest_path": str(manifest),
                "calibration_split": ["val"],
                "test_split": ["test"],
                "calibration_contract": {
                    "version": "calibration-contract-v1",
                    "manifest_path": str(manifest),
                    "manifest_sha256": manifest_sha,
                    "split_filter": ["val"],
                    "split_id": "sha256:calibration",
                    "media": "image",
                    "profile_id": "task10-profile",
                    "threshold": 50,
                },
                "test_evaluation": {
                    "threshold": 50,
                    "threshold_source": "holdout_calibration",
                    "confidence_intervals": {
                        "status": "computed",
                        "recall_95ci": [0.62, 0.88],
                        "false_positive_rate_95ci": [0.08, 0.16],
                        "false_negative_rate_95ci": [0.22, 0.38],
                    },
                    "metrics": {
                        "samples": 240,
                        "true_positive": 92,
                        "false_positive": 13,
                        "true_negative": 107,
                        "false_negative": 28,
                        "precision": 0.8761904762,
                        "recall": 0.7666666667,
                        "false_positive_rate": 0.1083333333,
                        "false_negative_rate": 0.2333333333,
                        "expected_calibration_error": 0.08,
                        "auroc": 0.91,
                        "average_precision": 0.92,
                    },
                    "items": _holdout_items(true_positive=92, false_positive=13, true_negative=107, false_negative=28),
                },
            },
            sort_keys=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_threshold_profile_ci_miss_holdout_report(path: Path, manifest: Path) -> None:
    _write_strong_holdout_report(path, manifest)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["threshold_profile"] = {
        "version": "w8-test-profile-v1",
        "source_split": ["val"],
        "held_out_split": ["test"],
        "sample_counts": {
            "calibration": {"positive": 100, "negative": 100, "total": 200},
            "held_out": {"positive": 100, "negative": 100, "total": 200},
        },
        "confidence_intervals": {"status": "computed", "recall": {"lower": 0.10, "upper": 0.90}},
        "updated_metrics": {
            "samples": 200,
            "recall": 1.0,
            "false_positive_rate": 0.0,
            "expected_calibration_error": 0.01,
            "reliability_bins": [],
        },
    }
    path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _write_release_artifacts(root: Path, calibration: Path, manifest: Path) -> Path:
    artifacts = root / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    for name in ("benchmark-scaffold.json", "benchmark.json", "local-pixel-detector-eval.json"):
        (artifacts / name).write_text("{}\n", encoding="utf-8")
    (artifacts / "support-matrix.md").write_text("# support\n", encoding="utf-8")
    (artifacts / "benchmark.md").write_text("# benchmark\n", encoding="utf-8")
    calibration_payload = json.loads(calibration.read_text(encoding="utf-8"))
    (artifacts / "calibration-report.json").write_text(json.dumps({"calibration_contract": calibration_payload["calibration_contract"]}, indent=2), encoding="utf-8")
    _write_strong_holdout_report(artifacts / "holdout-report.json", manifest)
    return root


def _holdout_items(*, true_positive: int, false_positive: int, true_negative: int, false_negative: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    rows.extend({"label": "ai", "predicted": "ai", "score": 90} for _ in range(true_positive))
    rows.extend({"label": "real", "predicted": "ai", "score": 90} for _ in range(false_positive))
    rows.extend({"label": "real", "predicted": "real", "score": 10} for _ in range(true_negative))
    rows.extend({"label": "ai", "predicted": "real", "score": 10} for _ in range(false_negative))
    return rows


def _write_rgb_png(path: Path, *, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    width = height = 2
    raw_rows = []
    row = bytes([0, *color, *color])
    for _ in range(height):
        raw_rows.append(row)
    payload = b"".join(raw_rows)
    chunks = [
        _png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)),
        _png_chunk(b"IDAT", zlib.compress(payload)),
        _png_chunk(b"IEND", b""),
    ]
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(chunks))


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise AssertionError(f"expected mapping, got {type(value).__name__}")
    return {str(key): item for key, item in value.items()}


def _sequence(value: object) -> list[object]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        raise AssertionError(f"expected sequence, got {type(value).__name__}")
    return list(value)


def _canonical_json(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _claim_rank(level: str) -> int:
    return {"L0": 0, "L1": 1, "L2": 2, "L3": 3, "L4": 4, "L5": 5}[level]
