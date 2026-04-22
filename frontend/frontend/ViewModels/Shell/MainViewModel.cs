using System.ComponentModel;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Shell;

public class MainViewModel : ObservableObject
{
    private readonly INavigationService _navigationService;
    private readonly AppSession _session;

    public MainViewModel(INavigationService navigationService, AppSession session)
    {
        _navigationService = navigationService;
        _session = session;

        _navigationService.PropertyChanged += OnNavigationServicePropertyChanged;
        _session.PropertyChanged += OnSessionPropertyChanged;

        NavigateHomeCommand = new RelayCommand(() => _navigationService.NavigateTo<HomeViewModel>(clearHistory: true));
        NavigateUploadCommand = new RelayCommand(OpenUpload);
        NavigateSignUpCommand = new RelayCommand(() => _navigationService.NavigateTo<SignUpViewModel>());
        GoBackCommand = new RelayCommand(_navigationService.GoBack, () => _navigationService.CanGoBack);

        _navigationService.NavigateTo<HomeViewModel>(clearHistory: true);
    }

    public ViewModelBase? CurrentViewModel => _navigationService.CurrentViewModel;

    public string CurrentStepLabel => _session.CurrentStepLabel;

    public string StatusMessage => _session.StatusMessage;

    public string SelectedFileSummary => _session.SelectedFileSummary;

    /// <summary>
    /// 인증(회원가입/로그인) 화면일 때 true.
    /// 셸 사이드바를 숨기고 콘텐츠를 풀블리드로 보여주는 데 사용.
    /// </summary>
    public bool IsAuthMode => CurrentViewModel is SignUpViewModel;

    /// <summary>
    /// 인증 화면이 아닐 때만 사이드바 표시.
    /// </summary>
    public bool IsShellVisible => !IsAuthMode;

    public ICommand NavigateHomeCommand { get; }

    public ICommand NavigateUploadCommand { get; }

    public ICommand NavigateSignUpCommand { get; }

    public ICommand GoBackCommand { get; }

    private void OpenUpload()
    {
        if (_session.SelectedDrawingFile is null)
        {
            _session.BeginNewWorkflow();
        }
        else
        {
            _session.CurrentStep = WorkflowStep.Upload;
            _session.StatusMessage = "업로드 화면에서 파일을 다시 확인하거나 교체할 수 있습니다.";
        }

        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void OnNavigationServicePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(INavigationService.CurrentViewModel))
        {
            OnPropertyChanged(nameof(CurrentViewModel));
            OnPropertyChanged(nameof(IsAuthMode));
            OnPropertyChanged(nameof(IsShellVisible));
        }

        if (e.PropertyName is nameof(INavigationService.CurrentViewModel) or nameof(INavigationService.CanGoBack))
        {
            ((RelayCommand)GoBackCommand).RaiseCanExecuteChanged();
        }
    }

    private void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AppSession.CurrentStep) or nameof(AppSession.CurrentStepLabel))
        {
            OnPropertyChanged(nameof(CurrentStepLabel));
        }

        if (e.PropertyName is nameof(AppSession.StatusMessage))
        {
            OnPropertyChanged(nameof(StatusMessage));
        }

        if (e.PropertyName is nameof(AppSession.SelectedDrawingFile) or nameof(AppSession.SelectedFileSummary))
        {
            OnPropertyChanged(nameof(SelectedFileSummary));
        }
    }
}
