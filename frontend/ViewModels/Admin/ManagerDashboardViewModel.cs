using System;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Shell;
using frontend.ViewModels.Workflow;

namespace frontend.ViewModels.Admin;

/// <summary>
/// MANAGER 사용자가 로그인 직후 진입하는 대시보드.
/// 두 개의 탭으로 구성된다:
///  • 도면 목록   (<see cref="HomeViewModel"/>)
///  • 도면권한-공유관리 (<see cref="DrawingShareApprovalViewModel"/>)
/// 각 자식 ViewModel 은 임베드 모드(IsEmbedded = true) 로 주입되어
/// 자체 AppHeaderView 를 숨기고, 본 화면 상단의 공통 헤더/탭 strip 만 노출된다.
/// </summary>
public sealed class ManagerDashboardViewModel : ViewModelBase
{
    private ManagerDashboardTab _selectedTab;

    public ManagerDashboardViewModel(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService,
        HomeViewModel homeViewModel,
        DrawingShareApprovalViewModel drawingShareApprovalViewModel)
        : base(session)
    {
        ArgumentNullException.ThrowIfNull(navigationService);
        ArgumentNullException.ThrowIfNull(authTokenProvider);
        Home = homeViewModel ?? throw new ArgumentNullException(nameof(homeViewModel));
        DrawingShareApproval = drawingShareApprovalViewModel ?? throw new ArgumentNullException(nameof(drawingShareApprovalViewModel));

        // 자식 VM 은 isEmbedded: true 로 생성되어 주입되는 것이 본 컨테이너의 계약이다.
        System.Diagnostics.Debug.Assert(Home.IsEmbedded,
            "ManagerDashboardViewModel 는 임베드 모드(IsEmbedded=true) 의 HomeViewModel 을 받아야 합니다.");
        System.Diagnostics.Debug.Assert(DrawingShareApproval.IsEmbedded,
            "ManagerDashboardViewModel 는 임베드 모드(IsEmbedded=true) 의 DrawingShareApprovalViewModel 을 받아야 합니다.");

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        SelectDrawingListTabCommand = new RelayCommand(() => SelectedTab = ManagerDashboardTab.DrawingList);
        SelectShareApprovalTabCommand = new RelayCommand(() => SelectedTab = ManagerDashboardTab.ShareApproval);

        _selectedTab = ManagerDashboardTab.DrawingList;
    }

    /// <summary>상단 공통 헤더에 바인딩되는 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

    /// <summary>도면 목록 탭의 자식 ViewModel.</summary>
    public HomeViewModel Home { get; }

    /// <summary>도면권한-공유관리 탭의 자식 ViewModel.</summary>
    public DrawingShareApprovalViewModel DrawingShareApproval { get; }

    /// <summary>
    /// 현재 선택된 탭. 변경 시 <see cref="CurrentTabViewModel"/> / 탭 active 상태 플래그가 함께 갱신된다.
    /// </summary>
    public ManagerDashboardTab SelectedTab
    {
        get => _selectedTab;
        set
        {
            if (SetProperty(ref _selectedTab, value))
            {
                OnPropertyChanged(nameof(CurrentTabViewModel));
                OnPropertyChanged(nameof(IsDrawingListTabActive));
                OnPropertyChanged(nameof(IsShareApprovalTabActive));
            }
        }
    }

    /// <summary>현재 탭에 해당하는 자식 ViewModel. XAML 의 ContentControl.Content 가 이 값을 바인딩한다.</summary>
    public ViewModelBase CurrentTabViewModel =>
        SelectedTab switch
        {
            ManagerDashboardTab.ShareApproval => DrawingShareApproval,
            _ => Home,
        };

    public bool IsDrawingListTabActive => SelectedTab == ManagerDashboardTab.DrawingList;

    public bool IsShareApprovalTabActive => SelectedTab == ManagerDashboardTab.ShareApproval;

    public ICommand SelectDrawingListTabCommand { get; }

    public ICommand SelectShareApprovalTabCommand { get; }

    protected override void DisposeCore()
    {
        Home.Dispose();
        DrawingShareApproval.Dispose();
        base.DisposeCore();
    }
}

/// <summary>매니저 대시보드의 탭 식별자.</summary>
public enum ManagerDashboardTab
{
    DrawingList,
    ShareApproval,
}
