# Deepfake Lens Experiments

These scripts are optional research utilities. They are not required by the
local CLI install.

Expected optional dependencies for real training:

- `torch`
- `torchvision`
- `Pillow`

Recommended flow:

```sh
python -m deepfake_lens dataset data/raw --manifest-out artifacts/manifest.json --schema-out artifacts/schema.json --audit-out artifacts/audit.json --split-out artifacts/split.json
python -m deepfake_lens source-train data/raw --manifest artifacts/manifest.json --out artifacts/source-attribution.model.json
python -m deepfake_lens source-eval data/raw --manifest artifacts/manifest.json --model artifacts/source-attribution.model.json --out artifacts/source-attribution-eval.json
python experiments/train_detector.py --manifest artifacts/manifest.json --dry-run --out experiments/run-001
python experiments/train_detector.py --manifest artifacts/manifest.json --arch convnext_tiny --epochs 10 --out experiments/run-001
python experiments/export_onnx.py --checkpoint experiments/run-001/convnext_tiny.torchscript --out experiments/run-001/convnext_tiny.onnx
python -m deepfake_lens models --candidate aide-iclr-2025 --checkpoint experiments/run-001/convnext_tiny.onnx --profile-out experiments/run-001/onnx-runtime-profile.json
python -m deepfake_lens benchmark data/raw --pixel-modes deep --model-path experiments/run-001/runtime-profile.json --json-out experiments/run-001/benchmark.json
```

`train_detector.py` trains a local binary image detector, writes a TorchScript
checkpoint, state dict, runtime profile, history metadata, and a
`training-verification-v1` block. Keep the command outside the package
dependency set so the CLI remains lightweight.

Dataset manifests include `source_label`, `source_family`, and
`source_confidence` fields. The package-level `source-train` command provides
a no-dependency closed-set source-attribution baseline before optional PyTorch
training is available. It requires `real-camera` plus multiple known AI source
labels for a ready profile and rejects uncertain images as unknown instead of
forcing a generator claim. The experiment trainer still learns the binary
real-vs-AI detector, while dry runs report source-label coverage for neural
source-attribution follow-up work.

Do not publish checkpoints without dataset provenance, license notes, and a
calibration/benchmark report.
