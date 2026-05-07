# [TIL] 도면 렌더러의 Fit-to-Screen은 scene 크기가 아니라 visible content bounds 기준이어야 한다

## 1. 배경

P&ID 도면 렌더링 화면에서 mock 도면마다 초기 표시 결과가 크게 달랐다.

어떤 도면은 너무 크게 보였고, 어떤 도면은 너무 작게 보였으며, 일부는 잘린 것처럼 보였다.

처음에는 단순 zoom 문제처럼 보였지만 실제 원인은 fit 계산 기준이었다.

---

## 2. 에러 상황

ResultReview 화면에서 도면을 열었을 때 다음 문제가 있었다.

- 큰 다크 캔버스 안에 도면이 작게 보임
- 실제 도면 요소가 좌상단 근처에 몰려 보임
- Reset Fit을 눌러도 기대한 전체 보기로 맞춰지지 않음
- mock 파일마다 zoom 편차가 큼
- AI graph JSON은 `image_size_px`가 커서 지나치게 낮은 zoom으로 표시됨
- 작은 document-like mock은 반대로 너무 크게 표시됨

---

## 3. 원인 1: scene 전체 크기 기준 fit

기존 fit 계산은 `SceneWidth`, `SceneHeight`를 기준으로 zoom과 offset을 계산했다.

```text
fit scale = viewport size / scene size
```

하지만 실제 도면 요소는 scene 전체를 꽉 채우지 않는다.

예를 들어 scene 크기가 5000x3000이어도 실제 노드와 선은 일부 영역에만 있을 수 있다.

이 경우 scene 전체 기준으로 fit하면 사용자가 보고 싶은 도면 요소가 너무 작게 보인다.

---

## 4. 원인 2: content bounds와 render surface가 분리됨

도면 요소의 실제 bounds는 다음 요소들을 모두 고려해야 했다.

- visible node
- edge segment
- panel
- annotation
- label 영역
- stroke 두께
- padding
- 회전된 rect

하지만 기존 구조에서는 scene 전체 surface를 기준으로 fit하고, content의 실제 minX/minY 보정은 충분하지 않았다.

특히 content bounds의 시작점이 `(0, 0)`이 아닌 경우 중앙 정렬과 clamp가 어긋날 수 있었다.

---

## 5. 해결 1: visible content bounds 계산

도면 전체 scene 크기가 아니라 실제 렌더링되는 요소들의 bounds를 계산했다.

```text
contentMinX
contentMinY
contentMaxX
contentMaxY
contentWidth
contentHeight
```

대상은 다음과 같다.

- visible nodes
- edge segments
- panels
- annotations

그리고 stroke/padding/label 영역을 고려해 여유를 추가했다.

---

## 6. 해결 2: fit 계산 기준 변경

기존:

```text
viewport / SceneWidth, SceneHeight
```

변경:

```text
viewport / effective content bounds
```

즉, fit-to-screen의 기준을 다음처럼 바꿨다.

```text
availableWidth / contentWidth
availableHeight / contentHeight
```

그중 더 작은 값을 fit scale로 사용한다.

---

## 7. 해결 3: render surface 원점 보정

content bounds의 `minX`, `minY`가 0이 아닐 수 있으므로 도면 요소 그룹에 translate를 적용했다.

```text
ContentTranslateX = -contentMinX + padding
ContentTranslateY = -contentMinY + padding
```

이렇게 하면 실제 content가 render surface의 원점 기준으로 안정적으로 배치된다.

---

## 8. 해결 4: DiagramSceneNormalizer 추가

schema variant마다 좌표계와 extents가 다르기 때문에 렌더러에 전달하기 전에 `DiagramSceneNormalizer`를 추가했다.

정규화 기준은 파일명이 아니라 데이터 자체다.

적용한 기준:

- visible content bounds 기준 canonical 좌표계 정리
- node 최소 표시 크기 보정
- panel 최소 크기 보정
- finite coordinate 필터
- scene extents 기반 outlier guard
- mock 파일별 scale multiplier 금지

---

## 9. 배운 점

도면 렌더러에서 사용자가 기대하는 “전체 보기”는 scene 전체 크기가 아니다.

사용자가 기대하는 것은 실제 보이는 도면 요소 전체가 viewport 안에 들어오는 것이다.

따라서 fit 기준은 다음 순서로 잡아야 한다.

```text
raw scene
→ visible content 추출
→ effective bounds 계산
→ render surface 보정
→ viewport 기준 fit scale 계산
→ offset clamp
```

---

## 10. 체크리스트

- [ ] fit 계산이 `SceneWidth`, `SceneHeight`에만 의존하지 않는가?
- [ ] visible node/edge/panel/annotation bounds를 모두 계산하는가?
- [ ] content bounds의 minX/minY가 0이 아닐 때 보정하는가?
- [ ] label, stroke, padding, rotation이 bounds에 반영되는가?
- [ ] zoom 편차를 파일명별 예외 처리로 막고 있지 않은가?
- [ ] Reset 버튼이 100% zoom이 아니라 `ResetToFit()`을 호출하는가?
- [ ] diagnostics 로그로 raw/effective bounds, viewport, fit scale, offset을 확인할 수 있는가?

---

## 11. 한 줄 요약

도면 렌더러의 Fit-to-Screen은 선언된 scene 크기가 아니라 실제 화면에 보이는 content bounds를 기준으로 계산해야 한다.
