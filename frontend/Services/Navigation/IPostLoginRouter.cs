using System;
using frontend.State;

namespace frontend.Services.Navigation;

/// <summary>
/// 로그인 직후/앱 부팅 시/상단 로고 클릭 시 사용자가 진입할 ViewModel 타입을 결정하는 정책 객체.
/// "역할 → 진입 화면" 매핑을 본 인터페이스 한 곳에 모아, 분기 if/else 가 여러 호출처에 흩어지지 않도록 한다.
/// </summary>
public interface IPostLoginRouter
{
    /// <summary>
    /// 주어진 권한 매트릭스에 대해 진입할 ViewModel 타입을 반환한다.
    /// 호출자는 결과 Type 을 <see cref="INavigationService.NavigateTo(Type, bool)"/> 로 그대로 넘긴다.
    /// </summary>
    Type ResolveEntry(UserPermissions permissions);
}
