using frontend.Core;
using frontend.Models;

namespace frontend.State;

/// <summary>
/// 워크플로우/네비게이션 도메인 슬라이스.
///
/// 보유 상태
///   • CurrentStep — 사용자가 현재 머무는 워크플로우 단계(Home/Upload/AnalysisProgress/ResultReview/SaveResult)
///   • SelectedDrawingFile — 업로드 폼이 들고 있는 현재 선택 파일
///   • CurrentDrawingItem — 현재 진행/검토 중인 도면 카드 참조
///   • CurrentStepLabel / SelectedFileSummary — UI 표시용 파생 멤버
///
/// 외부 mutation 은 본 클래스의 action 메서드(NavigateTo / SelectFile / ClearFile / AttachDrawingItem / ClearDrawingItem) 를 통해 일어난다.
/// </summary>
public sealed class WorkflowState : ObservableObject
{
    private WorkflowStep _currentStep = WorkflowStep.Home;
    private DrawingFile? _selectedDrawingFile;
    private DrawingListItem? _currentDrawingItem;

    public WorkflowStep CurrentStep
    {
        get => _currentStep;
        private set
        {
            if (SetProperty(ref _currentStep, value))
            {
                OnPropertyChanged(nameof(CurrentStepLabel));
            }
        }
    }

    public DrawingFile? SelectedDrawingFile
    {
        get => _selectedDrawingFile;
        private set
        {
            if (SetProperty(ref _selectedDrawingFile, value))
            {
                OnPropertyChanged(nameof(SelectedFileSummary));
            }
        }
    }

    public DrawingListItem? CurrentDrawingItem
    {
        get => _currentDrawingItem;
        private set => SetProperty(ref _currentDrawingItem, value);
    }

    /// <summary>워크플로우 단계의 한글 라벨(헤더/사이드바 등에서 사용).</summary>
    public string CurrentStepLabel => CurrentStep switch
    {
        WorkflowStep.Home => "대시보드",
        WorkflowStep.Upload => "새 도면",
        WorkflowStep.AnalysisProgress => "처리 중",
        WorkflowStep.ResultReview => "생성된 UI",
        WorkflowStep.SaveResult => "저장",
        _ => "알 수 없음"
    };

    /// <summary>선택된 도면 요약 텍스트(업로드 폼 등에서 사용).</summary>
    public string SelectedFileSummary =>
        SelectedDrawingFile is null
            ? "선택된 도면이 없습니다."
            : $"{SelectedDrawingFile.FileName} ({SelectedDrawingFile.DisplaySize})";

    // ============ Actions ============

    public void NavigateTo(WorkflowStep step) => CurrentStep = step;

    public void SelectFile(DrawingFile file) => SelectedDrawingFile = file;

    public void ClearFile() => SelectedDrawingFile = null;

    public void AttachDrawingItem(DrawingListItem item) => CurrentDrawingItem = item;

    public void ClearDrawingItem() => CurrentDrawingItem = null;
}
