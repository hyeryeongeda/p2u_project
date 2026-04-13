"""
환경 점검 스크립트.
파인튜닝 시작 전 한 번 돌려서 모든 의존성/CUDA/디스크 상태를 확인.

사용:
    python check_env.py
"""
import sys
import shutil
from pathlib import Path


def line(c="-", n=60):
    print(c * n)


def section(title):
    line("=")
    print(f"  {title}")
    line("=")


def ok(msg):
    print(f"  ✅ {msg}")


def warn(msg):
    print(f"  ⚠️  {msg}")


def fail(msg):
    print(f"  ❌ {msg}")


def main():
    section("환경 점검")
    issues = []
    warnings = []

    # 1. Python 버전
    py = sys.version_info
    py_str = f"{py.major}.{py.minor}.{py.micro}"
    if (3, 9) <= (py.major, py.minor) <= (3, 12):
        ok(f"Python {py_str}")
    else:
        warn(f"Python {py_str} (3.10~3.11 권장)")
        warnings.append("Python 버전이 권장 범위 밖")

    # 2. 디스크 공간
    try:
        free_gb = shutil.disk_usage(".").free / (1024 ** 3)
        if free_gb >= 5:
            ok(f"디스크 여유 {free_gb:.1f} GB")
        else:
            warn(f"디스크 여유 {free_gb:.1f} GB (5GB 이상 권장)")
            warnings.append("디스크 부족 가능")
    except Exception as e:
        warn(f"디스크 체크 실패: {e}")

    # 3. PyTorch
    print()
    print("  [PyTorch]")
    try:
        import torch
        ok(f"torch {torch.__version__}")

        cuda_avail = torch.cuda.is_available()
        if cuda_avail:
            ok(f"CUDA 사용 가능")
            ok(f"CUDA 버전     : {torch.version.cuda}")
            ok(f"GPU           : {torch.cuda.get_device_name(0)}")
            vram = torch.cuda.get_device_properties(0).total_memory / 1e9
            if vram >= 8:
                ok(f"VRAM          : {vram:.1f} GB (충분)")
            elif vram >= 4:
                warn(f"VRAM          : {vram:.1f} GB (배치 8 이하 권장)")
            else:
                fail(f"VRAM          : {vram:.1f} GB (4GB 미만, 학습 어려움)")
                issues.append("VRAM 부족")
        else:
            fail(f"CUDA 사용 불가 — torch가 CPU 버전임")
            print("       해결: pip uninstall torch torchvision -y")
            print("       그 후: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121")
            issues.append("CUDA 비활성화")
    except ImportError:
        fail("torch 미설치")
        print("       해결: pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121")
        issues.append("torch 미설치")

    # 4. Ultralytics
    print()
    print("  [Ultralytics]")
    try:
        from ultralytics import __version__ as uv
        ok(f"ultralytics {uv}")
    except ImportError:
        fail("ultralytics 미설치")
        print("       해결: pip install ultralytics")
        issues.append("ultralytics 미설치")

    # 5. HuggingFace Hub
    print()
    print("  [HuggingFace Hub]")
    try:
        import huggingface_hub as hh
        ok(f"huggingface_hub {hh.__version__}")
    except ImportError:
        fail("huggingface_hub 미설치")
        print("       해결: pip install huggingface_hub")
        issues.append("huggingface_hub 미설치")

    # 6. OpenCV / NumPy / Pillow (보조)
    print()
    print("  [기타]")
    for pkg in ("cv2", "numpy", "PIL"):
        try:
            mod = __import__(pkg)
            ver = getattr(mod, "__version__", "?")
            ok(f"{pkg} {ver}")
        except ImportError:
            warn(f"{pkg} 미설치 (학습에는 필수 아님)")

    # 7. 데이터셋 존재 여부
    print()
    print("  [데이터셋]")
    data_yaml = Path(__file__).parent / "datasets" / "digitize_pid" / "data.yaml"
    if data_yaml.exists():
        ok(f"data.yaml 존재: {data_yaml}")
        # 이미지 카운트
        img_train = (data_yaml.parent / "images" / "train").glob("*")
        img_val = (data_yaml.parent / "images" / "val").glob("*")
        n_train = sum(1 for _ in img_train)
        n_val = sum(1 for _ in img_val)
        if n_train > 0:
            ok(f"  train 이미지: {n_train}개")
        else:
            warn(f"  train 이미지 0개")
        if n_val > 0:
            ok(f"  val 이미지  : {n_val}개")
        else:
            warn(f"  val 이미지 0개")
    else:
        warn(f"data.yaml 없음 (먼저 'python download_dataset.py' 실행 필요)")
        warnings.append("데이터셋 미준비")

    # ===== 결론 =====
    print()
    line("=")
    if not issues and not warnings:
        print("  🎉 환경 완벽. 'python download_dataset.py' → 'python finetune.py' 진행 가능")
    elif not issues:
        print("  ⚠️  경고 있음. 학습은 가능하지만 위 항목 확인 권장:")
        for w in warnings:
            print(f"     - {w}")
    else:
        print("  ❌ 치명적 문제 발견. 다음 항목 해결 필요:")
        for i in issues:
            print(f"     - {i}")
        print()
        print("  해결 후 다시 'python check_env.py' 실행하여 통과 확인")
    line("=")

    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
