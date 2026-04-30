using System;

namespace frontend.Models;

/// <summary>
/// 대시보드 도면 목록의 한 행을 표현하는 모델.
/// 추후 백엔드에서 도면 메타데이터를 받아오면 이 객체로 매핑한다.
/// </summary>
public class DrawingListItem
{
    /// <summary>도면 식별자(예: "DR-2026-001"). 백엔드 연동 후엔 서버에서 부여.</summary>
    public string Id { get; init; } = string.Empty;

    /// <summary>도면 제목(예: "CDU-02 Rev.4").</summary>
    public string Title { get; init; } = string.Empty;

    /// <summary>최초 등록 시각.</summary>
    public DateTime CreatedAt { get; init; }

    /// <summary>마지막 수정 시각.</summary>
    public DateTime ModifiedAt { get; init; }

    /// <summary>
    /// 분석 결과에 매핑되는 mock scene 파일명(확장자 제외).
    /// 예: "asset-fallback-scene" → Assets/MockScenes/asset-fallback-scene.json
    /// </summary>
    public string SceneFileName { get; init; } = string.Empty;

    public string FileName { get; init; } = string.Empty;

    public string SourceFile { get; init; } = string.Empty;

    public string InputFormat { get; init; } = string.Empty;

    public string Status { get; init; } = string.Empty;

    public string PipelineRoute { get; init; } = string.Empty;

    public long FileSizeBytes { get; init; }

    /// <summary>UI 표시용 등록 일자(yyyy-MM-dd).</summary>
    public string DisplayCreatedDate => CreatedAt.ToString("yyyy-MM-dd");

    /// <summary>UI 표시용 수정 일자(yyyy-MM-dd).</summary>
    public string DisplayModifiedDate => ModifiedAt.ToString("yyyy-MM-dd");
}
