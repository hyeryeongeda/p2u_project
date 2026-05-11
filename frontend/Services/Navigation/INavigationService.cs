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

    /// <summary>
    /// 지정한 ViewModel 타입을 "관리자(ADMIN) 전용 화면" 으로 등록한다.
    /// 본 메서드로 등록된 타입은 세션의 CurrentUserRole 이 ADMIN 이 아닐 경우 NavigateTo 호출이 우회된다.
    /// (인증 상태 별 우회 대상: 인증됨 → DefaultAuthenticatedEntry, 미인증 → LoginViewModel)
    /// </summary>
    void RestrictToAdmin<TViewModel>() where TViewModel : ViewModelBase;

    /// <summary>
    /// 일반 권한 사용자(관리자 가드 우회 대상) 의 기본 진입 ViewModel 을 지정한다.
    /// 보통 HomeViewModel(도면 목록) 을 등록한다.
    /// </summary>
    void SetDefaultAuthenticatedEntry<TViewModel>() where TViewModel : ViewModelBase;
}
