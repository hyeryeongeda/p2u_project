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

    public string Title => "프로젝트";

    public string Description => Session.IsAnalyzing
        ? "(다른 작업 중... 완료 알림이 우측 하단에 표시됨)"
        : "최근 자동 생성 작업을 여기서 확인하고 새 프로젝트를 시작할 수 있습니다.";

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
        if (e.PropertyName is nameof(AppSession.IsAnalyzing))
        {
            OnPropertyChanged(nameof(Description));
        }
    }

    private void StartNewWork()
    {
        Session.BeginNewWorkflow();
        _navigationService.NavigateTo<UploadViewModel>();
    }
}
