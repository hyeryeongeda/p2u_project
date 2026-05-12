using System.ComponentModel;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.Services.Storage;
using frontend.State;

namespace frontend.ViewModels.Workflow;

public class SaveResultViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IResultStorageService _resultStorageService;
    private readonly AsyncRelayCommand _saveCommand;

    public SaveResultViewModel(
        AppSession session,
        INavigationService navigationService,
        IResultStorageService resultStorageService)
        : base(session)
    {
        _navigationService = navigationService;
        _resultStorageService = resultStorageService;

        _saveCommand = new AsyncRelayCommand(SaveAsync, () => !Session.Save.IsSaving);
        SaveCommand = _saveCommand;
        GoHomeCommand = new RelayCommand(GoHome);
        BackToReviewCommand = new RelayCommand(BackToReview);
    }

    public string AnalysisSummary => Session.Analysis.AnalysisResult?.Summary ?? "확인할 분석 결과가 없습니다.";

    public string StatusMessage => Session.Notifications.StatusMessage;

    public string ErrorMessage => Session.Notifications.ErrorMessage;

    public string ConfirmationMessage => Session.Notifications.ConfirmationMessage;

    public string SaveMessage => Session.Save.SaveResult?.Message ?? "아직 서버 자동 저장 상태를 확인하지 않았습니다.";

    public string SavedAt => Session.Save.SaveResult?.SavedAt?.ToString("yyyy-MM-dd HH:mm:ss") ?? "-";

    public string StorageReference => Session.Save.SaveResult?.StorageReference ?? "-";

    public bool SimulateNextSaveFailure
    {
        get => Session.Save.SimulateNextSaveFailure;
        set => Session.Save.SimulateNextSaveFailure = value;
    }

    public bool HasSaveResult => Session.Save.SaveResult is not null;

    public ICommand SaveCommand { get; }

    public ICommand GoHomeCommand { get; }

    public ICommand BackToReviewCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.Workflow.NavigateTo(WorkflowStep.SaveResult);

        if (Session.Analysis.AnalysisResult is null)
        {
            Session.Notifications.SetStatus("확인할 결과가 없습니다. 검수 단계로 돌아가주세요.");
            Session.Notifications.SetError("분석 결과가 준비되지 않았습니다.");
        }
        else if (Session.Save.SaveResult is null)
        {
            Session.Notifications.SetStatus("검토가 끝난 결과의 서버 자동 저장 상태를 확인할 수 있습니다.");
            Session.Notifications.ClearError();
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AnalysisState.AnalysisResult))
        {
            OnPropertyChanged(nameof(AnalysisSummary));
            _saveCommand.RaiseCanExecuteChanged();
        }

        if (e.PropertyName is nameof(NotificationState.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(NotificationState.ErrorMessage))
        {
            OnPropertyChanged(nameof(ErrorMessage));
        }

        if (e.PropertyName is nameof(NotificationState.ConfirmationMessage))
        {
            OnPropertyChanged(nameof(ConfirmationMessage));
        }

        if (e.PropertyName is nameof(SaveState.SaveResult))
        {
            OnPropertyChanged(nameof(SaveMessage));
            OnPropertyChanged(nameof(SavedAt));
            OnPropertyChanged(nameof(StorageReference));
            OnPropertyChanged(nameof(HasSaveResult));
        }

        if (e.PropertyName is nameof(SaveState.SimulateNextSaveFailure))
        {
            OnPropertyChanged(nameof(SimulateNextSaveFailure));
        }

        if (e.PropertyName is nameof(SaveState.IsSaving))
        {
            _saveCommand.RaiseCanExecuteChanged();
        }
    }

    private async Task SaveAsync()
    {
        await ResultSaveWorkflow.ExecuteAsync(Session, _resultStorageService, CancellationToken.None);
    }

    private void GoHome()
    {
        Session.Workflow.NavigateTo(WorkflowStep.Home);
        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    private void BackToReview()
    {
        if (_navigationService.CanGoBack)
        {
            _navigationService.GoBack();
            return;
        }

        _navigationService.NavigateTo<ResultReviewViewModel>();
    }
}
