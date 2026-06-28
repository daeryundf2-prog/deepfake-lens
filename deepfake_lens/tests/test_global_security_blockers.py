from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deepfake_lens.datasets import load_dataset_manifest, write_imported_manifest
from deepfake_lens.public_data import (
    download_public_aigc_sample,
    download_public_avgen_video_sample,
    download_public_project1_sample,
)


class GlobalSecurityBlockerTests(unittest.TestCase):
    def test_public_dataset_fetch_rejects_file_rows_url_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows_json = root / "rows.json"
            rows_json.write_text(json.dumps({"features": [], "rows": []}), encoding="utf-8")
            out_root = root / "dataset"

            with self.assertRaisesRegex(OSError, "unsupported URL scheme.*file"):
                download_public_aigc_sample(out_root, rows=1, rows_url=rows_json.as_uri())

            self.assertFalse((out_root / "aigc_rows.csv").exists())

    def test_public_dataset_fetch_rejects_ftp_project_zip_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "dataset"

            with self.assertRaisesRegex(OSError, "unsupported URL scheme.*ftp"):
                download_public_project1_sample(out_root, rows=1, zip_url="ftp://127.0.0.1/project1.zip")

            self.assertFalse((out_root / "SOURCE-Project1-processed.zip").exists())

    def test_public_dataset_fetch_rejects_untrusted_https_project_zip_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "dataset"

            with self.assertRaisesRegex(OSError, "untrusted URL host.*127.0.0.1"):
                download_public_project1_sample(out_root, rows=1, zip_url="https://127.0.0.1:1/project1.zip")

            self.assertFalse((out_root / "SOURCE-Project1-processed.zip").exists())

    def test_public_dataset_fetch_rejects_untrusted_row_download_urls_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_image = root / "row.png"
            local_image.write_bytes(b"fixture image bytes")
            rows_payload = json.dumps(
                {
                    "features": [
                        {"name": "label", "type": {"names": ["Real", "Fake"]}},
                        {"name": "generator", "type": {"names": ["Real", "Fixture"]}},
                    ],
                    "rows": [
                        {
                            "row_idx": 0,
                            "row": {"image": {"src": local_image.as_uri(), "width": 1, "height": 1}, "label": 0, "generator": 0},
                        },
                        {
                            "row_idx": 1,
                            "row": {"image": {"src": "ftp://127.0.0.1/image.jpg", "width": 1, "height": 1}, "label": 1, "generator": 1},
                        },
                    ],
                }
            ).encode("utf-8")

            with patch("deepfake_lens.public_data._read_url", return_value=rows_payload):
                summary = download_public_aigc_sample(root / "dataset", rows=2, rows_url="https://unit.test/rows")

        self.assertEqual(summary["downloaded"], 0)
        self.assertEqual(len(summary["errors"]), 2)
        self.assertTrue(all("unsupported URL scheme" in str(row["error"]) for row in summary["errors"]))

    def test_public_dataset_fetch_rejects_untrusted_https_row_download_urls_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rows_payload = json.dumps(
                {
                    "features": [
                        {"name": "label", "type": {"names": ["Real", "Fake"]}},
                        {"name": "generator", "type": {"names": ["Real", "Fixture"]}},
                    ],
                    "rows": [
                        {
                            "row_idx": 0,
                            "row": {"image": {"src": "https://127.0.0.1:1/image.png", "width": 1, "height": 1}, "label": 0, "generator": 0},
                        }
                    ],
                }
            ).encode("utf-8")

            with patch("deepfake_lens.public_data._read_url", return_value=rows_payload):
                summary = download_public_aigc_sample(root / "dataset", rows=1, rows_url="https://datasets-server.huggingface.co/rows")

        self.assertEqual(summary["downloaded"], 0)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("untrusted URL host", str(summary["errors"][0]["error"]))

    def test_public_dataset_fetch_rejects_untrusted_avgen_download_urls_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local_video = root / "video.mp4"
            local_video.write_bytes(b"fixture video bytes")
            tree_payload = [
                {"type": "file", "path": "Sora_2/animals/local.mp4", "size": local_video.stat().st_size, "download_url": local_video.as_uri()},
                {"type": "file", "path": "Sora_2/animals/ftp.mp4", "size": 10, "download_url": "ftp://127.0.0.1/video.mp4"},
            ]

            with patch("deepfake_lens.public_data._read_json_url", return_value=tree_payload):
                summary = download_public_avgen_video_sample(
                    root / "dataset",
                    models=["Sora_2"],
                    categories=["animals"],
                    per_model=2,
                )

        self.assertEqual(summary["downloaded"], 0)
        self.assertEqual(len(summary["errors"]), 2)
        self.assertTrue(all("unsupported URL scheme" in str(row["error"]) for row in summary["errors"]))

    def test_public_dataset_fetch_rejects_untrusted_https_avgen_download_urls_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tree_payload = [
                {"type": "file", "path": "Sora_2/animals/local.mp4", "size": 10, "download_url": "https://127.0.0.1:1/video.mp4"}
            ]

            with patch("deepfake_lens.public_data._read_json_url", return_value=tree_payload):
                summary = download_public_avgen_video_sample(
                    root / "dataset",
                    models=["Sora_2"],
                    categories=["animals"],
                    per_model=1,
                )

        self.assertEqual(summary["downloaded"], 0)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertIn("untrusted URL host", str(summary["errors"][0]["error"]))

    def test_dataset_manifest_loader_refuses_parent_traversal_before_materializing_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset_root = root / "dataset"
            dataset_root.mkdir()
            outside = root / "outside.dat"
            outside.write_bytes(b"outside fixture")
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "records": [
                            {
                                "path": "../outside.dat",
                                "label": "ai",
                                "split": "test",
                                "media_type": "image",
                                "source": "fixture",
                                "source_label": "fixture-generator",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/dataset",
                            }
                        ],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "path_traversal"):
                load_dataset_manifest(manifest, root=dataset_root)
            with self.assertRaisesRegex(ValueError, "path_traversal"):
                write_imported_manifest(manifest, root / "imported.json", root=dataset_root)

    def test_dataset_manifest_loader_refuses_cwd_relative_fallback_outside_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as cwd:
            root = Path(tmp)
            dataset_root = root / "dataset"
            dataset_root.mkdir()
            cwd_path = Path(cwd) / "cwd-only.dat"
            cwd_path.write_bytes(b"outside cwd fixture")
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "records": [
                            {
                                "path": "cwd-only.dat",
                                "label": "ai",
                                "split": "test",
                                "media_type": "image",
                                "source": "fixture",
                                "generator": "fixture-generator",
                                "source_label": "fixture-generator",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/dataset",
                            }
                        ],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "from pathlib import Path\n"
                        "from deepfake_lens.datasets import load_dataset_manifest\n"
                        "try:\n"
                        f"    load_dataset_manifest({str(manifest)!r}, root={str(dataset_root)!r})\n"
                        "except ValueError as exc:\n"
                        "    raise SystemExit(0 if 'path_traversal' in str(exc) else 8)\n"
                        "raise SystemExit(9)\n"
                    ),
                ],
                check=False,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=30,
            )

        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_dataset_manifest_loader_allows_absolute_paths_only_inside_declared_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset_root = root / "dataset"
            dataset_root.mkdir()
            inside = dataset_root / "inside.dat"
            inside.write_bytes(b"inside fixture")
            outside = root / "outside.dat"
            outside.write_bytes(b"outside fixture")
            inside_manifest = root / "inside.json"
            outside_manifest = root / "outside.json"
            base_row = {
                "label": "ai",
                "split": "test",
                "media_type": "image",
                "source": "fixture",
                "generator": "fixture-generator",
                "source_label": "fixture-generator",
                "license": "CC-BY-4.0",
                "citation_url": "https://example.test/dataset",
            }
            inside_manifest.write_text(json.dumps({"records": [base_row | {"path": str(inside)}]}) + "\n", encoding="utf-8")
            outside_manifest.write_text(json.dumps({"records": [base_row | {"path": str(outside)}]}) + "\n", encoding="utf-8")

            _, records = load_dataset_manifest(inside_manifest, root=dataset_root)
            with self.assertRaisesRegex(ValueError, "path_traversal"):
                load_dataset_manifest(outside_manifest, root=dataset_root)

        self.assertEqual(Path(records[0].path).resolve(strict=False), inside.resolve(strict=False))

    def test_split_manifest_validation_checks_mask_path_root_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset_root = root / "dataset"
            dataset_root.mkdir()
            outside_mask = root / "outside-mask.png"
            outside_mask.write_bytes(b"outside mask")
            manifest = root / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "records": [
                            {
                                "path": "inside.dat",
                                "mask_path": str(outside_mask),
                                "media_type": "image",
                                "label": "ai",
                                "split": "held-out",
                                "sha256": "a" * 64,
                                "source_label": "fixture-generator",
                                "source_dataset": "fixture",
                                "license": "CC-BY-4.0",
                                "citation_url": "https://example.test/dataset",
                                "label_source": "official_manifest",
                            }
                        ],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            completed = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "from deepfake_lens.datasets import validate_split_manifest\n"
                        f"validation = validate_split_manifest({str(manifest)!r}, root={str(dataset_root)!r})\n"
                        "raise SystemExit(0 if 'mask_path_traversal' in validation['blocker_codes'] else 7)\n"
                    ),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )

        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_report_scan_json_redact_paths_removes_absolute_sources_from_human_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "private-source"
            source_dir.mkdir()
            source_path = source_dir / "source-image.png"
            source_path.write_bytes(b"source bytes")
            scan_json = root / "scan.json"
            scan_json.write_text(
                json.dumps(
                    {
                        "summary": {"total": 1},
                        "items": [{"path": str(source_path), "status": "analyzed"}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            md_out = root / "report.md"
            html_out = root / "report.html"

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "report",
                    "--scan-json",
                    str(scan_json),
                    "--out",
                    str(root / "report.json"),
                    "--md-out",
                    str(md_out),
                    "--html-out",
                    str(html_out),
                    "--redact-paths",
                    "--no-extract-videos",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            human_report = md_out.read_text(encoding="utf-8") + "\n" + html_out.read_text(encoding="utf-8")

        self.assertNotIn(str(source_path), human_report)
        self.assertNotIn(str(scan_json), human_report)
        self.assertNotIn(str(root), human_report)
        self.assertIn("source-image.png", human_report)

    def test_report_scan_json_strict_redaction_removes_source_basenames_from_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_dir = root / "private-source"
            source_dir.mkdir()
            source_path = source_dir / "source-image.png"
            source_path.write_bytes(b"source bytes")
            scan_json = root / "scan.json"
            scan_json.write_text(
                json.dumps(
                    {
                        "summary": {"total": 1},
                        "items": [{"path": str(source_path), "status": "analyzed"}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            report_json = root / "report.json"
            md_out = root / "report.md"
            html_out = root / "report.html"

            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "deepfake_lens",
                    "report",
                    "--scan-json",
                    str(scan_json),
                    "--out",
                    str(report_json),
                    "--md-out",
                    str(md_out),
                    "--html-out",
                    str(html_out),
                    "--redact-paths",
                    "--strict-redaction",
                    "--no-extract-videos",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )

            self.assertEqual(completed.returncode, 0, completed.stderr)
            report_payload = json.loads(report_json.read_text(encoding="utf-8"))
            human_report = md_out.read_text(encoding="utf-8") + "\n" + html_out.read_text(encoding="utf-8")

        self.assertNotIn(str(source_path), human_report)
        self.assertNotIn(str(scan_json), human_report)
        self.assertNotIn(str(root), human_report)
        self.assertNotIn("source-image.png", human_report)
        self.assertNotIn("scan.json", human_report)
        self.assertIn("[redacted-basename]", human_report)
        self.assertEqual(report_payload["redaction_policy"], "strict_path_and_basename")


if __name__ == "__main__":
    unittest.main()
