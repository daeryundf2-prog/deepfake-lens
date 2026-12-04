from __future__ import annotations

import json
import struct
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.headed_agbrowse_qa_evidence import copy_owned_screenshot
from scripts.headed_agbrowse_qa_evidence_bundle import (
    current_run_paths,
    reset_current_run_evidence,
    validate_current_run_bundle,
    write_current_run_manifest,
)
from scripts.headed_agbrowse_qa_evidence_png import png_dimensions
from scripts.headed_agbrowse_qa_types import QaCommandError


VIEWPORTS = ((375, 812),)
PRESERVED_HISTORY = (
    "baseline-dirty-state.txt",
    "baseline-test-red.txt",
    "debug-root-cause.md",
    "preflight.md",
    "t9-visual-review-baseline.json",
    "t9-visual-review-baseline.md",
    "verification.md",
    "visual-qa-review.md",
)


class HeadedAgbrowseQaTask9EvidenceTest(unittest.TestCase):
    def test_current_run_bundle_rejects_changed_owner_source_state(self) -> None:
        for relative in (
            "deepfake_lens/core_scan.py",
            "deepfake_lens/scan/web_payloads.py",
            "deepfake_lens/reporting/web_payloads.py",
        ):
            with self.subTest(relative=relative), TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                repo_root = root / "repo"
                evidence_dir = root / "evidence"
                source = repo_root / relative
                source.parent.mkdir(parents=True)
                source.write_text("CONTRACT = 'before'\n", encoding="utf-8")
                seed_declared_bundle(evidence_dir)
                write_current_run_manifest(evidence_dir, repo_root, VIEWPORTS)

                source.write_text("CONTRACT = 'after'\n", encoding="utf-8")
                verdict = validate_current_run_bundle(
                    evidence_dir, VIEWPORTS, repo_root=repo_root
                )

                self.assertFalse(verdict["passed"])
                self.assertIn("source-state-mismatch", verdict_failures(verdict))

    def test_current_run_bundle_rejects_repository_redirect(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo_root = root / "repo"
            redirected_root = root / "redirected"
            evidence_dir = root / "evidence"
            source = repo_root / "deepfake_lens" / "scan" / "web_payloads.py"
            redirected_source = (
                redirected_root / "deepfake_lens" / "scan" / "web_payloads.py"
            )
            source.parent.mkdir(parents=True)
            redirected_source.parent.mkdir(parents=True)
            source.write_text("CONTRACT = 'trusted'\n", encoding="utf-8")
            redirected_source.write_text("CONTRACT = 'redirected'\n", encoding="utf-8")
            seed_declared_bundle(evidence_dir)
            write_current_run_manifest(evidence_dir, redirected_root, VIEWPORTS)

            verdict = validate_current_run_bundle(
                evidence_dir, VIEWPORTS, repo_root=repo_root
            )

            self.assertFalse(verdict["passed"])
            self.assertIn("repository-mismatch", verdict_failures(verdict))

    def test_owned_screenshot_rejects_external_and_non_png_sources(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            browser_home = root / "home"
            browser_home.mkdir()
            external = root / "external.png"
            write_png(external, 375, 812)
            bad = browser_home / "bad.png"
            bad.write_text("not png", encoding="utf-8")
            with self.assertRaises(QaCommandError):
                copy_owned_screenshot(external, browser_home, root / "copy.png", 375, 812)
            with self.assertRaises(QaCommandError):
                copy_owned_screenshot(bad, browser_home, root / "copy.png", 375, 812)

    def test_owned_screenshot_records_uniform_hidpi_raster_scale(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            browser_home = root / "home"
            browser_home.mkdir()
            source = browser_home / "screenshot.png"
            write_png(source, 750, 1624)

            capture = copy_owned_screenshot(source, browser_home, root / "copy.png", 375, 812)

            self.assertEqual(capture["width"], 375)
            self.assertEqual(capture["height"], 812)
            self.assertEqual(capture["imageWidth"], 750)
            self.assertEqual(capture["imageHeight"], 1624)
            self.assertEqual(capture["screenshotScaleFactor"], 2)

    def test_mixed_rerun_resets_known_files_and_excludes_preserved_history(
        self,
    ) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            history = root / "baseline-failed"
            history.mkdir()
            (history / "old.png").write_bytes(b"historical")
            seed_declared_bundle(root)
            (root / "commands.log").write_text("stale\n", encoding="utf-8")

            reset_current_run_evidence(root, VIEWPORTS)
            seed_declared_bundle(root)
            write_current_run_manifest(root, root, VIEWPORTS)

            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            self.assertNotIn("baseline-failed/old.png", artifact_paths(manifest))
            self.assertEqual((history / "old.png").read_bytes(), b"historical")

    def test_missing_root_receipt_or_scan_wait_fails_bundle(self) -> None:
        for relative in ("interaction.log", "375x812/scan-wait.json"):
            with self.subTest(relative=relative), TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                seed_declared_bundle(root)
                write_current_run_manifest(root, root, VIEWPORTS)
                (root / relative).unlink()

                verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

                self.assertFalse(verdict["passed"])
                failures = verdict["failures"]
                self.assertIsInstance(failures, list)
                assert isinstance(failures, list)
                self.assertIn(f"missing:{relative}", failures)

    def test_preserved_historical_root_evidence_is_accepted_and_not_declared(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            for filename in PRESERVED_HISTORY:
                (root / filename).write_text("historical\n", encoding="utf-8")
            write_current_run_manifest(root, root, VIEWPORTS)

            verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            claim = json.loads((root / "DoneClaim.json").read_text(encoding="utf-8"))

            self.assertTrue(verdict["passed"], verdict["failures"])
            self.assertTrue(set(PRESERVED_HISTORY).isdisjoint(artifact_paths(manifest)))
            self.assertTrue(set(PRESERVED_HISTORY).isdisjoint(claim["declaredEvidence"]))

    def test_allowed_historical_directories_are_accepted_and_not_declared(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            for directory in ("baseline-failed", "static-checks"):
                history = root / directory / "nested"
                history.mkdir(parents=True)
                (history / "old.txt").write_text("historical\n", encoding="utf-8")
            write_current_run_manifest(root, root, VIEWPORTS)

            verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

            self.assertTrue(verdict["passed"], verdict["failures"])

    def test_arbitrary_and_hidden_directory_payloads_fail_bundle(self) -> None:
        for relative in ("arbitrary-unexpected/nested/payload.txt", ".hidden/payload.txt"):
            with self.subTest(relative=relative), TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                seed_declared_bundle(root)
                write_current_run_manifest(root, root, VIEWPORTS)
                payload = root / relative
                payload.parent.mkdir(parents=True)
                payload.write_text("surprise\n", encoding="utf-8")

                verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

                self.assertFalse(verdict["passed"])
                failures = verdict["failures"]
                self.assertIsInstance(failures, list)
                assert isinstance(failures, list)
                self.assertIn(f"unexpected:{relative}", failures)

    def test_symlinked_file_and_directory_entries_fail_bundle(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            write_current_run_manifest(root, root, VIEWPORTS)
            outside = root.parent / f"{root.name}-outside.txt"
            outside.write_text("outside\n", encoding="utf-8")
            external_dir = root.parent / f"{root.name}-outside-dir"
            external_dir.mkdir()
            try:
                (root / "linked-file").symlink_to(outside)
                (root / "linked-dir").symlink_to(external_dir, target_is_directory=True)

                verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

                self.assertFalse(verdict["passed"])
                failures = verdict["failures"]
                self.assertIsInstance(failures, list)
                assert isinstance(failures, list)
                self.assertIn("unexpected:linked-file", failures)
                self.assertIn("unexpected:linked-dir", failures)
            finally:
                outside.unlink()
                external_dir.rmdir()

    def test_expected_artifact_symlink_fails_bundle(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            write_current_run_manifest(root, root, VIEWPORTS)
            expected = root / "commands.log"
            outside = root.parent / f"{root.name}-outside.log"
            outside.write_bytes(expected.read_bytes())
            try:
                expected.unlink()
                expected.symlink_to(outside)

                verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

                self.assertFalse(verdict["passed"])
                self.assertIn("symlink:commands.log", verdict_failures(verdict))
            finally:
                outside.unlink()

    def test_duplicate_manifest_path_fails_bundle(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            write_current_run_manifest(root, root, VIEWPORTS)
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["artifacts"].append(dict(manifest["artifacts"][0]))
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

            self.assertFalse(verdict["passed"])
            self.assertIn(
                f"manifest-duplicate-path:{manifest['artifacts'][0]['path']}",
                verdict_failures(verdict),
            )

    def test_done_claim_and_cleanup_receipt_must_agree(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            cleanup_path = root / "cleanup-receipt.json"
            cleanup = json.loads(cleanup_path.read_text(encoding="utf-8"))
            cleanup["passed"] = False
            cleanup_path.write_text(json.dumps(cleanup), encoding="utf-8")
            write_current_run_manifest(root, root, VIEWPORTS)

            verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

            self.assertFalse(verdict["passed"])
            failures = verdict_failures(verdict)
            self.assertIn("cleanup-receipt-not-passed", failures)
            self.assertIn("done-claim-cleanup-mismatch", failures)

    def test_unexpected_current_run_file_fails_bundle(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            seed_declared_bundle(root)
            write_current_run_manifest(root, root, VIEWPORTS)
            unexpected = root / "375x812" / "nested" / "unexpected.txt"
            unexpected.parent.mkdir()
            unexpected.write_text(
                "surprise", encoding="utf-8"
            )

            verdict = validate_current_run_bundle(root, VIEWPORTS, repo_root=root)

            self.assertFalse(verdict["passed"])
            failures = verdict["failures"]
            self.assertIsInstance(failures, list)
            assert isinstance(failures, list)
            self.assertIn("unexpected:375x812/nested/unexpected.txt", failures)

    def test_png_rejects_pseudo_png_bad_crc_and_missing_iend(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pseudo = root / "pseudo.png"
            pseudo.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + struct.pack(">I4sII", 13, b"IHDR", 375, 812)
                + b"\x08\x06\x00\x00\x00"
            )
            bad_crc = root / "bad-crc.png"
            write_png(bad_crc, 375, 812)
            damaged = bytearray(bad_crc.read_bytes())
            damaged[29] ^= 1
            bad_crc.write_bytes(damaged)
            missing_iend = root / "missing-iend.png"
            write_png(missing_iend, 375, 812, include_iend=False)

            for path in (pseudo, bad_crc, missing_iend):
                with self.subTest(path=path.name), self.assertRaises(QaCommandError):
                    png_dimensions(path)

    def test_png_accepts_valid_one_and_two_x_rasters(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            one_x = root / "one.png"
            two_x = root / "two.png"
            write_png(one_x, 375, 812)
            write_png(two_x, 750, 1624)

            self.assertEqual(png_dimensions(one_x), (375, 812))
            self.assertEqual(png_dimensions(two_x), (750, 1624))

    def test_screenshot_rejects_nonuniform_and_noninteger_raster_scale(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            browser_home = root / "browser"
            browser_home.mkdir()
            for name, dimensions in (
                ("nonuniform.png", (750, 812)),
                ("fractional.png", (751, 1624)),
            ):
                source = browser_home / name
                write_png(source, *dimensions)
                with self.subTest(name=name), self.assertRaises(QaCommandError):
                    copy_owned_screenshot(
                        source, browser_home, root / "copy.png", 375, 812
                    )


def seed_declared_bundle(root: Path) -> None:
    for relative in current_run_paths(VIEWPORTS, include_manifest=False):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".json":
            path.write_text("{}\n", encoding="utf-8")
        elif path.suffix == ".png":
            write_png(path, 375, 812)
        else:
            path.write_text("receipt\n", encoding="utf-8")
    cleanup = {"passed": True, "ownedOnly": True}
    (root / "cleanup-receipt.json").write_text(
        json.dumps(cleanup), encoding="utf-8"
    )
    (root / "DoneClaim.json").write_text(
        json.dumps(
            {
                "declaredEvidence": list(current_run_paths(VIEWPORTS)),
                "passed": True,
                "evidenceValidation": {"passed": True},
                "cleanup": cleanup,
                "viewports": {"375x812": {"passed": True}},
            }
        ),
        encoding="utf-8",
    )


def artifact_paths(manifest: dict[str, object]) -> set[str]:
    artifacts = manifest["artifacts"]
    assert isinstance(artifacts, list)
    return {str(row["path"]) for row in artifacts if isinstance(row, dict)}


def verdict_failures(verdict: dict[str, object]) -> list[str]:
    failures = verdict["failures"]
    assert isinstance(failures, list)
    return [str(failure) for failure in failures]


def write_png(
    path: Path, width: int, height: int, *, include_iend: bool = True
) -> None:
    raw = b"\x00" + b"\x00\x00\x00\xff" * width
    chunks = [png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))]
    chunks.append(png_chunk(b"IDAT", zlib.compress(raw * height)))
    if include_iend:
        chunks.append(png_chunk(b"IEND", b""))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(chunks))


def png_chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


if __name__ == "__main__":
    unittest.main()
