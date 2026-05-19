using System;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Admin;

/// <summary>
/// 관리자(ADMIN) 사용자가 로그인 직후 진입하는 대시보드.
/// 본 대시보드는 도면 목록 대신 두 개의 관리자 화면을 탭으로 묶어 제공한다.
///  • 회원가입 승인 (<see cref="UserApprovalViewModel"/>)
///  • 구성원 관리 (<see cref="MemberManagementViewModel"/>)
/// 각 자식 ViewModel 은 본 대시보드에 임베드된 상태(<c>IsEmbedded = true</c>) 로 주입되어
/// 자체 AppHeaderView 를 숨기고, 본 화면 상단의 공통 헤더/탭 strip 만 노출된다.
/// </summary>
public sealed class AdminDashboardViewModel : ViewModelBase
{
    private AdminDashboardTab _selectedTab;

    public AdminDashboardViewModel(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService,
        UserApprovalViewModel userApprovalViewModel,
        MemberManagementViewModel memberManagementViewModel)
        : base(session)
    {
        ArgumentNullException.ThrowIfNull(navigationService);
        ArgumentNullException.ThrowIfNull(authTokenProvider);
        UserApproval = userApprovalViewModel ?? throw new ArgumentNullException(nameof(userApprovalViewModel));
        MemberManagement = memberManagementViewModel ?? throw new ArgumentNullException(nameof(memberManagementViewModel));

        // 자식 VM 은 isEmbedded: true 로 생성되어 주입되는 것이 본 컨테이너의 계약이다.
        // 잘못된 인스턴스가 주입되어 부모 헤더/탭과 시각적으로 겹치는 일을 방지하기 위해 디버그 단계에서 검증한다.
        System.Diagnostics.Debug.Assert(UserApproval.IsEmbedded,
            "AdminDashboardViewModel 는 임베드 모드(IsEmbedded=true) 의 UserApprovalViewModel 을 받아야 합니다.");
        System.Diagnostics.Debug.Assert(MemberManagement.IsEmbedded,
            "AdminDashboardViewModel 는 임베드 모드(IsEmbedded=true) 의 MemberManagementViewModel 을 받아야 합니다.");

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        SelectUserApprovalTabCommand = new RelayCommand(() => SelectedTab = AdminDashboardTab.UserApproval);
        SelectMemberManagementTabCommand = new RelayCommand(() => SelectedTab = AdminDashboardTab.MemberManagement);

        // 회원가입 승인이 완료되면 구성원 관리 탭의 인원 카운트를 즉시 갱신한다.
        // UserApprovalViewModel 이 먼저 해제되는 일은 없으나, 혹시 모를 이중 구독 방지를 위해
        // DisposeCore 에서 반드시 구독을 해제한다.
        UserApproval.UserApproved += OnUserApproved;

        _selectedTab = AdminDashboardTab.UserApproval;
    }

    private void OnUserApproved()
    {
        _ = MemberManagement.RequestRefreshCountsAsync();
    }

    /// <summary>상단 공통 헤더에 바인딩되는 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

    /// <summary>회원가입 승인 탭의 자식 ViewModel.</summary>
    public UserApprovalViewModel UserApproval { get; }

    /// <summary>구성원 관리 탭의 자식 ViewModel.</summary>
    public MemberManagementViewModel MemberManagement { get; }

    /// <summary>
    /// 현재 선택된 탭. 변경 시 <see cref="CurrentTabViewModel"/> / 탭 active 상태 플래그가 함께 갱신된다.
    /// </summary>
    public AdminDashboardTab SelectedTab
    {
        get => _selectedTab;
        set
        {
            if (SetProperty(ref _selectedTab, value))
            {
                OnPropertyChanged(nameof(CurrentTabViewModel));
                OnPropertyChanged(nameof(IsUserApprovalTabActive));
                OnPropertyChanged(nameof(IsMemberManagementTabActive));
            }
        }
    }

    /// <summary>현재 탭에 해당하는 자식 ViewModel. XAML 의 ContentControl.Content 가 이 값을 바인딩한다.</summary>
    public ViewModelBase CurrentTabViewModel =>
        SelectedTab switch
        {
            AdminDashboardTab.MemberManagement => MemberManagement,
            _ => UserApproval,
        };

    public bool IsUserApprovalTabActive => SelectedTab == AdminDashboardTab.UserApproval;

    public bool IsMemberManagementTabActive => SelectedTab == AdminDashboardTab.MemberManagement;

    public ICommand SelectUserApprovalTabCommand { get; }

    public ICommand SelectMemberManagementTabCommand { get; }

    protected override void DisposeCore()
    {
        // 이벤트 구독 해제 — 자식 VM dispose 전에 먼저 끊는다.
        UserApproval.UserApproved -= OnUserApproved;
        // 자식 VM 도 함께 정리하여 AppSession.PropertyChanged 구독을 해제한다.
        UserApproval.Dispose();
        MemberManagement.Dispose();
        base.DisposeCore();
    }
}

/// <summary>관리자 대시보드의 탭 식별자.</summary>
public enum AdminDashboardTab
{
    UserApproval,
    MemberManagement,
}
