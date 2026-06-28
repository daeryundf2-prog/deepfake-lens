# Deepfake Lens Model And Data Install Guide

Deepfake Lens separates the core package from optional models and datasets. The default install keeps runtime dependencies local and minimal; heavier detectors, public datasets, and gated checkpoints are represented as explicit profile or manifest artifacts.

## Required Inventory For Enabled Profiles

Every enabled profile must include:

- `source_url`
- `license`
- `checkpoint_sha256`
- `model_card_path`
- `dataset_card_path`
- `redistribution`
- `install_mode`
- `commercial_use`

The release gate blocks enabled profiles that omit any of those fields. A dry-run or unsupported profile can stay documented, but it must not be marked enabled.

## Fail-Closed Adapter Contract

Every local detector adapter must return a complete unavailable payload when it cannot produce trustworthy inference:

- `available=false`
- `score=0`
- `confidence="unavailable"`
- `failure_code`
- `detail`
- `limitations`
- `claim_ceiling="unsupported"`

Required failure classes include missing dependency, missing checkpoint, timeout, malformed output, checksum mismatch, and license-gated profile. These outcomes are not negative evidence that a file is human-made; they only mean the optional profile did not contribute a usable model signal.

`models` lists profile availability with one of `ready`, `available`, `gated`, `unsupported`, or `sample-only`, plus a reason and claim ceiling. A profile can move toward `ready` only after license review, checkpoint checksum, model/data cards, profile-check output, calibration, and held-out benchmark evidence are recorded.

## Install Flow

1. Generate or import the dataset manifest.
2. Record checksums with the dataset audit outputs.
3. Create the model card and dataset card from local artifacts.
4. Store cards next to the profile or under a stable repo-relative path.
5. Run `python -m deepfake_lens release --out artifacts/release-check.json`.

## License Rules

- Bundled assets require redistribution and commercial-use review.
- User-provided checkpoints require a local path and checksum but should not be shipped in the release bundle.
- Account-gated or research-only assets must stay `manual-gated`, `dry-run-only`, or `unsupported` unless a written license review changes that status.
