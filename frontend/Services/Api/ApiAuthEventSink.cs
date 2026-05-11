using System;
using System.Windows;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Auth;

namespace frontend.Services.Api;

/// <summary>
/// 기본 <see cref="IApiAuthEventSink"/> 구현. 401/403 에 대해 다음 동작을 한다.
///  • 401: 인증 만료/무효 — 토큰과 세션 컨텍스트를 비우고 LoginViewModel 로 강제 이동.
///         로그인 시도 자체의 401 은 정상적인 실패이므로 세션이 아직 인증되지 않은 상태에서는 반응하지 않는다.
///  • 403: 권한 부족 — 사용자에게 안내 메시지(<see cref="AppSession.ErrorMessage"/>) 만 노출.
///         자동 화면 우회는 하지 않는다(특정 리소스에 대한 권한 부족과 전역 권한 손실을 응답만으로 구분할 수 없음).
/// 모든 동작은 UI 스레드(<see cref="Application.Current"/>.Dispatcher) 상에서 수행된다.
/// </summary>
public sealed class ApiAuthEventSink : IApiAuthEventSink
{
    private readonly AppSession _session;
    private readonly INavigationService _navigationService;
    private readonly IAuthTokenProvider _authTokenProvider;

    public ApiAuthEventSink(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider)
    {
        _session = session ?? throw new ArgumentNullException(nameof(session));
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _authTokenProvider = authTokenProvider ?? throw new ArgumentNullException(nameof(authTokenProvider));
    }

    public void OnUnauthorized(string requestPath)
    {
        // 로그인 호출 자체가 401 로 떨어진 경우(잘못된 자격증명) 에는 LoginViewModel 이 메시지를 표시한다.
        // 그 시점엔 세션이 아직 인증되지 않은 상태이므로 본 sink 는 아무 것도 하지 않는다.
        if (!_session.IsAuthenticated)
        {
            return;
        }

        Dispatch(() =>
        {
            // 토큰/세션 컨텍스트 정리 — UserMenuContext.Logout 과 동일한 형태.
            _authTokenProvider.Clear();
            _session.CurrentUserIdentifier = null;
            _session.CurrentUserId = null;
            _session.CurrentUserRole = null;
            _session.CurrentUserName = null;
            _session.ResetResults();
            _session.SelectedDrawingFile = null;
            _session.ErrorMessage = "인증이 만료되어 로그아웃되었습니다. 다시 로그인해 주세요.";

            _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
        });
    }

    public void OnForbidden(string requestPath)
    {
        // 권한 부족: 화면을 강제로 옮기지 않고 안내 메시지만 노출한다.
        // 호출자(VM) 는 기존 catch 블록에서 자체 메시지를 표시할 수 있으며 둘은 공존 가능하다.
        Dispatch(() =>
        {
            _session.ErrorMessage = "요청을 처리할 권한이 없습니다.";
        });
    }

    private static void Dispatch(Action action)
    {
        Application? app = Application.Current;
        if (app is null)
        {
            action();
            return;
        }

        if (app.Dispatcher.CheckAccess())
        {
            action();
        }
        else
        {
            app.Dispatcher.Invoke(action);
        }
    }
}
