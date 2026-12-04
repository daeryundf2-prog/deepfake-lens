# Deepfake Lens Center Operations Guide

센터 내부에서 Deepfake Lens를 딥페이크 구분기로 운영하기 위한 가이드입니다. 외부 판매가 아닌 내부 실사용 목적이며, 모든 claim은 `evidence-present-review-required` 수준으로 유지됩니다.

## 1. 사전 준비

### 1.1 의존성 설치

```sh
uv sync --extra detector
```

`detector` extra에는 `onnxruntime`, `transformers`, `torch` (CPU), `torchaudio`, `librosa`, `soundfile`가 포함됩니다. GPU가 없어도 `CPUExecutionProvider`로 추론이 가능합니다.

### 1.2 체크포인트 캐시 확인

```sh
python -m deepfake_lens models --cache-status
```

체크포인트는 `.deepfake-lens-cache/models/`에 저장됩니다. 저장소에 커밋되지 않습니다.

## 2. 디텍터 모델 설치

### 2.1 이미지 디텍터 프로파일 생성

```sh
python -m deepfake_lens models \
  --candidate community-forensics-vit-onnx \
  --checkpoint .deepfake-lens-cache/models/community-forensics-vit-onnx.onnx \
  --profile-out artifacts/profiles/community-forensics-vit-onnx-runtime-profile.json
```

### 2.2 프로파일 활성화

체크포인트를 다운로드한 후, 체크섬을 검증하고 라이선스를 승인하여 프로파일을 활성화합니다.

```sh
python -m deepfake_lens models \
  --activate-profile artifacts/profiles/community-forensics-vit-onnx-runtime-profile.json
```

활성화 조건:
- 체크포인트 파일 존재 + SHA-256 체크섬 일치
- 라이선스 승인 (`license_accepted: true`)

### 2.3 모델 스택 활성화

여러 디텍터를 앙상블로 사용하려면 스택 프로파일을 생성하고 활성화합니다.

```sh
python -m deepfake_lens models \
  --stack-out artifacts/stacks/strong-onnx-local.json \
  --stack-model artifacts/profiles/community-forensics-vit-onnx-runtime-profile.json:3 \
  --stack-model artifacts/profiles/ai-source-detector-onnx-runtime-profile.json:2 \
  --stack-model artifacts/profiles/bombek-siglip-dinov2-hf-runtime-profile.json:2 \
  --stack-model artifacts/profiles/xrayon-convnext-ai-images-detector-runtime-profile.json:2

python -m deepfake_lens models --activate-stack artifacts/stacks/strong-onnx-local.json
```

## 3. 데이터셋 준비

### 3.1 레벨 4 평가용 holdout 데이터셋

| 데이터셋 | 레인 | 다운로드 | 라이선스 |
| --- | --- | --- | --- |
| GenImage | 이미지 | https://github.com/GenImage-Dataset/GenImage | upstream terms |
| ASVspoof 2021 LA | 오디오 | https://zenodo.org/records/4835108 | ODC Open Database License v1.0 |
| FaceForensics++ | 비디오 | https://github.com/ondyari/FaceForensics | request access |
| DFDC | 비디오 | https://www.kaggle.com/c/deepfake-detection-challenge/data | Kaggle terms |

데이터셋은 `data/raw/<dataset-key>/`에 배치합니다. 저장소에 커밋하지 마세요.

### 3.2 매니페스트 생성

```sh
python -m deepfake_lens dataset-import data/raw/genimage --manifest-out artifacts/manifests/genimage.json
```

## 4. 레벨 4 게이트 평가

### 4.1 이미지 레벨 4 게이트

```sh
python -m deepfake_lens eval data/raw/genimage \
  --model-path artifacts/profiles/community-forensics-vit-onnx-runtime-profile.json \
  --manifest artifacts/manifests/genimage.json \
  --split test \
  --eval-gate \
  --eval-gate-out artifacts/image-eval-gate.json
```

레벨 4 게이트 통과 조건:
- positive_count >= 500, negative_count >= 500
- AUROC >= 0.90, AP >= 0.90
- FPR <= 0.05, FNR <= 0.20, ECE <= 0.05

### 4.2 오디오/비디오 레벨 4 게이트

동일한 `eval --eval-gate` 명령을 사용합니다. 오디오는 ASVspoof holdout, 비디오는 FaceForensics++/DFDC holdout으로 평가합니다.

## 5. 임계값 캘리브레이션

```sh
python -m deepfake_lens calibrate data/raw/genimage \
  --model-path artifacts/profiles/community-forensics-vit-onnx-runtime-profile.json \
  --manifest artifacts/manifests/genimage.json \
  --target-fpr 0.01 \
  --out artifacts/threshold-profile.json
```

목표 FPR(기본 1%)을 만족하는 임계값을 자동 산출합니다.

## 6. 배치 스캔

### 6.1 단일 디텍터 스캔

```sh
python -m deepfake_lens scan /path/to/evidence \
  --model-path artifacts/profiles/community-forensics-vit-onnx-runtime-profile.json \
  --pixel deep \
  --format json \
  --json-out artifacts/scan-results.json \
  --cache \
  --resume \
  --workers 4 \
  --progress \
  --progress-jsonl artifacts/scan-progress.jsonl
```

### 6.2 퓨전 스택 스캔

```sh
python -m deepfake_lens scan /path/to/evidence \
  --fusion-profile artifacts/fusion-profile.json \
  --pixel deep \
  --format json \
  --json-out artifacts/scan-results.json \
  --html-out artifacts/scan-report.html
```

### 6.3 웹 앱

```sh
python -m deepfake_lens web --folder /path/to/evidence
```

브라우저에서 http://127.0.0.1:8080 으로 접속합니다. LAN 바인딩 없이 로컬 전용입니다.

## 7. 결과 해석

### 7.1 점수 의미

| 점수 | 밴드 | 의미 |
| --- | --- | --- |
| 67-100 | HIGH | 딥페이크 후보 신호 강함, 전문가 검토 필요 |
| 35-66 | MEDIUM | 검토 필요, 추가 증거 확인 권장 |
| 0-34 | LOW | 딥페이크 후보 신호 약함 |

### 7.2 why-flagged 근거

퓨전 결과의 `explanation.fusion_why_flagged`에 상위 3개 기여 컴포넌트가 표시됩니다. 예: `["external_model", "pixel", "metadata"]`

### 7.3 claim boundary

- 레벨 4 달성 시: `level-4-evidence-present-review-required` (운영자 해석 필요)
- L3 달성 시: `l3-evidence-present-review-required`
- 미달 시: `sample-only`

**주의**: 레벨 4 달성해도 "딥페이크 판정"이 아닙니다. 전문가 검토가 필요한 후보 신호입니다.

## 8. 워크플로우 요약

### 8.1 단계별 수동 실행

1. 의존성 설치: `uv sync --extra detector`
2. 데이터셋 다운로드: `data/raw/<dataset-key>/`
3. 디텍터 체크포인트 다운로드: `python scripts/download_detectors.py --out artifacts/download-report.json`
4. 디텍터 프로파일 생성 + 활성화: `models --profile-out` + `--activate-profile`
5. holdout 매니페스트 생성: `python scripts/build_holdout_manifest.py data/raw/genimage --lane image --out artifacts/holdout-manifest.json`
6. 레벨 4 게이트 평가: `eval --eval-gate --eval-gate-out artifacts/gate-eval.json`
7. 임계값 캘리브레이션: `python scripts/center_operations.py calibrate data/raw/genimage --target-fpr 0.01`
8. 배치 스캔: `python scripts/center_operations.py scan /path/to/evidence --workers 4`
9. 결과 해석: 점수 + why-flagged + claim boundary 확인
10. 전문가 검토: HIGH 밴드 결과에 대해 추가 확인

### 8.2 통합 자동 실행

```sh
python scripts/run_center_workflow.py /path/to/evidence \
  --holdout-root data/raw/genimage \
  --detector-keys community-forensics-vit-onnx,ai-source-detector-onnx \
  --target-fpr 0.01 \
  --workers 4 \
  --out-dir artifacts/center-workflow
```

통합 워크플로우는 다음 단계를 자동 실행합니다:
1. 체크포인트 캐시 상태 확인
2. 디텍터 체크포인트 다운로드
3. holdout 매니페스트 생성
4. 임계값 캘리브레이션
5. 배치 스캔
6. 보안 검사
7. readiness 보고서 생성

## 9. 제약사항

- 외부 판매/상용/법적/최종 판정 claim 금지
- 클라우드 업로드, 원격 추론 서버, LAN 바인딩, 텔레메트리 금지
- CUDA 필수 경로 없음 (CPU 추론 가능)
- 체크포인트 파일 저장소 커밋 금지
- 레벨 4 달성 후에도 운영자 없이 자동 판정 금지
