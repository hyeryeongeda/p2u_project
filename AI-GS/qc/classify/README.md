# 분류 QC — 작업 가이드

P&ID 심볼 분류 모델이 예측한 결과를 사람이 검수.
각 bbox 마다 "맞음 / 틀림(정답 클래스 선택) / 스킵" 판정 → 디스크 즉시 저장.

## 작업 전 받아야 할 것

이 폴더 안에 다음 파일들이 있어야 실행됨:

```
classify/
├── qc.py                   ← 코드 (이미 있음)
├── index.html              ← 코드 (이미 있음)
├── dxf1_classified.json    ← 모델 예측 (받아야 함)
├── dxf1_full.png           ← 풀 도면 (받아야 함)
├── dxf2_classified.json
├── dxf2_full.png
├── dxf3_classified.json
└── dxf3_full.png
```

`*_classified.json` + `*_full.png` 6개 파일을 작업 시작 전에 받으세요.

## 실행

```bash
cd <이 폴더>
python qc.py
```

자동으로 브라우저 열림 → http://127.0.0.1:8770/

포트 충돌 시:
```bash
python qc.py --port 9000
```

### 의존성

Python 3.x (표준 라이브러리만). 별도 설치 불필요.

## 조작

| 키 | 동작 |
|---|---|
| `→` `←` | 다음 / 이전 bbox |
| `Enter` | **맞음** (모델 예측 그대로) |
| `1`~`7` | **틀림** + 정답 클래스 선택 |
| `S` | 스킵 (학습에서 제외할 케이스) |
| `Backspace` | 판정 취소 |

7 클래스 (숫자 키):
1. **VALVE** (밸브 류)
2. **INSTRUMENT** (계측기, PT/FT/LS 등)
3. **FITTING** (피팅, reducer/elbow/tee 등)
4. **EQUIPMENT** (장비, 펌프/HE/탱크형)
5. **ALARM** (경보 표시 ⚠ 삼각형)
6. **TANK** (저장 탱크 박스)
7. **OTHER** (위에 안 들어가는 거)

상단 dropdown 에서 **dxf1 / dxf2 / dxf3** 전환.

## 작업 결과

매 판정마다 즉시 디스크에 저장됨:

```
classify/
├── dxf1_qc.json    ← 자동 생성 / 갱신
├── dxf2_qc.json
└── dxf3_qc.json
```

JSON 형식:
```json
{
  "0": "correct",
  "1": "VALVE",
  "2": "skip",
  "3": "INSTRUMENT",
  ...
}
```
- key = box_id
- value = `"correct"` / `"skip"` / 클래스명

## 작업 분량

| dxf | n_records (bbox 수) |
|---:|---:|
| dxf1 | 86 |
| dxf2 | 226 |
| dxf3 | 228 |
| **합계** | **540** |

`Enter` 한 번이면 다음으로 넘어가니까 빠르게 보면 30분, 정성껏 45분.

진행도는 화면 상단 우측 `평가: N/M  ✓N  ✗N  skipN` 에 실시간 표시.
도중 종료해도 디스크에 저장돼있어서 다시 켜면 이어서 작업.

## 작업 완료 후 제출

작업 끝나면 `dxf{1,2,3}_qc.json` 3개 파일을 리드한테 전달하면 됨.
(또는 git push 로 처리 — 팀 워크플로 따라.)

## 주의

- bbox 가 명백히 잘못 잡힌 거 (심볼 아닌데 박스가 쳐진 경우) → `S` (스킵)
- 클래스가 애매한 경우 → 가장 가까운 카테고리. 진짜 모르겠으면 `7. OTHER`
- 회전된 심볼이라도 같은 종류면 같은 클래스 (예: 90도 회전된 valve 도 VALVE)
- 같은 도면 안에서 비슷한 모양 다르게 판정 안 되게 주의 — 일관성 유지
