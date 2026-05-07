using System.ComponentModel;
using frontend.Core;

namespace frontend.Services.Navigation;

public interface INavigationService : INotifyPropertyChanged
{
    ViewModelBase? CurrentViewModel { get; }

    bool CanGoBack { get; }

    void NavigateTo<TViewModel>(bool clearHistory = false) where TViewModel : ViewModelBase;

    void GoBack();

    /// <summary>
    /// 지정한 ViewModel 타입을 "인증 없이도 접근 가능한 공개 화면" 으로 등록한다.
    /// 앱 부트스트랩에서 LoginViewModel / SignUpViewModel 등을 등록하면,
    /// 세션이 미인증 상태일 때 다른 화면으로의 진입 요청이 자동으로 Login 으로 우회된다. (S306-285)
    /// </summary>
    void AllowUnauthenticated<TViewModel>() where TViewModel : ViewModelBase;
}
