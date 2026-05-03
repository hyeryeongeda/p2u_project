using System;
using frontend.Core;

namespace frontend.Models;

/// <summary>
/// 대시보드 도면 목록의 한 행을 표현하는 모델.
/// 추후 백엔드에서 도면 메타데이터를 받아오면 이 객체로 매핑한다.
/// Status 는 동적으로 변경될 수 있어(분석 중 → 완료) ObservableObject 로 알림한다.
/// </summary>
public class DrawingListItem : ObservableObject
{
    private string _status = string.Empty;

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

    /// <summary>
    /// 도면 처리 상태 (예: "PROCESSING", "COMPLETED", "FAILED", 빈 문자열=Idle).
    /// 분석 진행 중에 동적으로 갱신되며 UI 가 즉시 반영하도록 INotifyPropertyChanged 로 알림.
    /// </summary>
    public string Status
    {
        get => _status;
        set
        {
            if (SetProperty(ref _status, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(IsProcessing));
                OnPropertyChanged(nameof(IsReady));
                OnPropertyChanged(nameof(IsFailed));
                OnPropertyChanged(nameof(IsIdle));
            }
        }
    }

    public string PipelineRoute { get; init; } = string.Empty;

    public long FileSizeBytes { get; init; }

    /// <summary>UI 표시용 등록 일자(yyyy-MM-dd).</summary>
    public string DisplayCreatedDate => CreatedAt.ToString("yyyy-MM-dd");

    /// <summary>UI 표시용 수정 일자(yyyy-MM-dd).</summary>
    public string DisplayModifiedDate => ModifiedAt.ToString("yyyy-MM-dd");

    /// <summary>분석/UI 생성 처리가 진행 중인 상태.</summary>
    public bool IsProcessing => string.Equals(_status, DrawingStatus.Processing, StringComparison.OrdinalIgnoreCase);

    /// <summary>처리가 완료되어 결과를 열 수 있는 상태(빈 문자열도 ready 로 간주).</summary>
    public bool IsReady => string.IsNullOrWhiteSpace(_status)
        || string.Equals(_status, DrawingStatus.Completed, StringComparison.OrdinalIgnoreCase);

    /// <summary>처리에 실패한 상태.</summary>
    public bool IsFailed => string.Equals(_status, DrawingStatus.Failed, StringComparison.OrdinalIgnoreCase);

    /// <summary>아직 어떤 상태도 부여되지 않은(빈 문자열) 상태.</summary>
    public bool IsIdle => string.IsNullOrWhiteSpace(_status);
}

/// <summary>
/// DrawingListItem.Status 에 사용되는 표준 문자열 상수.
/// 백엔드 응답과 호환되도록 대문자 SCREAMING_SNAKE 표기를 사용한다.
/// </summary>
public static class DrawingStatus
{
    public const string Processing = "PROCESSING";
    public const string Completed = "COMPLETED";
    public const string Failed = "FAILED";
}
