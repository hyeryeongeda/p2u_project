using System.ComponentModel;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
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

        _saveCommand = new AsyncRelayCommand(SaveAsync, () => Session.AnalysisResult is not null && !Session.IsSaving);
        SaveCommand = _saveCommand;
        GoHomeCommand = new RelayCommand(GoHome);
        BackToReviewCommand = new RelayCommand(BackToReview);
    }

    public string AnalysisSummary => Session.AnalysisResult?.Summary ?? "저장할 분석 결과가 없습니다.";

    public string StatusMessage => Session.StatusMessage;

    public string ErrorMessage => Session.ErrorMessage;

    public string ConfirmationMessage => Session.ConfirmationMessage;

    public string SaveMessage => Session.SaveResult?.Message ?? "아직 저장을 실행하지 않았습니다.";

    public string SavedAt => Session.SaveResult?.SavedAt?.ToString("yyyy-MM-dd HH:mm:ss") ?? "-";

    public string StorageReference => Session.SaveResult?.StorageReference ?? "-";

    public bool SimulateNextSaveFailure
    {
        get => Session.SimulateNextSaveFailure;
        set => Session.SimulateNextSaveFailure = value;
    }

    public bool HasSaveResult => Session.SaveResult is not null;

    public ICommand SaveCommand { get; }

    public ICommand GoHomeCommand { get; }

    public ICommand BackToReviewCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.SaveResult;

        if (Session.AnalysisResult is null)
        {
            Session.StatusMessage = "저장할 결과가 없습니다. 검수 단계로 돌아가주세요.";
            Session.ErrorMessage = "분석 결과가 비어 있습니다.";
        }
        else if (Session.SaveResult is null)
        {
            Session.StatusMessage = "검토가 끝난 결과를 저장할 수 있습니다.";
            Session.ErrorMessage = string.Empty;
        }
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.AnalysisResult))
        {
            OnPropertyChanged(nameof(AnalysisSummary));
            _saveCommand.RaiseCanExecuteChanged();
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(AppSession.ErrorMessage))
        {
            OnPropertyChanged(nameof(ErrorMessage));
        }

        if (e.PropertyName is nameof(AppSession.ConfirmationMessage))
        {
            OnPropertyChanged(nameof(ConfirmationMessage));
        }

        if (e.PropertyName is nameof(AppSession.SaveResult))
        {
            OnPropertyChanged(nameof(SaveMessage));
            OnPropertyChanged(nameof(SavedAt));
            OnPropertyChanged(nameof(StorageReference));
            OnPropertyChanged(nameof(HasSaveResult));
        }

        if (e.PropertyName is nameof(AppSession.SimulateNextSaveFailure))
        {
            OnPropertyChanged(nameof(SimulateNextSaveFailure));
        }

        if (e.PropertyName is nameof(AppSession.IsSaving))
        {
            _saveCommand.RaiseCanExecuteChanged();
        }
    }

    private async Task SaveAsync()
    {
        if (Session.AnalysisResult is null)
        {
            Session.ErrorMessage = "저장할 분석 결과가 없습니다.";
            return;
        }

        bool simulateFailure = Session.SimulateNextSaveFailure;
        Session.SimulateNextSaveFailure = false;
        Session.IsSaving = true;
        Session.StatusMessage = "결과 저장을 진행하고 있습니다.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;

        try
        {
            SaveResult saveResult = await _resultStorageService.SaveAsync(
                Session,
                simulateFailure,
                CancellationToken.None);

            Session.SaveResult = saveResult;

            if (saveResult.IsSuccess)
            {
                Session.HasUnsavedChanges = false;
                Session.StatusMessage = "저장이 완료되었습니다.";
                Session.ConfirmationMessage = saveResult.Message;
                Session.ErrorMessage = string.Empty;
            }
            else
            {
                Session.StatusMessage = "저장에 실패했습니다. 다시 시도하거나 검토 단계로 돌아갈 수 있습니다.";
                Session.ErrorMessage = saveResult.Message;
            }
        }
        finally
        {
            Session.IsSaving = false;
        }
    }

    private void GoHome()
    {
        Session.CurrentStep = WorkflowStep.Home;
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
