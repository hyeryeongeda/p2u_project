namespace frontend.Services.Analysis;

internal static class AnalysisProgressStepMapper
{
    public const string Preparing = "preparing";
    public const string Uploading = "uploading";
    public const string Parsing = "parsing";
    public const string Rendering = "rendering";
    public const string SymbolDetect = "symbol_detect";
    public const string Ocr = "ocr";
    public const string TextMatch = "text_match";
    public const string Topology = "topology";
    public const string GraphBuild = "graph_build";
    public const string Exporting = "exporting";
    public const string Saving = "saving";
    public const string ResultReady = "result_ready";
    public const string Completed = "completed";
    public const string Failed = "failed";

    public static string? Normalize(string? step)
    {
        if (string.IsNullOrWhiteSpace(step))
        {
            return null;
        }

        string normalized = step.Trim().Replace('-', '_').Replace(' ', '_').ToLowerInvariant();
        return normalized switch
        {
            Preparing or Uploading or Parsing or Rendering
                or SymbolDetect or Ocr or TextMatch
                or Topology or GraphBuild
                or Exporting or Saving or ResultReady
                or Completed or Failed => normalized,
            _ => null
        };
    }

    public static string ResolveDisplayText(string? step, AnalysisProgressStage fallbackStage)
    {
        return Normalize(step) switch
        {
            Preparing => "분석 준비 중",
            Uploading => "도면 업로드 중",
            Parsing => "도면 파싱 중",
            Rendering => "도면 렌더링 중",
            SymbolDetect => "심볼 인식 중",
            Ocr => "텍스트 인식 중",
            TextMatch => "텍스트 매칭 중",
            Topology => "연결 관계 분석 중",
            GraphBuild => "그래프 생성 중",
            Exporting => "결과 생성 중",
            Saving => "분석 결과 저장 중",
            ResultReady => "UI 표시 준비 중",
            Completed => "분석 완료",
            Failed => "분석 실패",
            _ => ResolveFallbackDisplayText(fallbackStage)
        };
    }

    public static string ResolveDashboardText(string? step, AnalysisProgressStage fallbackStage)
    {
        return ResolveDisplayText(step, fallbackStage) + "...";
    }

    public static int ResolveBreadcrumbIndex(string? step, AnalysisProgressStage fallbackStage)
    {
        return Normalize(step) switch
        {
            Preparing or Uploading or Parsing or Rendering => 0,
            SymbolDetect or Ocr or TextMatch => 1,
            Topology or GraphBuild => 2,
            Exporting or Saving or ResultReady => 3,
            Completed => 4,
            Failed => -1,
            _ => ResolveFallbackBreadcrumbIndex(fallbackStage)
        };
    }

    public static AnalysisProgressStage ResolveStage(string? step, AnalysisProgressStage fallbackStage)
    {
        return Normalize(step) switch
        {
            Preparing => AnalysisProgressStage.Preparing,
            Uploading or Parsing or Rendering => AnalysisProgressStage.Uploading,
            SymbolDetect or Ocr or TextMatch => AnalysisProgressStage.Analyzing,
            Topology or GraphBuild or Exporting or Saving or ResultReady => AnalysisProgressStage.LoadingResult,
            Completed => AnalysisProgressStage.Completed,
            Failed => AnalysisProgressStage.Failed,
            _ => fallbackStage
        };
    }

    private static string ResolveFallbackDisplayText(AnalysisProgressStage stage)
    {
        return stage switch
        {
            AnalysisProgressStage.Unknown => "분석 상태 확인 중",
            AnalysisProgressStage.Preparing => "준비 중",
            AnalysisProgressStage.Uploading => "업로드 중",
            AnalysisProgressStage.RequestingAnalysis => "분석 요청 중",
            AnalysisProgressStage.Analyzing => "AI 분석 중",
            AnalysisProgressStage.LoadingResult => "결과 조회 중",
            AnalysisProgressStage.Completed => "분석 완료",
            AnalysisProgressStage.Failed => "분석 실패",
            _ => "처리 중"
        };
    }

    private static int ResolveFallbackBreadcrumbIndex(AnalysisProgressStage stage)
    {
        return stage switch
        {
            AnalysisProgressStage.Preparing or AnalysisProgressStage.Uploading => 0,
            AnalysisProgressStage.RequestingAnalysis or AnalysisProgressStage.Analyzing => 1,
            AnalysisProgressStage.LoadingResult => 2,
            AnalysisProgressStage.Completed => 4,
            _ => -1
        };
    }
}
