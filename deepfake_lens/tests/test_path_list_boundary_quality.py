from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deepfake_lens.core import scan_directory
from deepfake_lens.large_scan import load_path_list, write_large_scan_plan


class PathListBoundaryQualityTest(unittest.TestCase):
    def test_scan_rejects_absolute_outside_path_list_before_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            outside = work / "outside.txt"
            root.mkdir()
            outside.write_text("As an AI language model, I can help.", encoding="utf-8")
            manifest = work / "outside.paths"
            manifest.write_text(f"{outside}\n", encoding="utf-8")
            artifacts = _scan_artifacts(work)

            with self.assertRaises(ValueError) as raised:
                scan_directory(
                    root,
                    path_list=load_path_list(manifest),
                    cache_path=artifacts.cache_path,
                    hash_db_path=artifacts.hash_db_path,
                    progress_path=artifacts.progress_path,
                )

            self.assertIn("path-list entry escapes scan folder", str(raised.exception))
            self.assertFalse(artifacts.cache_path.exists())
            self.assertFalse(artifacts.hash_db_path.exists())
            self.assertFalse(artifacts.progress_path.exists())

    def test_scan_rejects_parent_traversal_path_list_before_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            root.mkdir()
            (work / "outside.txt").write_text("outside", encoding="utf-8")
            manifest = work / "traversal.paths"
            manifest.write_text("../outside.txt\n", encoding="utf-8")
            artifacts = _scan_artifacts(work)

            with self.assertRaises(ValueError) as raised:
                scan_directory(
                    root,
                    path_list=load_path_list(manifest),
                    cache_path=artifacts.cache_path,
                    hash_db_path=artifacts.hash_db_path,
                    progress_path=artifacts.progress_path,
                )

            self.assertIn("path-list entry escapes scan folder", str(raised.exception))
            self.assertFalse(artifacts.cache_path.exists())
            self.assertFalse(artifacts.hash_db_path.exists())
            self.assertFalse(artifacts.progress_path.exists())

    def test_scan_rejects_symlink_escape_even_when_symlinks_are_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            root.mkdir()
            outside = work / "outside.txt"
            outside.write_text("outside", encoding="utf-8")
            link = root / "escape.txt"
            link.symlink_to(outside)
            manifest = work / "symlink.paths"
            manifest.write_text("escape.txt\n", encoding="utf-8")
            artifacts = _scan_artifacts(work)

            with self.assertRaises(ValueError) as raised:
                scan_directory(
                    root,
                    path_list=load_path_list(manifest),
                    allow_symlinks=True,
                    cache_path=artifacts.cache_path,
                    hash_db_path=artifacts.hash_db_path,
                    progress_path=artifacts.progress_path,
                )

            self.assertIn("path-list entry escapes scan folder", str(raised.exception))
            self.assertFalse(artifacts.cache_path.exists())
            self.assertFalse(artifacts.hash_db_path.exists())
            self.assertFalse(artifacts.progress_path.exists())

    def test_scan_accepts_relative_in_root_path_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            root.mkdir()
            (root / "inside.txt").write_text("As an AI language model, I can help.", encoding="utf-8")
            manifest = work / "inside.paths"
            manifest.write_text("inside.txt\n", encoding="utf-8")

            summary, items = scan_directory(root, path_list=load_path_list(manifest))

            self.assertEqual(summary.total, 1)
            self.assertEqual(items[0].path, "inside.txt")

    def test_scan_accepts_absolute_in_root_path_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            root.mkdir()
            inside = root / "inside.txt"
            inside.write_text("As an AI language model, I can help.", encoding="utf-8")
            manifest = work / "inside-absolute.paths"
            manifest.write_text(f"{inside}\n", encoding="utf-8")

            summary, items = scan_directory(root, path_list=load_path_list(manifest))

            self.assertEqual(summary.total, 1)
            self.assertEqual(items[0].path, "inside.txt")

    def test_scan_uses_validated_resolved_path_after_symlink_target_swap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            root.mkdir()
            inside = root / "inside.txt"
            outside = work / "outside.txt"
            inside.write_text("ordinary human note", encoding="utf-8")
            outside.write_text("As an AI language model, I can help.", encoding="utf-8")
            outside_sha = hashlib.sha256(outside.read_bytes()).hexdigest()
            link = root / "escape.txt"
            link.symlink_to(inside)
            manifest = work / "swap.paths"
            manifest.write_text("escape.txt\n", encoding="utf-8")
            artifacts = _scan_artifacts(work)
            original_resolve = Path.resolve
            swapped = False

            def swap_link_after_validation_target_resolves(path: Path, strict: bool = False) -> Path:
                nonlocal swapped
                resolved = original_resolve(path, strict=strict)
                if path == link and not swapped:
                    swapped = True
                    path.unlink()
                    path.symlink_to(outside)
                return resolved

            with patch.object(Path, "resolve", swap_link_after_validation_target_resolves):
                summary, items = scan_directory(
                    root,
                    allow_symlinks=True,
                    path_list=load_path_list(manifest),
                    cache_path=artifacts.cache_path,
                    hash_db_path=artifacts.hash_db_path,
                    progress_path=artifacts.progress_path,
                )

            hash_payload = json.loads(artifacts.hash_db_path.read_text(encoding="utf-8"))
            cache_text = artifacts.cache_path.read_text(encoding="utf-8")
            progress_text = artifacts.progress_path.read_text(encoding="utf-8")
            self.assertTrue(swapped)
            self.assertEqual(summary.total, 1)
            self.assertEqual(items[0].path, "inside.txt")
            self.assertNotIn(outside_sha, hash_payload["hashes"])
            self.assertNotIn(outside_sha, cache_text)
            self.assertIn("inside.txt", progress_text)
            self.assertNotIn("escape.txt", progress_text)

    def test_large_scan_generated_relative_chunk_path_list_still_scans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "scan-root"
            root.mkdir()
            (root / "a.txt").write_text("As an AI language model, I can help.", encoding="utf-8")
            (root / "b.txt").write_text("ordinary human note", encoding="utf-8")
            plan = write_large_scan_plan(work / "plan.json", root, chunk_dir=work / "chunks", recursive=True, chunk_size=1)
            first_chunk = plan["chunks"][0]
            self.assertIsInstance(first_chunk, dict)

            summary, items = scan_directory(root, path_list=load_path_list(Path(str(first_chunk["path_list"]))))

            self.assertEqual(summary.total, 1)
            self.assertEqual(len(items), 1)


class _ScanArtifacts:
    def __init__(self, work: Path) -> None:
        self.cache_path = work / "scan-cache.json"
        self.hash_db_path = work / "hash-db.json"
        self.progress_path = work / "progress.jsonl"


def _scan_artifacts(work: Path) -> _ScanArtifacts:
    return _ScanArtifacts(work)
