using System.Windows.Controls;

namespace frontend.Views.Shell;

/// <summary>
/// 모든 인증된 화면에서 공유하는 상단 헤더(로고 + 사용자 메뉴) UserControl.
/// DataContext 로 <see cref="frontend.ViewModels.Shell.UserMenuContext"/> 를 받아 사용한다.
/// 좌측 로고 클릭은 UserMenuContext.GoHomeCommand 로 대시보드 진입.
/// </summary>
public partial class AppHeaderView : UserControl
{
    public AppHeaderView()
    {
        InitializeComponent();
    }
}
