"""
HuggingFace 'hamzas/digitize-pid-yolo' 데이터셋 다운로드 + 구조 정리.

사용법:
    python download_dataset.py

산출물:
    datasets/digitize_pid/
    ├── images/train/*.png
    ├── images/val/*.png
    ├── labels/train/*.txt
    ├── labels/val/*.txt
    └── data.yaml         (YOLO 학습용 config, 자동 생성)
"""
import sys
import shutil
from pathlib import Path

from huggingface_hub import snapshot_download, HfApi


REPO_ID = "hamzas/digitize-pid-yolo"
REPO_TYPE = "dataset"
LOCAL_RAW = Path(__file__).parent / "datasets" / "digitize_pid_raw"
LOCAL_FINAL = Path(__file__).parent / "datasets" / "digitize_pid"


def list_remote_files():
    """원격 레포의 전체 파일 목록 출력 (디버깅용)"""
    api = HfApi()
    try:
        files = api.list_repo_files(REPO_ID, repo_type=REPO_TYPE)
        print(f"[INFO] 원격 파일 {len(files)}개 발견:")
        for f in files[:30]:
            print(f"       {f}")
        if len(files) > 30:
            print(f"       ... ({len(files) - 30}개 더)")
        return files
    except Exception as e:
        print(f"[WARN] 파일 목록 조회 실패: {e}")
        return []


def download():
    """HF 레포 전체 스냅샷 다운로드"""
    LOCAL_RAW.mkdir(parents=True, exist_ok=True)
    print(f"[STEP 1] HuggingFace에서 다운로드: {REPO_ID}")
    print(f"         -> {LOCAL_RAW}")

    snapshot_download(
        repo_id=REPO_ID,
        repo_type=REPO_TYPE,
        local_dir=str(LOCAL_RAW),
        local_dir_use_symlinks=False,
    )
    print("[OK] 다운로드 완료")


def explore_structure():
    """다운로드한 디렉토리 구조 분석"""
    print(f"\n[STEP 2] 디렉토리 구조 분석")
    if not LOCAL_RAW.exists():
        print("[ERROR] 다운로드 디렉토리 없음")
        sys.exit(1)

    all_files = list(LOCAL_RAW.rglob("*"))
    images = [p for p in all_files if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    labels = [p for p in all_files if p.is_file() and p.suffix.lower() == ".txt"]
    yamls = [p for p in all_files if p.is_file() and p.suffix.lower() in (".yaml", ".yml")]

    print(f"         이미지: {len(images)}개")
    print(f"         라벨  : {len(labels)}개")
    print(f"         yaml  : {len(yamls)}개")

    # 디렉토리 트리 (최대 3단계)
    print(f"\n         디렉토리 트리 (3단계):")
    seen_dirs = set()
    for p in sorted(all_files):
        rel = p.relative_to(LOCAL_RAW)
        parts = rel.parts
        if len(parts) > 3:
            continue
        if p.is_dir():
            key = "/".join(parts)
            if key not in seen_dirs:
                seen_dirs.add(key)
                print(f"           {'  ' * (len(parts) - 1)}{parts[-1]}/")

    # 샘플 라벨 파일 내용 미리보기
    if labels:
        print(f"\n         샘플 라벨 ({labels[0].name}):")
        try:
            content = labels[0].read_text(encoding="utf-8").strip().split("\n")[:5]
            for line in content:
                print(f"           {line}")
        except Exception as e:
            print(f"           읽기 실패: {e}")

    return {"images": images, "labels": labels, "yamls": yamls}


def organize_to_yolo_format(scan):
    """
    다운로드한 raw 디렉토리를 YOLO 표준 구조로 정리:
        digitize_pid/
        ├── images/train/
        ├── images/val/
        ├── labels/train/
        └── labels/val/

    train/val 구분은 파일 경로에 'train' or 'val'/'validation'이 있는지로 추정.
    """
    print(f"\n[STEP 3] YOLO 표준 구조로 재정리")
    print(f"         -> {LOCAL_FINAL}")

    # 기존 정리 디렉토리 초기화
    if LOCAL_FINAL.exists():
        shutil.rmtree(LOCAL_FINAL)
    for split in ("train", "val"):
        (LOCAL_FINAL / "images" / split).mkdir(parents=True, exist_ok=True)
        (LOCAL_FINAL / "labels" / split).mkdir(parents=True, exist_ok=True)

    def detect_split(path):
        s = str(path).lower()
        if "val" in s or "validation" in s or "/test" in s:
            return "val"
        return "train"  # 기본값

    # 이미지 복사
    img_count = {"train": 0, "val": 0}
    for img in scan["images"]:
        split = detect_split(img)
        dst = LOCAL_FINAL / "images" / split / img.name
        shutil.copy2(img, dst)
        img_count[split] += 1

    # 라벨 복사
    lbl_count = {"train": 0, "val": 0}
    for lbl in scan["labels"]:
        split = detect_split(lbl)
        dst = LOCAL_FINAL / "labels" / split / lbl.name
        shutil.copy2(lbl, dst)
        lbl_count[split] += 1

    print(f"         train: 이미지 {img_count['train']}개, 라벨 {lbl_count['train']}개")
    print(f"         val  : 이미지 {img_count['val']}개, 라벨 {lbl_count['val']}개")

    # train만 있고 val이 없으면 80/20 자동 분할
    if img_count["val"] == 0 and img_count["train"] > 10:
        print(f"\n         val split이 없음 -> train의 20%를 val로 자동 분할")
        train_imgs = sorted((LOCAL_FINAL / "images" / "train").glob("*"))
        val_size = max(1, len(train_imgs) // 5)
        for img in train_imgs[-val_size:]:
            lbl = LOCAL_FINAL / "labels" / "train" / f"{img.stem}.txt"
            new_img = LOCAL_FINAL / "images" / "val" / img.name
            new_lbl = LOCAL_FINAL / "labels" / "val" / lbl.name
            shutil.move(str(img), str(new_img))
            if lbl.exists():
                shutil.move(str(lbl), str(new_lbl))
        train_count = len(list((LOCAL_FINAL / "images" / "train").glob("*")))
        val_count = len(list((LOCAL_FINAL / "images" / "val").glob("*")))
        print(f"         재분할 완료: train {train_count}, val {val_count}")

    return img_count


def detect_class_count():
    """모든 라벨 파일을 훑어 등장하는 class_id의 최댓값 + 1을 반환"""
    max_id = -1
    label_files = list((LOCAL_FINAL / "labels").rglob("*.txt"))
    for lbl in label_files:
        try:
            for line in lbl.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split()
                if parts:
                    cid = int(parts[0])
                    if cid > max_id:
                        max_id = cid
        except Exception:
            continue
    return max_id + 1 if max_id >= 0 else 0


def write_data_yaml(num_classes):
    """YOLO 학습용 data.yaml 자동 생성"""
    print(f"\n[STEP 4] data.yaml 생성 (클래스 수: {num_classes})")

    # Digitize-PID 논문 기준 32 클래스 이름 (정확히는 논문 부록 참조 필요)
    # 일단 일반적인 명명: class_0, class_1, ...
    class_names = [f"class_{i}" for i in range(num_classes)]

    yaml_content = f"""# Auto-generated by download_dataset.py
# Source: {REPO_ID}
# Reference paper: arxiv:2109.03794 (Digitize-PID)

path: {LOCAL_FINAL.resolve().as_posix()}
train: images/train
val: images/val

nc: {num_classes}
names:
"""
    for i, name in enumerate(class_names):
        yaml_content += f"  {i}: {name}\n"

    yaml_path = LOCAL_FINAL / "data.yaml"
    yaml_path.write_text(yaml_content, encoding="utf-8")
    print(f"         -> {yaml_path}")
    print(f"         (클래스 이름은 임시 'class_N' 사용. 정확한 이름은 논문 부록 참조)")
    return yaml_path


def main():
    print("=" * 60)
    print("HuggingFace digitize-pid-yolo 데이터셋 다운로드")
    print("=" * 60)

    list_remote_files()
    download()
    scan = explore_structure()

    if not scan["images"]:
        print("\n[ERROR] 다운로드된 이미지가 없습니다.")
        print("        레포 구조를 직접 확인해주세요:")
        print(f"        {LOCAL_RAW}")
        sys.exit(1)

    organize_to_yolo_format(scan)
    num_classes = detect_class_count()
    if num_classes == 0:
        print("\n[WARN] 라벨 파일에서 클래스 ID를 찾지 못했습니다.")
        num_classes = 32  # Digitize-PID 기본값
    yaml_path = write_data_yaml(num_classes)

    print("\n" + "=" * 60)
    print("완료")
    print("=" * 60)
    print(f"데이터셋 경로: {LOCAL_FINAL}")
    print(f"data.yaml    : {yaml_path}")
    print(f"\n다음 명령으로 학습 시작:")
    print(f"    python finetune.py")


if __name__ == "__main__":
    main()
