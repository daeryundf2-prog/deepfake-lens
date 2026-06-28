# Deepfake Lens Classifier Boundary

`deepfake-lens` is currently a local CLI and localhost web app for screening folders that contain images and text. Earlier prototype notes are archived in git history; this document now describes the active product boundary.

## Active Product

- Entry point: `python -m deepfake_lens` or the `deepfake-lens` console script.
- Primary workflow: scan a local folder, produce JSON/HTML/PDF review artifacts, and optionally run benchmark/calibration/model-profile checks.
- Runtime posture: local-first, no upload, no login, no cloud model dependency.
- Heavy detectors: optional profiles for local ONNX/TorchScript, trusted external commands, FSD-style source attribution, and weighted model stacks.

## Detector Boundary

The default scanner is a screening tool, not a truth engine.

- Metadata/provenance can provide strong source clues when present.
- Pixel experts are local heuristic signals unless a validated external model profile is supplied.
- Text analysis is style/phrase based and must not be used as sole high-stakes evidence.
- Missing metadata means `출처 단서 없음`, not human-made.
- Exact generator/source attribution requires explicit metadata or a validated optional source-attribution model.

## Release Claim Rule

Do not describe a build as model-backed or release-ready until a benchmark report records:

- clean and transformed dataset roots;
- sample counts and class balance;
- threshold and calibration profile;
- AUROC, average precision, TPR@FPR, and false-positive rate;
- per-source and per-transform results;
- model profile source URL, license note, checksum, and validation date.

The tiny `fixtures/deepfake-lens-sample` dataset is only a smoke fixture. It proves commands run; it does not prove detector quality.
