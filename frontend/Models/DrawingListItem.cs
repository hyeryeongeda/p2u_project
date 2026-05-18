using System;
using System.Globalization;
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
    private int _progress;
    private string _currentStepText = string.Empty;
    private string _completedAtText = string.Empty;
    private bool _isSelectedForDeletion;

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
    /// 예: "Dashboard/asset-fallback-scene" → Assets/MockScenes/Dashboard/asset-fallback-scene.json
    /// </summary>
    // May include a MockScenes-relative folder such as Dashboard/asset-fallback-scene.
    public string SceneFileName { get; init; } = string.Empty;

    public string FileName { get; init; } = string.Empty;

    public string SourceFile { get; init; } = string.Empty;

    public string InputFormat { get; init; } = string.Empty;

    public string AnalysisModelKey { get; init; } = string.Empty;

    public string OwnerId { get; init; } = string.Empty;

    public string OwnerName { get; init; } = string.Empty;

    public string DepartmentName { get; init; } = string.Empty;

    public DrawingScope Scope { get; init; } = DrawingScope.Mine;

    /// <summary>
    /// 도면 처리 상태 (예: "PROCESSING", "COMPLETED", "FAILED", 빈 문자열=Idle).
    /// 분석 진행 중에 동적으로 갱신되며 UI 가 즉시 반영하도록 INotifyPropertyChanged 로 알림.
    /// </summary>
    public string Status
    {
        get => _status;
        set
        {
            if (SetProperty(ref _status, DrawingStatusMapper.NormalizeStatusValue(value)))
            {
                OnPropertyChanged(nameof(IsProcessing));
                OnPropertyChanged(nameof(IsReady));
                OnPropertyChanged(nameof(IsFailed));
                OnPropertyChanged(nameof(IsIdle));
                OnPropertyChanged(nameof(IsCompleted));
                OnPropertyChanged(nameof(IsUploaded));
                OnPropertyChanged(nameof(IsCancelled));
                OnPropertyChanged(nameof(AnalysisStatus));
            }
        }
    }

    public string PipelineRoute { get; init; } = string.Empty;

    public long FileSizeBytes { get; init; }

    public bool HasCreatedAtValue { get; init; } = true;

    /// <summary>UI 표시용 등록 일자(yyyy-MM-dd).</summary>
    public string DisplayCreatedDate => HasCreatedAtValue
        ? CreatedAt.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)
        : "-";

    public string DisplayRegisteredAtText => HasCreatedAtValue
        ? CreatedAt.ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture)
        : "-";

    public string DisplayRegisteredAtLabel => $"등록일시: {DisplayRegisteredAtText}";

    /// <summary>UI 표시용 수정 일자(yyyy-MM-dd).</summary>
    public string DisplayModifiedDate => ModifiedAt.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

    public string DisplayAnalysisModelName => ToAnalysisModelDisplayName(AnalysisModelKey);

    public string DisplayAnalysisModelLabel => $"분석 모델: {DisplayAnalysisModelName}";

    public string DisplayAuthorName
    {
        get
        {
            return UserDisplayName.Resolve(
                displayName: OwnerName,
                departmentName: DepartmentName);
        }
    }

    public string DisplayAuthorLabel
    {
        get
        {
            string author = DisplayAuthorName;
            string department = DepartmentName?.Trim() ?? string.Empty;
            return string.IsNullOrWhiteSpace(department)
                ? $"작성자: {author}"
                : $"작성자: {author} · {department}";
        }
    }

    /// <summary>분석/UI 생성 처리가 진행 중인 상태.</summary>
    public DrawingStatus AnalysisStatus => DrawingStatusMapper.Parse(_status);

    public bool IsProcessing => DrawingStatusMapper.IsProcessing(_status);

    /// <summary>처리가 완료되어 결과를 열 수 있는 상태(빈 문자열도 ready 로 간주).</summary>
    public bool IsReady => string.IsNullOrWhiteSpace(_status)
        || DrawingStatusMapper.IsCompleted(_status);

    /// <summary>처리에 실패한 상태.</summary>
    public bool IsFailed => DrawingStatusMapper.IsFailed(_status);

    public bool IsCancelled => DrawingStatusMapper.IsCancelled(_status);

    /// <summary>아직 어떤 상태도 부여되지 않은(빈 문자열) 상태.</summary>
    public bool IsIdle => string.IsNullOrWhiteSpace(_status);

    /// <summary>처리가 명시적으로 완료된 상태(Idle 은 제외). 카드의 "✓ 완료" 뱃지 표시 조건.</summary>
    public bool IsCompleted => DrawingStatusMapper.IsCompleted(_status);

    public bool IsUploaded => DrawingStatusMapper.IsUploaded(_status);

    /// <summary>
    /// 진행 중일 때 카드 내부에 표시되는 진행률(0~100).
    /// HomeViewModel 이 Session.Analysis.AnalysisProgress 에서 복사해 갱신한다.
    /// </summary>
    public int Progress
    {
        get => _progress;
        set
        {
            int clamped = value < 0 ? 0 : value > 100 ? 100 : value;
            if (SetProperty(ref _progress, clamped))
            {
                OnPropertyChanged(nameof(ProgressDisplayText));
            }
        }
    }

    /// <summary>UI 표시용 진행률 텍스트("68%").</summary>
    public string ProgressDisplayText => $"{_progress}%";

    /// <summary>
    /// 진행 중일 때 카드 내부에 표시되는 현재 단계 텍스트(예: "심볼 인식 중...").
    /// HomeViewModel 이 AnalysisStage 매핑으로 갱신한다.
    /// </summary>
    public string CurrentStepText
    {
        get => _currentStepText;
        set => SetProperty(ref _currentStepText, value ?? string.Empty);
    }

    /// <summary>
    /// 완료된 직후 카드에 표시할 보조 메타("정확도 100% · 201개 심볼" 등). 비어 있으면 표시되지 않는다.
    /// </summary>
    public string CompletedAtText
    {
        get => _completedAtText;
        set
        {
            if (SetProperty(ref _completedAtText, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(HasCompletedAtText));
            }
        }
    }

    public bool HasCompletedAtText => !string.IsNullOrWhiteSpace(_completedAtText);

    public bool IsSelectedForDeletion
    {
        get => _isSelectedForDeletion;
        set => SetProperty(ref _isSelectedForDeletion, value);
    }

    private static string ToAnalysisModelDisplayName(string? value)
    {
        string normalized = (value ?? string.Empty).Trim().ToLowerInvariant();
        return normalized switch
        {
            "" or "default" or "v21" => "기본 모델",
            "pid" => "PID 모델",
            "v22" => "v22 모델",
            "v23" => "v23 모델",
            "yh" => "YH 모델",
            "precision" => "Precision 모델",
            "baseline" => "Baseline 모델",
            "robust" => "Robust 모델",
            "strict" => "Strict 모델",
            "omni" => "Omni 모델",
            "unknown" => "모델 정보 없음",
            _ => "모델 정보 없음"
        };
    }
}
