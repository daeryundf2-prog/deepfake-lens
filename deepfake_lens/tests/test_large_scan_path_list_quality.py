from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deepfake_lens.core import scan_directory, scan_to_json_text
from deepfake_lens.large_scan import (
    build_scan_status,
    load_path_list,
    write_large_scan_plan,
    write_merged_scan_report,
    write_scan_status,
)


class LargeScanPathListQualityTest(unittest.TestCase):
    def test_generated_chunk_path_lists_scan_and_merge_when_entries_are_in_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            root = work / "library"
            root.mkdir()
            (root / "a.txt").write_text("As an AI language model, I can help.", encoding="utf-8")
            (root / "b.md").write_text("ordinary human note", encoding="utf-8")
            nested = root / "nested"
            nested.mkdir()
            (nested / "c.txt").write_text("결론적으로 다양한 관점에서 접근해야 합니다.", encoding="utf-8")

            plan = write_large_scan_plan(
                work / "large-scan-plan.json",
                root,
                chunk_dir=work / "chunks",
                recursive=True,
                chunk_size=2,
                workers=2,
                checkpoint_every=1,
            )

            reports: list[Path] = []
            manifest_entry_count = 0
            resolved_root = root.resolve()
            chunks = plan["chunks"]
            self.assertIsInstance(chunks, list)
            for chunk in chunks:
                self.assertIsInstance(chunk, dict)
                path_list = load_path_list(Path(str(chunk["path_list"])))
                manifest_entry_count += len(path_list)
                for manifest_entry in path_list:
                    resolved_entry = (manifest_entry if manifest_entry.is_absolute() else root / manifest_entry).resolve(strict=False)
                    self.assertEqual(resolved_entry.relative_to(resolved_root), manifest_entry)

                summary, items = scan_directory(
                    root,
                    recursive=True,
                    path_list=path_list,
                    cache_path=Path(str(chunk["cache_path"])),
                    checkpoint_every=1,
                    progress_path=Path(str(chunk["progress_jsonl"])),
                    workers=2,
                )
                result_path = Path(str(chunk["result_json"]))
                result_path.parent.mkdir(parents=True, exist_ok=True)
                result_path.write_text(scan_to_json_text(summary, items) + "\n", encoding="utf-8")
                reports.append(result_path)

                status = build_scan_status(
                    progress_path=Path(str(chunk["progress_jsonl"])),
                    cache_path=Path(str(chunk["cache_path"])),
                    scan_json_path=result_path,
                )
                self.assertEqual(status["status"], "complete")
                self.assertEqual(status["cache_items"], len(path_list))

            merged_path = work / "merged-scan.json"
            merged = write_merged_scan_report(merged_path, reports)
            status_path = work / "merged-status.json"
            merged_status = write_scan_status(status_path, build_scan_status(scan_json_path=merged_path))

            self.assertGreater(manifest_entry_count, 0)
            self.assertEqual(merged["summary"]["total"], manifest_entry_count)
            self.assertEqual(merged_status["status"], "complete")
            self.assertIn("scan-merge-v1", merged_path.read_text(encoding="utf-8"))
            self.assertIn("scan-status-v1", status_path.read_text(encoding="utf-8"))
