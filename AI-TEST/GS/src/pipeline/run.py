"""
P&ID AI Mockup -End-to-end 파이프라인

■ Vision 경로: 이미지 → M4 (심볼) → M5 (배관) → M6 (OCR) → M7 (Topology) → M9 (XML)
■ CAD 경로:    DXF/DWG → M2 (파싱) → M4-CAD → M5-CAD → M6-CAD → M7-CAD → M9

사용법:
    python run.py                            # input/sample_pid.png 사용 (vision)
    python run.py path/to/image.png          # 특정 이미지 지정 (vision)
    python run.py path/to/drawing.dxf        # DXF 파일 (CAD 경로 자동)
    python run.py drawing.dxf --mode cad     # CAD 모드 명시
"""
import sys
import time
import argparse
from pathlib import Path

# 모듈 경로 추가
sys.path.insert(0, str(Path(__file__).parent))

# M9 (XML)은 양 경로 공통
from modules.m9_xml_export import export_xml

# Vision 경로 의존성은 해당 경로 진입 시 lazy import (cv2, ultralytics 등)


# 시각화 색상 (BGR)
COLOR_SYMBOL = (0, 255, 0)      # 녹색
COLOR_PIPE = (255, 100, 0)      # 파랑
COLOR_TEXT = (0, 0, 255)        # 빨강
COLOR_CONN = (0, 255, 255)      # 노랑


def visualize(image_path, symbols, pipes, texts, connections, output_path):
    """탐지 결과를 이미지에 그려서 저장"""
    import cv2
    img = cv2.imread(str(image_path))
    if img is None:
        print(f"[WARN] 시각화용 이미지 로드 실패: {image_path}")
        return

    # 배관 (파란 선)
    for pipe in pipes:
        cv2.line(img,
                 (pipe["start"]["x"], pipe["start"]["y"]),
                 (pipe["end"]["x"], pipe["end"]["y"]),
                 COLOR_PIPE, 2)

    # 심볼 (녹색 bbox)
    for sym in symbols:
        bb = sym["bbox"]
        x1, y1 = bb["x"], bb["y"]
        x2, y2 = x1 + bb["width"], y1 + bb["height"]
        cv2.rectangle(img, (x1, y1), (x2, y2), COLOR_SYMBOL, 2)
        label = f"{sym['class']} {sym['confidence']:.2f}"
        cv2.putText(img, label, (x1, max(y1 - 5, 10)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, COLOR_SYMBOL, 1)

    # 텍스트 (빨간 bbox)
    for txt in texts:
        bb = txt["bbox"]
        x1, y1 = bb["x"], bb["y"]
        x2, y2 = x1 + bb["width"], y1 + bb["height"]
        cv2.rectangle(img, (x1, y1), (x2, y2), COLOR_TEXT, 1)
        cv2.putText(img, txt["content"], (x1, max(y1 - 3, 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, COLOR_TEXT, 1)

    cv2.imwrite(str(output_path), img)


def print_banner(title):
    line = "=" * 60
    print(f"\n{line}\n{title}\n{line}")


def main():
    parser = argparse.ArgumentParser(description="P&ID AI Mockup")
    parser.add_argument("input", nargs="?",
                        default="input/sample_pid.png",
                        help="입력 파일 경로 (이미지 또는 DXF/DWG)")
    parser.add_argument("--mode", choices=["yolo", "grounding_dino", "cad"], default=None,
                        help="처리 모드 (미지정 시 확장자 기반 자동 선택)")
    parser.add_argument("--weights", type=str, default="yolov8n.pt",
                        help="YOLO weights 경로 (기본 yolov8n.pt, 파인튜닝 후 best.pt 경로 지정)")
    parser.add_argument("--conf", type=float, default=0.25,
                        help="YOLO confidence threshold (기본 0.25)")
    parser.add_argument("--gd-box-threshold", type=float, default=0.35,
                        help="GroundingDINO bbox threshold (기본 0.35)")
    parser.add_argument("--gd-text-threshold", type=float, default=0.25,
                        help="GroundingDINO text threshold (기본 0.25)")
    parser.add_argument("--tag", type=str, default="",
                        help="출력 파일명에 붙일 태그 (예: 'phase0', 'phase05_gd')")
    parser.add_argument("--no-gpu", action="store_true",
                        help="GPU 사용 비활성화")
    # CAD 경로 전용 옵션
    parser.add_argument("--block-map", type=str, default=None,
                        help="블록 매핑 YAML 경로 (CAD 모드, 기본: modules/block_mapping.yaml)")
    parser.add_argument("--snap-tolerance", type=float, default=3.0,
                        help="포트 스냅 허용 거리 -CAD 단위 (기본: 3.0)")
    args = parser.parse_args()

    script_dir = Path(__file__).parent
    input_path = (script_dir / args.input).resolve() if not Path(args.input).is_absolute() else Path(args.input)
    output_dir = script_dir / "output"
    output_dir.mkdir(exist_ok=True)

    if not input_path.exists():
        print(f"[ERROR] 입력 파일이 없습니다: {input_path}")
        sys.exit(1)

    # 모드 자동 감지
    input_ext = input_path.suffix.lower()
    if args.mode is None:
        if input_ext in (".dxf", ".dwg"):
            args.mode = "cad"
        else:
            args.mode = "yolo"

    print_banner("P&ID AI Mockup -Pipeline Start")
    print(f"Input : {input_path}")
    print(f"Mode  : {args.mode}")
    print(f"Output: {output_dir}")

    t0 = time.time()
    tag_suffix = f"_{args.tag}" if args.tag else ""

    if args.mode == "cad":
        # ============================================================
        # CAD 경로: DXF/DWG → M2 → M4-CAD → M5-CAD → M6-CAD → M7-CAD
        # ============================================================
        from modules.m2_cad_parse import parse_dxf, EZDXF_AVAILABLE
        if not EZDXF_AVAILABLE:
            print("[ERROR] CAD 경로에 ezdxf 필요. 설치: pip install ezdxf pyyaml")
            sys.exit(1)

        # ----- M2. DXF 파싱 -----
        t_m2 = time.time()
        parsed = parse_dxf(str(input_path))
        print(f"\n[M2] DXF 파싱 완료 ({time.time() - t_m2:.2f}s)")
        print(f"     INSERT: {len(parsed['inserts'])}개")
        print(f"     LINE: {len(parsed['lines'])}개")
        print(f"     POLYLINE: {len(parsed['polylines'])}개")
        print(f"     TEXT/MTEXT: {len(parsed['texts'])}개")
        print(f"     BLOCK 정의: {len(parsed['blocks'])}개")
        print(f"     LAYER: {len(parsed['layers'])}개")
        print(f"     단위: {parsed['units']}")
        ext = parsed["extents"]
        cad_w = ext["max_x"] - ext["min_x"]
        cad_h = ext["max_y"] - ext["min_y"]
        print(f"     도면 범위: {cad_w:.1f} x {cad_h:.1f}")

        # ----- M4-CAD. 심볼 분류 -----
        t_m4 = time.time()
        from modules.m4_cad_symbol import classify_symbols
        symbols, model_info = classify_symbols(
            parsed["inserts"], parsed["blocks"], parsed["layers"],
            mapping_path=args.block_map,
        )
        print(f"\n[M4-CAD] 심볼 분류 완료 ({time.time() - t_m4:.2f}s)")
        print(f"     총 INSERT: {model_info['total_inserts']}개")
        print(f"     블록명 규칙: {model_info['classified_by_block_rule']}개")
        print(f"     레이어 힌트: {model_info['classified_by_layer_hint']}개")
        print(f"     미분류: {model_info['unclassified']}개")
        if symbols:
            classes = {}
            for s in symbols:
                classes[s["class"]] = classes.get(s["class"], 0) + 1
            top_classes = sorted(classes.items(), key=lambda x: -x[1])[:5]
            print(f"     상위 클래스: {top_classes}")

        # ----- M5-CAD. 배관 추출 -----
        t_m5 = time.time()
        from modules.m5_cad_pipe import extract_pipes
        pipes, line_stats = extract_pipes(
            parsed["lines"], parsed["polylines"], parsed["layers"],
        )
        print(f"\n[M5-CAD] 배관 추출 완료 ({time.time() - t_m5:.2f}s)")
        print(f"     원시 LINE: {line_stats['raw_lines']}개")
        print(f"     폴리라인 세그먼트: {line_stats['raw_polyline_segments']}개")
        print(f"     병합 후: {line_stats['after_merge']}개 ({line_stats['segments_merged']}개 병합)")

        # ----- M6-CAD. 텍스트 추출 -----
        t_m6 = time.time()
        from modules.m6_cad_text import extract_texts
        texts, ocr_info = extract_texts(parsed["texts"], parsed["inserts"])
        print(f"\n[M6-CAD] 텍스트 추출 완료 ({time.time() - t_m6:.2f}s)")
        print(f"     TEXT/MTEXT: {ocr_info['text_entities']}개")
        print(f"     ATTRIB: {ocr_info['attrib_texts']}개")
        print(f"     총합: {ocr_info['total']}개")
        tag_matched = sum(1 for t in texts if t.get("tag_type"))
        print(f"     태그 패턴 매칭: {tag_matched}개")

        # ----- M7-CAD. 연결성 해석 -----
        t_m7 = time.time()
        from modules.m7_cad_topology import build_cad_topology
        G, connections, topo_stats = build_cad_topology(
            symbols, pipes, texts, parsed["blocks"],
            snap_tolerance=args.snap_tolerance,
        )
        print(f"\n[M7-CAD] Topology 분석 완료 ({time.time() - t_m7:.2f}s)")
        for k, v in topo_stats.items():
            print(f"     {k}: {v}")

        # 이미지 크기 = 도면 범위 (CAD 단위)
        w = cad_w
        h = cad_h

        # ----- M9. XML 출력 -----
        t_m9 = time.time()
        xml_path = output_dir / f"result{tag_suffix}.xml"
        export_xml(
            symbols=symbols,
            pipes=pipes,
            texts=texts,
            connections=connections,
            source_file=input_path.name,
            image_size=(w, h),
            output_path=xml_path,
            model_info=model_info,
            topology_stats=topo_stats,
        )
        print(f"\n[M9] XML 저장 완료 ({time.time() - t_m9:.2f}s)")
        print(f"     → {xml_path}")

        # CAD 경로는 이미지가 없으므로 시각화 스킵
        print(f"     (CAD 모드: 이미지 시각화 생략)")

    else:
        # ============================================================
        # Vision 경로: 기존 이미지 기반 파이프라인 (변경 없음)
        # ============================================================
        import cv2
        from modules.m4_symbol_detect import detect_symbols
        from modules.m5_line_detect import detect_lines
        from modules.m6_ocr import detect_text
        from modules.m7_topology import build_topology
        from modules.utils import ensure_normalized_input

        # ----- M1. 파일 입력 + 정규화 -----
        normalized_path = ensure_normalized_input(
            input_path,
            output_path=output_dir / "_normalized_input.png",
        )
        img = cv2.imread(str(normalized_path))
        if img is None:
            print(f"[ERROR] 이미지 읽기 실패: {normalized_path}")
            sys.exit(1)
        h, w = img.shape[:2]
        print(f"\n[M1] 파일 입력 + 정규화 완료")
        print(f"     원본    : {input_path}")
        print(f"     정규화  : {normalized_path}")
        print(f"     이미지 크기: {w} x {h}, 채널: {img.shape[2]}")

        input_path = normalized_path

        # ----- M4. 심볼 탐지 -----
        t_m4 = time.time()
        if args.mode == "grounding_dino":
            from modules.m4_grounding_dino import detect_symbols_grounding_dino
            device = "cpu" if args.no_gpu else None
            symbols, model_info = detect_symbols_grounding_dino(
                str(input_path),
                box_threshold=args.gd_box_threshold,
                text_threshold=args.gd_text_threshold,
                device=device,
            )
        else:
            symbols, model_info = detect_symbols(
                str(input_path),
                model_name=args.weights,
                conf_threshold=args.conf,
            )

        print(f"\n[M4] 심볼 탐지 완료 ({time.time() - t_m4:.2f}s)")
        print(f"     모드: {args.mode}")
        print(f"     모델: {model_info.get('name', '?')}")
        if "raw_detections" in model_info:
            print(f"     원시 탐지: {model_info['raw_detections']}개")
            print(f"       - 면적 초과 필터: {model_info.get('filter_area_too_large', 0)}개 제거")
            print(f"       - 라벨 길이 필터: {model_info.get('filter_label_too_long', 0)}개 제거")
            print(f"     필터 통과: {model_info['after_filter']}개")
        print(f"     최종 탐지: {len(symbols)}개")
        if symbols:
            classes = {}
            for s in symbols:
                classes[s["class"]] = classes.get(s["class"], 0) + 1
            top_classes = sorted(classes.items(), key=lambda x: -x[1])[:5]
            print(f"     상위 클래스: {top_classes}")
        elif args.mode == "yolo" and args.weights == "yolov8n.pt":
            print("     (탐지 0개 -프리트레인 COCO 모델이라 P&ID 심볼을 인식하지 못함. 예상된 결과)")

        # ----- M5. 배관 검출 -----
        t_m5 = time.time()
        pipes, line_stats = detect_lines(
            str(input_path), symbols,
            canny_low=30, canny_high=100,
            hough_threshold=40, min_line_length=30, max_line_gap=15,
        )
        print(f"\n[M5] 배관 검출 완료 ({time.time() - t_m5:.2f}s)")
        print(f"     검출 라인: {len(pipes)}개")
        print(f"     Hough threshold: {line_stats['hough_threshold']}")

        # ----- M6. OCR -----
        t_m6 = time.time()
        texts, ocr_info = detect_text(str(input_path), use_gpu=not args.no_gpu)
        print(f"\n[M6] OCR 완료 ({time.time() - t_m6:.2f}s)")
        print(f"     엔진: {ocr_info['engine']} (GPU={ocr_info['gpu_used']})")
        print(f"     인식 텍스트: {len(texts)}개")
        tag_matched = sum(1 for t in texts if t.get("tag_type"))
        print(f"     태그 패턴 매칭: {tag_matched}개")
        if texts[:5]:
            print(f"     상위 5개 예시: {[t['content'] for t in texts[:5]]}")

        # ----- M7. Topology -----
        t_m7 = time.time()
        G, connections, topo_stats = build_topology(symbols, pipes, texts)
        print(f"\n[M7] Topology 분석 완료 ({time.time() - t_m7:.2f}s)")
        for k, v in topo_stats.items():
            print(f"     {k}: {v}")

        # ----- M9. XML 출력 -----
        t_m9 = time.time()
        xml_path = output_dir / f"result{tag_suffix}.xml"
        export_xml(
            symbols=symbols,
            pipes=pipes,
            texts=texts,
            connections=connections,
            source_file=input_path.name,
            image_size=(w, h),
            output_path=xml_path,
            model_info=model_info,
            topology_stats=topo_stats,
        )
        print(f"\n[M9] XML 저장 완료 ({time.time() - t_m9:.2f}s)")
        print(f"     → {xml_path}")

        # ----- 시각화 -----
        viz_path = output_dir / f"result_visualized{tag_suffix}.png"
        visualize(input_path, symbols, pipes, texts, connections, viz_path)
        print(f"     → {viz_path}")

    # ----- 요약 -----
    total = time.time() - t0
    print_banner("요약")
    print(f"총 소요 시간: {total:.2f}s")
    print(f"모드        : {args.mode}")
    print(f"Symbols     : {len(symbols)}")
    print(f"Pipes       : {len(pipes)}")
    print(f"Texts       : {len(texts)}")
    print(f"Connections : {len(connections)}")
    print(f"XML         : {xml_path}")


if __name__ == "__main__":
    main()
