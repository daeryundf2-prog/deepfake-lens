# Deepfake Lens Privacy Guide

Deepfake Lens is designed for local authorized triage. Privacy posture is part of release readiness, not a separate afterthought.

## Local-Only Defaults

- CLI scan, eval, train, report, and release commands run on local files.
- Web UI binds to `127.0.0.1` by default.
- External model command execution is opt-in and must be represented in profile evidence.
- Case reports can redact paths and omit original media copies.

## Operator Privacy Steps

1. Keep source media in a controlled local folder.
2. Use `--redact-paths` for case reports that leave the operator machine.
3. Avoid `--include-original-media` unless explicit authorization exists.
4. Save `security-check.json` with release evidence.
5. Record unsupported and timeout results instead of retrying indefinitely.

## Data Retention

Keep generated artifacts only as long as the case, benchmark, or release process requires them. Remove private media before publishing any repository, package, or release bundle.
