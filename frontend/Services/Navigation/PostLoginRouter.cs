using System;
using frontend.State;
using frontend.ViewModels.Admin;
using frontend.ViewModels.Workflow;

namespace frontend.Services.Navigation;

/// <summary>
/// 기본 <see cref="IPostLoginRouter"/> 구현.
///
/// 매핑 규칙
///  • CanAccessAdminDashboard 권한 보유   → <see cref="AdminDashboardViewModel"/>
///  • CanAccessManagerDashboard 권한 보유 → <see cref="ManagerDashboardViewModel"/>
///  • 그 외(엔지니어/미식별)               → <see cref="HomeViewModel"/> (도면 목록 대시보드)
///
/// 새 진입 화면이 생기면 본 클래스의 매핑만 수정하면
/// LoginViewModel / MainViewModel / UserMenuContext.GoHome 세 곳이 자동으로 영향을 받는다.
/// </summary>
public sealed class PostLoginRouter : IPostLoginRouter
{
    public Type ResolveEntry(UserPermissions permissions)
    {
        ArgumentNullException.ThrowIfNull(permissions);

        if (permissions.CanAccessAdminDashboard)
        {
            return typeof(AdminDashboardViewModel);
        }

        if (permissions.CanAccessManagerDashboard)
        {
            return typeof(ManagerDashboardViewModel);
        }

        return typeof(HomeViewModel);
    }
}
