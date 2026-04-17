using System.Windows.Input;
using frontend.Core;
using frontend.Services.Interfaces;
using frontend.ViewModels.Upload;

namespace frontend.ViewModels.Home;

public class HomeViewModel : ObservableObject
{
    private readonly INavigationService _navigationService;
    private readonly UploadViewModel _uploadViewModel;

    public HomeViewModel(INavigationService navigationService, UploadViewModel uploadViewModel)
    {
        _navigationService = navigationService;
        _uploadViewModel = uploadViewModel;
        NavigateToUploadCommand = new RelayCommand(OpenUpload);
    }

    public string Title => "도면 분석 도구";

    public string Description => "이 단계에서는 Home과 Upload 화면만 MVVM 구조로 분리했습니다. 업로드부터 시작하고 이후 분석/저장 기능을 연결할 수 있도록 준비해두었습니다.";

    public ICommand NavigateToUploadCommand { get; }

    private void OpenUpload()
    {
        _navigationService.NavigateTo(_uploadViewModel);
    }
}
