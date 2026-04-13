"""
YOLOv8n 파인튜닝 스크립트.
HuggingFace digitize-pid-yolo 데이터셋으로 P&ID 심볼 탐지 모델 학습.

사전 조건:
    1. python download_dataset.py 가 먼저 완료되어야 함
       -> datasets/digitize_pid/data.yaml 이 존재해야 함

사용법:
    python finetune.py                              # 기본 설정 (50 epoch, batch 16)
    python finetune.py --epochs 100                 # epoch 변경
    python finetune.py --batch 8                    # 배치 사이즈 변경 (VRAM 부족 시)
    python finetune.py --model yolov8s.pt           # 더 큰 모델 (4070+ 권장)
    python finetune.py --device cpu                 # GPU 없을 때 (매우 느림)

산출물:
    runs/finetune_digitize_pid_<N>/
    ├── weights/
    │   ├── best.pt        ← 가장 중요. 이 파일을 user에게 전달
    │   └── last.pt
    ├── results.csv        ← 학습 곡선 데이터
    ├── confusion_matrix.png
    ├── results.png        ← 학습 곡선 시각화
    ├── val_batch0_pred.jpg ← 검증 이미지 예측 샘플
    └── args.yaml          ← 학습 설정 박제
"""
import argparse
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).parent
DEFAULT_DATA_YAML = THIS_DIR / "datasets" / "digitize_pid" / "data.yaml"
DEFAULT_PROJECT = THIS_DIR / "runs"


def check_environment():
    """학습 전 환경 점검"""
    print("=" * 60)
    print("환경 점검")
    print("=" * 60)

    issues = []

    # 1. PyTorch + CUDA
    try:
        import torch
        cuda_ok = torch.cuda.is_available()
        print(f"  PyTorch       : {torch.__version__}")
        print(f"  CUDA 사용 가능: {cuda_ok}")
        if cuda_ok:
            print(f"  GPU           : {torch.cuda.get_device_name(0)}")
            vram_gb = torch.cuda.get_device_properties(0).total_memory / 1e9
            print(f"  VRAM          : {vram_gb:.1f} GB")
            if vram_gb < 4:
                issues.append("VRAM 4GB 미만 - 배치 사이즈를 4 이하로 줄이세요")
        else:
            print(f"  ⚠️  CUDA 비활성화. CPU로 학습하면 매우 느립니다 (수 시간)")
            print(f"      해결: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121")
    except ImportError:
        issues.append("PyTorch 미설치 - pip install torch torchvision")

    # 2. Ultralytics
    try:
        from ultralytics import YOLO
        from ultralytics import __version__ as ultra_ver
        print(f"  Ultralytics   : {ultra_ver}")
    except ImportError:
        issues.append("Ultralytics 미설치 - pip install ultralytics")

    # 3. 데이터셋
    if not DEFAULT_DATA_YAML.exists():
        issues.append(f"데이터셋 없음: {DEFAULT_DATA_YAML}")
        issues.append("  -> 먼저 'python download_dataset.py' 실행 필요")
    else:
        print(f"  데이터셋      : {DEFAULT_DATA_YAML}")

    print()
    if issues:
        print("⚠️  문제 발견:")
        for i in issues:
            print(f"    - {i}")
        print()
        return False
    print("✅ 환경 점검 통과")
    print()
    return True


def train(args):
    """YOLOv8 파인튜닝 실행"""
    from ultralytics import YOLO

    print("=" * 60)
    print("학습 설정")
    print("=" * 60)
    print(f"  베이스 모델   : {args.model}")
    print(f"  데이터셋      : {args.data}")
    print(f"  Epoch         : {args.epochs}")
    print(f"  Batch size    : {args.batch}")
    print(f"  Image size    : {args.imgsz}")
    print(f"  Device        : {args.device}")
    print(f"  프로젝트 폴더 : {args.project}")
    print(f"  실험 이름     : {args.name}")
    print()

    print("=" * 60)
    print("학습 시작")
    print("=" * 60)
    t0 = time.time()

    model = YOLO(args.model)
    results = model.train(
        data=args.data,
        epochs=args.epochs,
        batch=args.batch,
        imgsz=args.imgsz,
        device=args.device,
        project=args.project,
        name=args.name,
        exist_ok=False,
        patience=20,           # early stopping (20 epoch 동안 개선 없으면 중단)
        save=True,
        save_period=10,        # 10 epoch마다 체크포인트 저장
        cache=False,           # RAM 부족 시 cache=False (기본)
        workers=4,
        pretrained=True,       # COCO 프리트레인에서 시작
        optimizer="auto",      # AdamW or SGD 자동 선택
        seed=42,               # 재현성
        verbose=True,
        plots=True,            # 학습 곡선·혼동행렬 자동 저장
    )

    elapsed = time.time() - t0
    print()
    print("=" * 60)
    print("학습 완료")
    print("=" * 60)
    print(f"  소요 시간     : {elapsed / 60:.1f}분")
    print(f"  결과 폴더     : {Path(args.project) / args.name}")

    # 결과 파일 위치 안내
    save_dir = Path(args.project) / args.name
    best_pt = save_dir / "weights" / "best.pt"
    if best_pt.exists():
        size_mb = best_pt.stat().st_size / 1e6
        print(f"  best.pt       : {best_pt} ({size_mb:.1f} MB)")
        print()
        print("📦 동료/사용자에게 전달할 파일:")
        print(f"   - {best_pt}")
        print(f"   - {save_dir / 'results.csv'}")
        print(f"   - {save_dir / 'results.png'}")
        print(f"   - {save_dir / 'confusion_matrix.png'}")
        print(f"   - {save_dir / 'args.yaml'}")
        print()
        print("📥 받은 사람은 best.pt 를 mockup/weights/ 에 두고:")
        print(f"   python run.py --mode yolo --weights weights/best.pt --tag phase1_yolo_ft")
    else:
        print("⚠️  best.pt를 찾을 수 없습니다. 학습이 비정상 종료됐을 수 있습니다.")


def main():
    parser = argparse.ArgumentParser(description="YOLOv8 파인튜닝 (P&ID)")
    parser.add_argument("--data", type=str, default=str(DEFAULT_DATA_YAML),
                        help=f"data.yaml 경로 (기본: {DEFAULT_DATA_YAML})")
    parser.add_argument("--model", type=str, default="yolov8n.pt",
                        help="베이스 모델 (yolov8n.pt / yolov8s.pt / yolov8m.pt 등)")
    parser.add_argument("--epochs", type=int, default=50,
                        help="학습 epoch 수 (기본 50)")
    parser.add_argument("--batch", type=int, default=16,
                        help="배치 사이즈 (4070=16, 4050=8 권장)")
    parser.add_argument("--imgsz", type=int, default=640,
                        help="입력 이미지 크기 (기본 640)")
    parser.add_argument("--device", type=str, default="0",
                        help="GPU 번호 ('0' / 'cpu')")
    parser.add_argument("--project", type=str, default=str(DEFAULT_PROJECT),
                        help="결과 저장 프로젝트 폴더")
    parser.add_argument("--name", type=str, default="finetune_digitize_pid",
                        help="실험 이름 (결과 폴더명)")
    parser.add_argument("--skip-check", action="store_true",
                        help="환경 점검 건너뛰기")
    args = parser.parse_args()

    if not args.skip_check:
        if not check_environment():
            print("환경 문제를 해결한 후 다시 실행하세요.")
            print("(또는 --skip-check 옵션으로 무시하고 진행)")
            sys.exit(1)

    train(args)


if __name__ == "__main__":
    main()
