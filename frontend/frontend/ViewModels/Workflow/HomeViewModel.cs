using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.State;

namespace frontend.ViewModels.Workflow;

public class HomeViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;

    public HomeViewModel(AppSession session, INavigationService navigationService)
        : base(session)
    {
        _navigationService = navigationService;
        StartNewWorkCommand = new RelayCommand(StartNewWork);
    }

    public string Title => "도면 업로드 워크플로";

    public string Description => "인증 영역과 분리된 상태에서 업로드, 분석, 결과 검수, 저장 흐름을 단계별로 확장할 수 있는 셸 골격입니다.";

    public string SelectedFileSummary => Session.SelectedFileSummary;

    public string CurrentStepLabel => Session.CurrentStepLabel;

    public string StatusMessage => Session.StatusMessage;

    public string ResultSummary => Session.AnalysisResult?.Summary ?? "아직 분석 결과가 없습니다.";

    public string SaveSummary => Session.SaveResult is null
        ? "저장 이력이 없습니다."
        : Session.SaveResult.IsSuccess
            ? $"{Session.SaveResult.SavedAt:yyyy-MM-dd HH:mm} 저장 완료"
            : "저장 실패 이력이 있습니다.";

    public ICommand StartNewWorkCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.Home;

        if (string.IsNullOrWhiteSpace(Session.StatusMessage))
        {
            Session.StatusMessage = "새 작업을 시작할 준비가 되었습니다.";
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.SelectedDrawingFile) or nameof(AppSession.SelectedFileSummary))
        {
            OnPropertyChanged(nameof(SelectedFileSummary));
        }

        if (e.PropertyName is nameof(AppSession.CurrentStep) or nameof(AppSession.CurrentStepLabel))
        {
            OnPropertyChanged(nameof(CurrentStepLabel));
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(AppSession.AnalysisResult))
        {
            OnPropertyChanged(nameof(ResultSummary));
        }

        if (e.PropertyName is nameof(AppSession.SaveResult))
        {
            OnPropertyChanged(nameof(SaveSummary));
        }
    }

    private void StartNewWork()
    {
        Session.BeginNewWorkflow();
        _navigationService.NavigateTo<UploadViewModel>();
    }
}
