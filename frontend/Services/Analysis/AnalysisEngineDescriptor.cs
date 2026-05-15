using System.Collections.Generic;

namespace frontend.Services.Analysis;

/// <summary>
/// 서버에서 조회한 분석 엔진 한 종류에 대한 메타데이터.
/// </summary>
/// <param name="EngineKey">엔진 식별 키 (예: "yh", "pid", "v22").</param>
/// <param name="SupportedInputs">지원 입력 포맷 목록 (예: ["PDF", "DWG", "DXF"]).</param>
/// <param name="IsDefault">기본 선택 엔진 여부.</param>
/// <param name="IsAvailable">현재 사용 가능 여부 (weight 파일 존재 등).</param>
/// <param name="UnavailableReason">사용 불가 이유. <see cref="IsAvailable"/> 이 true 이면 null.</param>
/// <param name="IsFallback">서버 조회 실패 시 클라이언트가 생성한 임시 항목 여부.</param>
public sealed record AnalysisEngineDescriptor(
    string EngineKey,
    IReadOnlyList<string> SupportedInputs,
    bool IsDefault,
    bool IsAvailable,
    string? UnavailableReason,
    bool IsFallback);
