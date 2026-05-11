namespace frontend.Services.Api;

/// <summary>
/// API 응답이 인증/인가 실패(401/403) 일 때 ApiClient 가 호출하는 콜백.
/// 호출 시점은 ApiException 을 던지기 직전이며, 구현체는 UI 스레드 마샬링과
/// 세션/네비게이션 정리를 책임진다. ApiException 자체는 그대로 호출자에게 전파된다.
/// </summary>
public interface IApiAuthEventSink
{
    /// <summary>HTTP 401 응답이 도착했을 때 호출. 보통 토큰/세션을 정리하고 Login 으로 이동.</summary>
    void OnUnauthorized(string requestPath);

    /// <summary>HTTP 403 응답이 도착했을 때 호출. 보통 사용자에게 권한 부족 안내만 노출하고 자동 우회는 하지 않는다.</summary>
    void OnForbidden(string requestPath);
}
