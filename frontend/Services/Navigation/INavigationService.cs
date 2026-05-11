using System;
using System.ComponentModel;
using frontend.Core;

namespace frontend.Services.Navigation;

public interface INavigationService : INotifyPropertyChanged
{
    ViewModelBase? CurrentViewModel { get; }

    bool CanGoBack { get; }

    void NavigateTo<TViewModel>(bool clearHistory = false) where TViewModel : ViewModelBase;

    /// <summary>
    /// 런타임 Type 으로 ViewModel 을 진입. PostLoginRouter 처럼 role 별 분기 결과 Type 을 그대로 받아 호출할 때 사용한다.
    /// 가드(미인증/관리자 전용) 동작은 generic 오버로드와 동일하게 적용된다.
    /// </summary>
    void NavigateTo(Type viewModelType, bool clearHistory = false);

    /// <summary>
    /// 로그인 직후/앱 부팅/로고 클릭 등에서 사용자의 권한 매트릭스에 맞는 기본 진입 화면으로 이동.
    /// 분기 정책은 내부 <see cref="IPostLoginRouter"/> 한 곳에서 관리되어 호출처는 일관된 결과를 얻는다.
    /// </summary>
    void NavigateToPostLoginEntry(frontend.State.UserPermissions permissions, bool clearHistory = true);

    void GoBack();

    /// <summary>
    /// 지정한 ViewModel 타입을 "인증 없이도 접근 가능한 공개 화면" 으로 등록한다.
    /// 앱 부트스트랩에서 LoginViewModel / SignUpViewModel 등을 등록하면,
    /// 세션이 미인증 상태일 때 다른 화면으로의 진입 요청이 자동으로 Login 으로 우회된다. (S306-285)
    /// </summary>
    void AllowUnauthenticated<TViewModel>() where TViewModel : ViewModelBase;

    /// <summary>
    /// 지정한 ViewModel 타입에 capability 진입 요구사항을 등록한다.
    /// requirement 가 false 를 반환하면 NavigateTo 호출이 안전한 화면으로 우회된다.
    /// (인증 상태 별 우회 대상: 인증됨 → DefaultAuthenticatedEntry, 미인증 → LoginViewModel)
    /// 예: <c>Restrict&lt;AdminDashboardViewModel&gt;(p =&gt; p.CanAccessAdminDashboard);</c>
    /// </summary>
    void Restrict<TViewModel>(System.Func<frontend.State.UserPermissions, bool> requirement)
        where TViewModel : ViewModelBase;

    /// <summary>
    /// 일반 권한 사용자(관리자 가드 우회 대상) 의 기본 진입 ViewModel 을 지정한다.
    /// 보통 HomeViewModel(도면 목록) 을 등록한다.
    /// </summary>
    void SetDefaultAuthenticatedEntry<TViewModel>() where TViewModel : ViewModelBase;
}
