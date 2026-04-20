using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;

namespace frontend.Services.Analysis;

public class MockAnalysisService : IAnalysisService
{
    public async Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<int, string> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(progressCallback);

        (int Progress, string Message)[] steps =
        [
            (0, "도면 파일 유효성을 확인하고 있습니다."),
            (30, "객체 추출 후보를 정리하고 있습니다."),
            (60, "연결 관계를 재구성하고 있습니다."),
            (100, "더미 분석 결과를 정리했습니다.")
        ];

        foreach ((int progress, string message) in steps)
        {
            cancellationToken.ThrowIfCancellationRequested();
            progressCallback(progress, message);
            await Task.Delay(progress == 100 ? 300 : 700, cancellationToken);

            if (simulateFailure && progress == 60)
            {
                throw new InvalidOperationException("MockAnalysisService에서 실패 시뮬레이션이 활성화되어 분석을 완료하지 못했습니다.");
            }
        }

        string drawingName = System.IO.Path.GetFileNameWithoutExtension(drawingFile.FileName);

        return new AnalysisResult
        {
            Summary = $"{drawingName} 도면에서 12개의 객체와 8개의 연결 관계를 더미 데이터로 구성했습니다.",
            ExtractedObjects =
            [
                "Pump P-101",
                "Valve V-210",
                "Heat Exchanger E-12",
                "Instrument Loop I-77"
            ],
            Connections =
            [
                "Pump P-101 -> Valve V-210",
                "Valve V-210 -> Heat Exchanger E-12",
                "Heat Exchanger E-12 -> Instrument Loop I-77"
            ],
            ReviewIssues =
            [
                new ReviewIssue
                {
                    Id = "RI-001",
                    Title = "펌프 주변 라벨 위치 확인 필요",
                    Severity = "High",
                    Description = "Pump P-101 인근 라벨이 배관 라인과 겹쳐 보여 OCR 결과를 다시 확인해야 합니다."
                },
                new ReviewIssue
                {
                    Id = "RI-002",
                    Title = "밸브 연결 방향 검토",
                    Severity = "Medium",
                    Description = "Valve V-210의 연결 방향이 기존 도면 표기와 반대로 해석될 가능성이 있습니다."
                },
                new ReviewIssue
                {
                    Id = "RI-003",
                    Title = "계기 태그 누락 여부 확인",
                    Severity = "Low",
                    Description = "Instrument Loop I-77에 연결된 세부 태그가 일부 축약되어 저장될 수 있습니다."
                }
            ],
            GeneratedDrawingSummary = "추출 객체를 기준으로 배치와 연결 흐름을 재구성한 미리보기용 결과가 생성되었습니다.",
            ReflectedElements =
            [
                "주요 장비 4개 반영",
                "배관 연결선 3개 반영",
                "검수 필요 포인트 3개 표시"
            ],
            VisualizationHint = "이 영역은 이후 확대/이동, 오버레이, 캔버스 렌더링 기능이 연결될 수 있도록 비워두었습니다."
        };
    }
}
