"""
샘플 P&ID 이미지 다운로드 스크립트.
Wikimedia Commons User-Agent 정책에 맞춰 요청 + 여러 fallback 소스 시도.
"""
from pathlib import Path
import time
import sys

import requests

# Wikimedia 정책 준수 User-Agent (https://meta.wikimedia.org/wiki/User-Agent_policy)
HEADERS = {
    "User-Agent": "PIDMockup/1.0 (SSAFY educational project; contact=student@ssafy.edu) python-requests/2.31",
    "Accept": "image/png,image/*,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

# 후보 URL (순서대로 시도)
SAMPLE_URLS = [
    # 1. Wikimedia Commons - 직접 File URL (썸네일 아님, 레이트리밋 덜함)
    "https://upload.wikimedia.org/wikipedia/commons/7/7a/Pump_with_tank_pid_en.svg",
    # 2. Wikimedia Commons - 작은 썸네일
    "https://upload.wikimedia.org/wikipedia/commons/thumb/7/7a/Pump_with_tank_pid_en.svg/800px-Pump_with_tank_pid_en.svg.png",
    # 3. 다른 P&ID 예제
    "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a0/Process_Flow_Diagram_example.svg/800px-Process_Flow_Diagram_example.svg.png",
    # 4. 대체: 화학공정 다이어그램
    "https://upload.wikimedia.org/wikipedia/commons/thumb/1/1a/Amine_gas_treating_process_flow_diagram.png/800px-Amine_gas_treating_process_flow_diagram.png",
]


def _download(url, retries=2):
    """URL에서 이미지 다운로드 시도"""
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30, stream=True)
            if r.status_code == 200:
                content = r.content
                if len(content) > 5000:  # 최소 크기 체크 (에러 페이지 필터)
                    return content
            elif r.status_code == 429:
                wait = 3 * (attempt + 1)
                print(f"       rate limited (429), {wait}s 대기 후 재시도...")
                time.sleep(wait)
                continue
            print(f"       status={r.status_code}, size={len(r.content)}")
            return None
        except Exception as e:
            print(f"       error: {e}")
            time.sleep(1)
    return None


def _convert_svg_to_png(svg_bytes, output_path):
    """SVG를 PNG로 변환 시도 (CairoSVG 또는 Pillow)"""
    try:
        import cairosvg
        cairosvg.svg2png(bytestring=svg_bytes, write_to=str(output_path),
                         output_width=1024)
        return True
    except ImportError:
        pass
    except Exception as e:
        print(f"       cairosvg 변환 실패: {e}")

    # 대안: svglib + reportlab
    try:
        from svglib.svglib import svg2rlg
        from reportlab.graphics import renderPM
        import io
        drawing = svg2rlg(io.BytesIO(svg_bytes))
        renderPM.drawToFile(drawing, str(output_path), fmt="PNG")
        return True
    except ImportError:
        pass
    except Exception as e:
        print(f"       svglib 변환 실패: {e}")

    return False


def download_sample():
    output_path = Path(__file__).parent / "input" / "sample_pid.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.exists() and output_path.stat().st_size > 5000:
        print(f"[SKIP] 이미 존재: {output_path}")
        return output_path

    for url in SAMPLE_URLS:
        print(f"[TRY] {url}")
        content = _download(url)
        if content is None:
            continue

        # SVG라면 PNG로 변환
        if url.endswith(".svg") or content[:5] == b"<?xml" or b"<svg" in content[:200]:
            print("       SVG 감지 → PNG 변환 시도")
            if _convert_svg_to_png(content, output_path):
                print(f"[OK]  저장: {output_path} ({output_path.stat().st_size} bytes)")
                return output_path
            else:
                print("       SVG 변환 실패 (cairosvg/svglib 미설치) → 다음 URL 시도")
                continue

        # PNG/JPG라면 그대로 저장
        output_path.write_bytes(content)
        print(f"[OK]  저장: {output_path} ({len(content)} bytes)")
        return output_path

    print()
    print("=" * 60)
    print("[ERROR] 모든 URL 다운로드 실패")
    print("=" * 60)
    print()
    print("수동 다운로드 방법:")
    print()
    print("  1. 브라우저에서 아래 URL 중 하나를 엽니다:")
    print("     - https://commons.wikimedia.org/wiki/File:Pump_with_tank_pid_en.svg")
    print("     - https://commons.wikimedia.org/wiki/Category:Piping_and_instrumentation_diagrams")
    print()
    print("  2. 원하는 P&ID 이미지를 PNG로 다운로드")
    print()
    print(f"  3. 다음 경로에 저장: {output_path}")
    print()
    print("또는 Google에서 'P&ID example png' 검색해서 아무거나 받아서")
    print(f"  {output_path} 로 저장해도 됩니다.")
    sys.exit(1)


if __name__ == "__main__":
    download_sample()
