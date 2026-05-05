# pp — P&ID 추출 모델 추론 키트

PDF 또는 DXF 도면 한 장 → 심볼 검출 JSON + overlay JPG.

```bash
uv sync

# PDF 입력
uv run python src/pipeline_extract.py --pdf examples/X.pdf --weights weights/v21_best.pt --out outputs/run1 --device cuda:0
uv run python src/draw_overlay.py outputs/run1/ai.json examples/X.pdf outputs/run1/overlay.jpg

# DXF 입력 (한 단계 추가)
uv run python src/dxf_to_pdf.py examples/X.dxf examples/X.pdf
# 그 다음은 위와 동일
```

자세한 셋업·옵션·트러블슈팅은 [`PORTING.md`](PORTING.md).
