using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Collections.Specialized;
using System.ComponentModel;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using frontend.Core;
using frontend.Services.Api;
using frontend.Services.Api.Dtos;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Admin;

/// <summary>
/// 관리자 - 구성원 관리 화면 ViewModel.
/// 좌측: 부서 목록(+ 전체 사용자 항목). 부서 추가/삭제 액션 포함.
/// 우측: 선택된 부서의 구성원 목록(권한/상태 필터, 상단 전역 검색 박스 적용).
/// 관련 티켓: S14P31S306-344, S14P31S306-346.
/// 사용자 초대/편집/제거 및 부서 이름 변경 등 일부 액션은 백엔드 명세 확정 후 본 VM 의
/// Placeholder 메서드 본문을 실제 API 호출로 교체한다.
/// </summary>
public sealed class MemberManagementViewModel : ViewModelBase
{
    private static readonly TimeSpan ApiTimeout = TimeSpan.FromSeconds(20);

    private readonly INavigationService _navigationService;
    private readonly AdminUserApiService _adminUserApiService;
    private readonly AuthApiService _authApiService;
    private readonly DepartmentApiService _departmentApiService;
    private readonly AsyncRelayCommand _saveDepartmentPolicyCommand;

    private DepartmentNodeViewModel? _selectedDepartmentNode;
    private RoleFilterOption _selectedRoleFilter;
    private StatusFilterOption _selectedStatusFilter;
    private SearchFieldOption _selectedSearchField = null!;
    private string _globalSearchText = string.Empty;
    private string _newDepartmentName = string.Empty;
    private string _newDepartmentParentId = string.Empty;
    private bool _isEditingDepartments;
    private bool _isAddingDepartment;
    private bool _isConfirmingDelete;
    private bool _isLoadingDepartments;
    private bool _isLoadingMembers;
    private bool _isLoadingDepartmentPolicy;
    private bool _isSavingDepartmentPolicy;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;
    private CancellationTokenSource? _membersReloadCts;
    private CancellationTokenSource? _policyLoadCts;
    private DepartmentNodeViewModel? _renamingNode;
    private MemberItemViewModel? _editingMember;
    private MemberItemViewModel? _removingMember;
    private string _loadedPolicyDepartmentId = string.Empty;
    private int? _loadedDefaultGrantDurationDays;
    private int? _loadedMaxGrantDurationDays;
    private bool _policyAutoApproveIntraTeam;
    private bool _policyAutoApproveCrossTeam;
    private string _policyDefaultGrantDurationDaysText = string.Empty;
    private string _policyMaxGrantDurationDaysText = string.Empty;
    private string _departmentPolicyStatusMessage = string.Empty;
    private string _departmentPolicyErrorMessage = string.Empty;
    private DateTimeOffset? _departmentPolicyUpdatedAt;
    // 관리자 권한 부여 확인 모달 상태 (저장 시 newRole==ADMIN 일 때만 활성).
    private MemberItemViewModel? _promotingMember;
    private string? _pendingEditDeptId;
    private string? _pendingEditRole;

    public MemberManagementViewModel(
        AppSession session,
        INavigationService navigationService,
        AdminUserApiService adminUserApiService,
        AuthApiService authApiService,
        DepartmentApiService departmentApiService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService,
        bool isEmbedded = false)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _adminUserApiService = adminUserApiService ?? throw new ArgumentNullException(nameof(adminUserApiService));
        _authApiService = authApiService ?? throw new ArgumentNullException(nameof(authApiService));
        _departmentApiService = departmentApiService ?? throw new ArgumentNullException(nameof(departmentApiService));

        IsEmbedded = isEmbedded;
        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        DepartmentNodes = new ObservableCollection<DepartmentNodeViewModel>();
        Members = new ObservableCollection<MemberItemViewModel>();
        DepartmentNodes.CollectionChanged += OnDepartmentsCollectionChanged;

        // 권한/상태 필터 옵션은 향후 화면 재도입 시 재사용을 위해 보존한다.
        // 이번 스프린트에서는 화면에서 분리하여 권한은 '모든 권한'(=null), 상태는 항상 ACTIVE 로 고정.
        // 구성원 관리 화면 의미상 '구성원'은 활성 사용자만을 가리키므로 PENDING/REJECTED/DELETED 는
        // 이 목록에서 노출되어선 안 된다(승인 대기 사용자는 회원가입 승인 화면이 별도로 다룬다).
        RoleOptions = new ObservableCollection<RoleFilterOption>
        {
            new(null, "모든 권한"),
            new("ADMIN", "관리자"),
            new("MANAGER", "부서장"),
            new("ENGINEER", "엔지니어"),
        };
        StatusOptions = new ObservableCollection<StatusFilterOption>
        {
            new("ACTIVE",   "활성"),
            new(null,       "전체 상태"),
            new("PENDING",  "대기"),
            new("REJECTED", "거절"),
            new("DELETED",  "삭제됨"),
        };
        _selectedRoleFilter = RoleOptions[0];     // null = 필터 미적용
        _selectedStatusFilter = StatusOptions[0]; // ACTIVE 고정

        // 검색 필드 옵션. "전체" 는 클라이언트 추가 필터링 없이 백엔드 q 결과를 그대로 노출하고,
        // 그 외(이름/이메일/부서) 는 백엔드가 돌려준 결과를 해당 필드로 한 번 더 좁힌다.
        SearchFieldOptions = new ObservableCollection<SearchFieldOption>
        {
            new(SearchField.All, "전체"),
            new(SearchField.Name, "이름"),
            new(SearchField.Email, "이메일"),
            new(SearchField.Department, "부서"),
        };
        _selectedSearchField = SearchFieldOptions[0];

        ToggleEditDepartmentsCommand = new RelayCommand(ToggleEditDepartments, () => !IsBusy);

        StartAddDepartmentCommand = new RelayCommand(StartAddDepartment, () => IsEditingDepartments && !IsAddingDepartment && !IsBusy);
        ConfirmAddDepartmentCommand = new AsyncRelayCommand(ConfirmAddDepartmentAsync, CanConfirmAddDepartment);
        CancelAddDepartmentCommand = new RelayCommand(CancelAddDepartment);

        StartDeleteDepartmentCommand = new RelayCommand(StartDeleteDepartment, CanDeleteCheckedDepartments);
        ConfirmDeleteDepartmentCommand = new AsyncRelayCommand(ConfirmDeleteDepartmentAsync, CanDeleteCheckedDepartments);
        CancelDeleteDepartmentCommand = new RelayCommand(CancelDeleteDepartment);

        SelectAllUsersCommand = new RelayCommand(() => SelectedDepartmentNode = AllUsersNode);
        ClearGlobalSearchCommand = new RelayCommand(() => GlobalSearchText = string.Empty);

        StartRenameDepartmentCommand = new RelayCommand<DepartmentNodeViewModel>(StartRenameDepartment);
        ConfirmRenameDepartmentCommand = new AsyncRelayCommand(ConfirmRenameDepartmentAsync, CanConfirmRenameDepartment);
        CancelRenameDepartmentCommand = new RelayCommand(CancelRenameDepartment);

        // 멤버 인라인 편집 / 제거 확인 플로우.
        DepartmentEditOptions = new ObservableCollection<DepartmentNodeViewModel>();
        DepartmentParentOptions = new ObservableCollection<DepartmentParentOption>();
        // 권한 콤보 옵션:
        //  • DB user_role enum 은 ADMIN / MANAGER / ENGINEER 세 가지지만,
        //  • 운영 정책상 ADMIN 권한은 불변이며 이 화면에서 부여/회수하지 않는다.
        //  • 따라서 콤보에는 매니저/엔지니어만 노출하여 두 권한 사이의 스왑만 허용한다.
        //    (관리자 행에서는 CanEditRole=false 로 콤보 자체가 보이지 않도록 처리.)
        RoleEditOptions = new ObservableCollection<RoleEditOption>
        {
            new("ENGINEER", "엔지니어"),
            new("MANAGER",  "부서장"),
        };

        InviteUserCommand = new RelayCommand(InviteUser);
        StartEditMemberCommand = new RelayCommand<MemberItemViewModel>(StartEditMember);
        ConfirmEditMemberCommand = new AsyncRelayCommand(ConfirmEditMemberAsync, CanConfirmEditMember);
        CancelEditMemberCommand = new RelayCommand(CancelEditMember);
        StartRemoveMemberCommand = new RelayCommand<MemberItemViewModel>(StartRemoveMember);
        ConfirmRemoveMemberCommand = new AsyncRelayCommand(ConfirmRemoveMemberAsync, CanConfirmRemoveMember);
        CancelRemoveMemberCommand = new RelayCommand(CancelRemoveMember);
        ConfirmAdminPromotionCommand = new AsyncRelayCommand(ConfirmAdminPromotionAsync, () => !IsSubmitting && _promotingMember is not null);
        CancelAdminPromotionCommand = new RelayCommand(CancelAdminPromotion);
        _saveDepartmentPolicyCommand = new AsyncRelayCommand(SaveDepartmentPolicyAsync, CanSaveDepartmentPolicy);
        SaveDepartmentPolicyCommand = _saveDepartmentPolicyCommand;

        // 부서 콜렉션 변경 시 편집용 부서 옵션도 동기화(합성 항목 제외).
        DepartmentNodes.CollectionChanged += (_, __) =>
        {
            RefreshDepartmentEditOptions();
            RefreshDepartmentParentOptions();
        };

        AllUsersNode = DepartmentNodeViewModel.CreateAllUsers();
        DepartmentNodes.Add(AllUsersNode);
        SelectedDepartmentNode = AllUsersNode;

        _ = LoadDepartmentsAsync();
    }

    /// <summary>상단 헤더 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

    /// <summary>
    /// 본 화면이 다른 화면(예: AdminDashboardView) 안에 탭으로 임베드되었는지 여부.
    /// 생성 시점에 한 번 확정되며 이후 변하지 않는다.
    /// true 이면 자체 AppHeaderView 와 화면 타이틀을 숨겨 부모 화면의 헤더/탭 strip 과 시각적으로 겹치지 않게 한다.
    /// 기본값은 false(단독 화면) 이므로 기존 진입 경로의 동작은 변하지 않는다.
    /// </summary>
    public bool IsEmbedded { get; }

    /// <summary>자체 헤더/타이틀을 화면에 노출할지 여부. XAML 바인딩 편의용(IsEmbedded 의 반대값).</summary>
    public bool ShowOwnChrome => !IsEmbedded;

    /// <summary>좌측 패널의 부서 목록(0번 인덱스는 항상 "전체 사용자" 합성 항목).</summary>
    public ObservableCollection<DepartmentNodeViewModel> DepartmentNodes { get; }

    /// <summary>좌측 패널 합성 항목: "전체 사용자". 부서 카운트와 분리하여 노출.</summary>
    public DepartmentNodeViewModel AllUsersNode { get; }

    /// <summary>우측 패널 멤버 목록.</summary>
    public ObservableCollection<MemberItemViewModel> Members { get; }

    /// <summary>권한 필터 콤보박스 옵션.</summary>
    public ObservableCollection<RoleFilterOption> RoleOptions { get; }

    /// <summary>상태 필터 콤보박스 옵션.</summary>
    public ObservableCollection<StatusFilterOption> StatusOptions { get; }

    public DepartmentNodeViewModel? SelectedDepartmentNode
    {
        get => _selectedDepartmentNode;
        set
        {
            if (SetProperty(ref _selectedDepartmentNode, value))
            {
                CancelDeleteDepartment();
                OnPropertyChanged(nameof(IsAllUsersSelected));
                OnPropertyChanged(nameof(SelectedDepartmentName));
                OnPropertyChanged(nameof(SelectedDepartmentMemberCount));
                OnPropertyChanged(nameof(CanShowDeleteDepartment));
                OnPropertyChanged(nameof(IsDepartmentPolicyEditorVisible));
                OnPropertyChanged(nameof(IsDepartmentPolicyGuideVisible));
                RaiseCommandCanExecute();
                _ = ReloadMembersAsync();
                _ = LoadSelectedDepartmentPolicyAsync();
            }
        }
    }

    public bool IsAllUsersSelected => SelectedDepartmentNode?.IsAllUsers == true;

    /// <summary>우측 패널 상단의 부서명 라벨에 노출되는 표시값.</summary>
    public string SelectedDepartmentName =>
        SelectedDepartmentNode?.Name ?? string.Empty;

    /// <summary>우측 패널 우상단 "인원 N명".</summary>
    public int SelectedDepartmentMemberCount =>
        SelectedDepartmentNode?.MemberCount ?? Members.Count;

    /// <summary>합성 항목(전체 사용자) 선택 시 부서 삭제 버튼은 숨긴다.</summary>
    public bool CanShowDeleteDepartment =>
        SelectedDepartmentNode is { IsAllUsers: false };

    /// <summary>좌측 패널의 "부서 (N)" 카운트. 합성 항목은 제외한 실제 부서 수.</summary>
    public int DepartmentCount
    {
        get
        {
            int count = 0;
            foreach (DepartmentNodeViewModel node in DepartmentNodes)
            {
                if (!node.IsAllUsers) { count++; }
            }
            return count;
        }
    }

    public RoleFilterOption SelectedRoleFilter
    {
        get => _selectedRoleFilter;
        set
        {
            if (SetProperty(ref _selectedRoleFilter, value))
            {
                _ = ReloadMembersAsync();
            }
        }
    }

    public StatusFilterOption SelectedStatusFilter
    {
        get => _selectedStatusFilter;
        set
        {
            if (SetProperty(ref _selectedStatusFilter, value))
            {
                _ = ReloadMembersAsync();
            }
        }
    }

    /// <summary>상단 전역 검색 박스에 입력된 텍스트(이름·이메일·부서 부분일치).</summary>
    public string GlobalSearchText
    {
        get => _globalSearchText;
        set
        {
            string normalized = value ?? string.Empty;
            if (SetProperty(ref _globalSearchText, normalized))
            {
                OnPropertyChanged(nameof(HasGlobalSearchText));
                _ = ReloadMembersAsync();
            }
        }
    }

    public bool HasGlobalSearchText => !string.IsNullOrWhiteSpace(_globalSearchText);

    /// <summary>검색 박스 좌측 드롭다운 옵션(전체/이름/이메일/부서).</summary>
    public ObservableCollection<SearchFieldOption> SearchFieldOptions { get; private set; } = null!;

    /// <summary>
    /// 현재 선택된 검색 필드. "전체" 외 값을 고르면 백엔드 결과를 클라이언트에서 해당 필드로 한 번 더 좁힌다.
    /// </summary>
    public SearchFieldOption SelectedSearchField
    {
        get => _selectedSearchField;
        set
        {
            // ComboBox 가 선택을 비울 일은 없지만 방어적으로 null 가드.
            SearchFieldOption normalized = value ?? SearchFieldOptions[0];
            if (SetProperty(ref _selectedSearchField, normalized))
            {
                _ = ReloadMembersAsync();
            }
        }
    }

    /// <summary>
    /// 좌측 '부서 편집' 모드 여부.
    /// true 이면 '+ 새 부서' 와 '부서 삭제' 버튼이 노출되고, '편집 완료' 버튼으로 빠져나온다.
    /// 모드를 빠져나갈 때 인라인 입력/삭제 확인 상태도 함께 정리한다.
    /// </summary>
    public bool IsEditingDepartments
    {
        get => _isEditingDepartments;
        private set
        {
            if (SetProperty(ref _isEditingDepartments, value))
            {
                OnPropertyChanged(nameof(EditDepartmentsButtonLabel));
                RaiseCommandCanExecute();
            }
        }
    }

    /// <summary>토글 버튼에 노출할 라벨. true → '편집 완료', false → '부서 편집'.</summary>
    public string EditDepartmentsButtonLabel =>
        IsEditingDepartments ? "편집 완료" : "부서 편집";

    /// <summary>좌측 패널의 부서 추가 인라인 입력 노출 여부.</summary>
    public bool IsAddingDepartment
    {
        get => _isAddingDepartment;
        private set
        {
            if (SetProperty(ref _isAddingDepartment, value))
            {
                RaiseCommandCanExecute();
            }
        }
    }

    /// <summary>부서 추가 인라인 입력의 이름 텍스트.</summary>
    public string NewDepartmentName
    {
        get => _newDepartmentName;
        set
        {
            if (SetProperty(ref _newDepartmentName, value ?? string.Empty))
            {
                RaiseCommandCanExecute();
            }
        }
    }

    /// <summary>새 부서 생성 시 선택한 상위 부서 ID. 빈 값이면 루트 부서로 생성한다.</summary>
    public string NewDepartmentParentId
    {
        get => _newDepartmentParentId;
        set
        {
            if (SetProperty(ref _newDepartmentParentId, value ?? string.Empty))
            {
                RaiseCommandCanExecute();
            }
        }
    }

    /// <summary>부서 삭제 확인 오버레이 노출 여부.</summary>
    public bool IsConfirmingDelete
    {
        get => _isConfirmingDelete;
        private set
        {
            if (SetProperty(ref _isConfirmingDelete, value))
            {
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsLoadingDepartments
    {
        get => _isLoadingDepartments;
        private set
        {
            if (SetProperty(ref _isLoadingDepartments, value))
            {
                OnPropertyChanged(nameof(IsBusy));
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsLoadingMembers
    {
        get => _isLoadingMembers;
        private set
        {
            if (SetProperty(ref _isLoadingMembers, value))
            {
                OnPropertyChanged(nameof(IsBusy));
                OnPropertyChanged(nameof(IsMembersEmpty));
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsSubmitting
    {
        get => _isSubmitting;
        private set
        {
            if (SetProperty(ref _isSubmitting, value))
            {
                OnPropertyChanged(nameof(IsBusy));
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsBusy =>
        IsLoadingDepartments
        || IsLoadingMembers
        || IsLoadingDepartmentPolicy
        || IsSavingDepartmentPolicy
        || IsSubmitting;

    /// <summary>로딩이 끝났는데 결과가 0건일 때 빈 상태 안내를 표시.</summary>
    public bool IsMembersEmpty => !IsLoadingMembers && Members.Count == 0;

    public string ErrorMessage
    {
        get => _errorMessage;
        private set
        {
            if (SetProperty(ref _errorMessage, value))
            {
                OnPropertyChanged(nameof(HasError));
            }
        }
    }

    public bool HasError => !string.IsNullOrWhiteSpace(_errorMessage);

    public bool IsLoadingDepartmentPolicy
    {
        get => _isLoadingDepartmentPolicy;
        private set
        {
            if (SetProperty(ref _isLoadingDepartmentPolicy, value))
            {
                OnPropertyChanged(nameof(IsBusy));
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsSavingDepartmentPolicy
    {
        get => _isSavingDepartmentPolicy;
        private set
        {
            if (SetProperty(ref _isSavingDepartmentPolicy, value))
            {
                OnPropertyChanged(nameof(IsBusy));
                RaiseCommandCanExecute();
            }
        }
    }

    public bool PolicyAutoApproveIntraTeam
    {
        get => _policyAutoApproveIntraTeam;
        set
        {
            if (SetProperty(ref _policyAutoApproveIntraTeam, value))
            {
                _saveDepartmentPolicyCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public bool PolicyAutoApproveCrossTeam
    {
        get => _policyAutoApproveCrossTeam;
        set
        {
            if (SetProperty(ref _policyAutoApproveCrossTeam, value))
            {
                _saveDepartmentPolicyCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string PolicyDefaultGrantDurationDaysText
    {
        get => _policyDefaultGrantDurationDaysText;
        set
        {
            if (SetProperty(ref _policyDefaultGrantDurationDaysText, value ?? string.Empty))
            {
                _saveDepartmentPolicyCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string PolicyMaxGrantDurationDaysText
    {
        get => _policyMaxGrantDurationDaysText;
        set
        {
            if (SetProperty(ref _policyMaxGrantDurationDaysText, value ?? string.Empty))
            {
                _saveDepartmentPolicyCommand.RaiseCanExecuteChanged();
            }
        }
    }

    public string DepartmentPolicyStatusMessage
    {
        get => _departmentPolicyStatusMessage;
        private set
        {
            if (SetProperty(ref _departmentPolicyStatusMessage, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(HasDepartmentPolicyStatusMessage));
            }
        }
    }

    public bool HasDepartmentPolicyStatusMessage => !string.IsNullOrWhiteSpace(DepartmentPolicyStatusMessage);

    public string DepartmentPolicyErrorMessage
    {
        get => _departmentPolicyErrorMessage;
        private set
        {
            if (SetProperty(ref _departmentPolicyErrorMessage, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(HasDepartmentPolicyErrorMessage));
            }
        }
    }

    public bool HasDepartmentPolicyErrorMessage => !string.IsNullOrWhiteSpace(DepartmentPolicyErrorMessage);

    public bool IsDepartmentPolicyEditorVisible =>
        SelectedDepartmentNode is { IsAllUsers: false }
        && !string.IsNullOrWhiteSpace(SelectedDepartmentNode.Id);

    public bool IsDepartmentPolicyGuideVisible => !IsDepartmentPolicyEditorVisible;

    public string DepartmentPolicyUpdatedAtLabel =>
        _departmentPolicyUpdatedAt.HasValue
            ? _departmentPolicyUpdatedAt.Value.LocalDateTime.ToString("yyyy-MM-dd HH:mm")
            : "저장 이력 없음";

    // ---------------- Commands ----------------

    public ICommand ToggleEditDepartmentsCommand { get; }

    public ICommand StartAddDepartmentCommand { get; }
    public ICommand ConfirmAddDepartmentCommand { get; }
    public ICommand CancelAddDepartmentCommand { get; }

    public ICommand StartDeleteDepartmentCommand { get; }
    public ICommand ConfirmDeleteDepartmentCommand { get; }
    public ICommand CancelDeleteDepartmentCommand { get; }

    /// <summary>부서 행의 '✎ 이름' 버튼이 호출. 파라미터로 대상 노드를 받는다.</summary>
    public ICommand StartRenameDepartmentCommand { get; }

    /// <summary>인라인 편집 영역의 '확인' 버튼. 현재 _renamingNode 에 대해 동작.</summary>
    public ICommand ConfirmRenameDepartmentCommand { get; }

    /// <summary>인라인 편집 영역의 '취소' 버튼. 작업 텍스트와 노드 상태를 원복.</summary>
    public ICommand CancelRenameDepartmentCommand { get; }

    public ICommand SelectAllUsersCommand { get; }
    public ICommand ClearGlobalSearchCommand { get; }

    public ICommand InviteUserCommand { get; }

    /// <summary>행의 '편집' 클릭 → 인라인 편집 모드 진입.</summary>
    public ICommand StartEditMemberCommand { get; }

    /// <summary>인라인 편집의 '저장' 버튼.</summary>
    public ICommand ConfirmEditMemberCommand { get; }

    /// <summary>인라인 편집의 '취소' 버튼.</summary>
    public ICommand CancelEditMemberCommand { get; }

    /// <summary>행의 '제거' 클릭 → 확인 다이얼로그 노출.</summary>
    public ICommand StartRemoveMemberCommand { get; }

    /// <summary>제거 확인 다이얼로그의 '확인' 버튼.</summary>
    public ICommand ConfirmRemoveMemberCommand { get; }

    /// <summary>제거 확인 다이얼로그의 '취소' 버튼.</summary>
    public ICommand CancelRemoveMemberCommand { get; }

    /// <summary>행 인라인 편집의 부서 콤보 옵션(합성 항목 '전체 사용자' 제외).</summary>
    public ObservableCollection<DepartmentNodeViewModel> DepartmentEditOptions { get; }

    /// <summary>새 부서 생성 시 선택할 상위 부서 옵션. 첫 항목은 루트 부서이다.</summary>
    public ObservableCollection<DepartmentParentOption> DepartmentParentOptions { get; }

    /// <summary>행 인라인 편집의 권한 콤보 옵션.</summary>
    public ObservableCollection<RoleEditOption> RoleEditOptions { get; }

    /// <summary>제거 확인 다이얼로그가 노출돼야 하는지 여부.</summary>
    public bool IsConfirmingRemoveMember => _removingMember is not null;

    /// <summary>제거 확인 다이얼로그가 가리키는 사용자(이름 표시용).</summary>
    public MemberItemViewModel? RemovingMember => _removingMember;

    /// <summary>관리자 권한 부여 확인 모달 노출 여부.</summary>
    public bool IsConfirmingAdminPromotion => _promotingMember is not null;

    /// <summary>관리자 권한 부여 대상 사용자(이름 표시용).</summary>
    public MemberItemViewModel? PromotingMember => _promotingMember;

    /// <summary>관리자 권한 부여 확인 모달의 '확인' 버튼.</summary>
    public ICommand ConfirmAdminPromotionCommand { get; }

    /// <summary>관리자 권한 부여 확인 모달의 '취소' 버튼.</summary>
    public ICommand CancelAdminPromotionCommand { get; }

    public ICommand SaveDepartmentPolicyCommand { get; }

    // ---------------- Loading ----------------

    /// <summary>
    /// 외부(예: AdminDashboardViewModel)에서 카운트 갱신을 요청할 때 사용하는 진입점.
    /// 회원가입 승인 이벤트를 받아 좌측 부서 인원 수와 전체 사용자 수를 최신화한다.
    /// </summary>
    public Task RequestRefreshCountsAsync() => RefreshDepartmentMemberCountsAsync();

    private async Task LoadDepartmentsAsync()
    {
        IsLoadingDepartments = true;
        ErrorMessage = string.Empty;
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            IReadOnlyList<DepartmentTreeNodeDto> tree =
                await _departmentApiService.GetDepartmentTreeAsync(cts.Token);

            DispatchToUi(() =>
            {
                // 합성 항목(전체 사용자)은 유지하고 실제 부서만 갈아끼운다.
                for (int i = DepartmentNodes.Count - 1; i >= 0; i--)
                {
                    if (!DepartmentNodes[i].IsAllUsers)
                    {
                        DepartmentNodes.RemoveAt(i);
                    }
                }

                foreach (DepartmentNodeViewModel node in BuildDepartmentNodesFromTree(tree))
                {
                    DepartmentNodes.Add(node);
                }
            });

            // 인원 수는 멤버 목록 로드 결과와 동기화. 첫 진입에서는 전체 사용자 목록을 한 번 불러와
            // 부서별 카운트를 채우고, 좌측 카운트는 로컬 집계를 우선 사용한다(서버가 dept별 count 를
            // 별도로 주지 않는 경우의 fallback).
            await RefreshDepartmentMemberCountsAsync();
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() => ErrorMessage = MapDepartmentLoadError(apiEx));
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "부서 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsLoadingDepartments = false);
        }

        // 부서 로딩 완료 후 첫 멤버 로드.
        await ReloadMembersAsync();
    }

    private async Task LoadSelectedDepartmentPolicyAsync()
    {
        _policyLoadCts?.Cancel();
        _policyLoadCts?.Dispose();
        _policyLoadCts = null;

        string? departmentId = SelectedDepartmentNode is { IsAllUsers: false }
            ? SelectedDepartmentNode.Id
            : null;

        if (string.IsNullOrWhiteSpace(departmentId))
        {
            ResetDepartmentPolicyState();
            return;
        }

        string requestedDepartmentId = departmentId.Trim();
        CancellationTokenSource cts = new(ApiTimeout);
        _policyLoadCts = cts;

        IsLoadingDepartmentPolicy = true;
        DepartmentPolicyStatusMessage = "부서 규칙을 불러오는 중입니다.";
        DepartmentPolicyErrorMessage = string.Empty;

        try
        {
            DepartmentPolicyDto policy =
                await _departmentApiService.GetDepartmentPolicyAsync(requestedDepartmentId, cts.Token);

            if (cts.IsCancellationRequested)
            {
                return;
            }

            DispatchToUi(() =>
            {
                if (!IsSelectedDepartmentId(requestedDepartmentId))
                {
                    return;
                }

                ApplyDepartmentPolicy(policy);
                DepartmentPolicyStatusMessage = string.Empty;
            });
        }
        catch (OperationCanceledException)
        {
            DispatchToUi(() =>
            {
                if (ReferenceEquals(_policyLoadCts, cts)
                    && IsSelectedDepartmentId(requestedDepartmentId))
                {
                    DepartmentPolicyStatusMessage = string.Empty;
                    DepartmentPolicyErrorMessage = "부서 규칙 조회 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.";
                }
            });
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() =>
            {
                if (IsSelectedDepartmentId(requestedDepartmentId))
                {
                    DepartmentPolicyStatusMessage = string.Empty;
                    DepartmentPolicyErrorMessage =
                        ApiErrorMessageMapper.ToDepartmentPolicyMessage("부서 규칙을 불러오지 못했습니다.", apiEx);
                }
            });
        }
        catch (Exception)
        {
            DispatchToUi(() =>
            {
                if (IsSelectedDepartmentId(requestedDepartmentId))
                {
                    DepartmentPolicyStatusMessage = string.Empty;
                    DepartmentPolicyErrorMessage = "부서 규칙을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.";
                }
            });
        }
        finally
        {
            DispatchToUi(() =>
            {
                if (ReferenceEquals(_policyLoadCts, cts))
                {
                    IsLoadingDepartmentPolicy = false;
                    _policyLoadCts = null;
                }
            });
            cts.Dispose();
        }
    }

    private async Task SaveDepartmentPolicyAsync()
    {
        if (!CanSaveDepartmentPolicy())
        {
            return;
        }

        string? departmentId = SelectedDepartmentNode?.Id;
        if (string.IsNullOrWhiteSpace(departmentId))
        {
            DepartmentPolicyErrorMessage = "부서를 선택한 뒤 규칙을 저장해 주세요.";
            return;
        }

        bool hasValidDefaultDays = TryParsePolicyDuration(
            PolicyDefaultGrantDurationDaysText,
            "기본 공유 기간",
            out int? defaultDays,
            out string? defaultError);
        bool hasValidMaxDays = TryParsePolicyDuration(
            PolicyMaxGrantDurationDaysText,
            "최대 공유 기간",
            out int? maxDays,
            out string? maxError);
        if (!hasValidDefaultDays || !hasValidMaxDays)
        {
            DepartmentPolicyStatusMessage = string.Empty;
            DepartmentPolicyErrorMessage = defaultError ?? maxError ?? "공유 기간 입력값을 확인해 주세요.";
            return;
        }

        int? effectiveDefaultDays = defaultDays ?? _loadedDefaultGrantDurationDays;
        int? effectiveMaxDays = maxDays ?? _loadedMaxGrantDurationDays;
        if (effectiveDefaultDays.HasValue
            && effectiveMaxDays.HasValue
            && effectiveDefaultDays.Value > effectiveMaxDays.Value)
        {
            DepartmentPolicyStatusMessage = string.Empty;
            DepartmentPolicyErrorMessage = "기본 공유 기간은 최대 공유 기간보다 길 수 없습니다.";
            return;
        }

        string requestedDepartmentId = departmentId.Trim();
        IsSavingDepartmentPolicy = true;
        DepartmentPolicyStatusMessage = "부서 규칙을 저장하는 중입니다.";
        DepartmentPolicyErrorMessage = string.Empty;

        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            DepartmentPolicyDto policy = await _departmentApiService.UpdateDepartmentPolicyAsync(
                requestedDepartmentId,
                PolicyAutoApproveIntraTeam,
                PolicyAutoApproveCrossTeam,
                defaultDays,
                maxDays,
                cts.Token);

            DispatchToUi(() =>
            {
                if (!IsSelectedDepartmentId(requestedDepartmentId))
                {
                    return;
                }

                ApplyDepartmentPolicy(policy);
                DepartmentPolicyStatusMessage = "부서 규칙을 저장했습니다.";
                DepartmentPolicyErrorMessage = string.Empty;
            });
        }
        catch (OperationCanceledException)
        {
            DispatchToUi(() =>
            {
                DepartmentPolicyStatusMessage = string.Empty;
                DepartmentPolicyErrorMessage = "부서 규칙 저장 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.";
            });
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() =>
            {
                DepartmentPolicyStatusMessage = string.Empty;
                DepartmentPolicyErrorMessage =
                    ApiErrorMessageMapper.ToDepartmentPolicyMessage("부서 규칙을 저장하지 못했습니다.", apiEx);
            });
        }
        catch (Exception)
        {
            DispatchToUi(() =>
            {
                DepartmentPolicyStatusMessage = string.Empty;
                DepartmentPolicyErrorMessage = "부서 규칙을 저장하지 못했습니다. 잠시 후 다시 시도해 주세요.";
            });
        }
        finally
        {
            DispatchToUi(() => IsSavingDepartmentPolicy = false);
        }
    }

    private bool CanSaveDepartmentPolicy()
    {
        return IsDepartmentPolicyEditorVisible
               && !IsLoadingDepartmentPolicy
               && !IsSavingDepartmentPolicy
               && !IsLoadingDepartments;
    }

    private void ApplyDepartmentPolicy(DepartmentPolicyDto policy)
    {
        _loadedPolicyDepartmentId = string.IsNullOrWhiteSpace(policy.DepartmentId)
            ? SelectedDepartmentNode?.Id ?? string.Empty
            : policy.DepartmentId;
        _loadedDefaultGrantDurationDays = policy.DefaultGrantDurationDays;
        _loadedMaxGrantDurationDays = policy.MaxGrantDurationDays;

        PolicyAutoApproveIntraTeam = policy.AutoApproveIntraTeam;
        PolicyAutoApproveCrossTeam = policy.AutoApproveCrossTeam;
        PolicyDefaultGrantDurationDaysText = policy.DefaultGrantDurationDays?.ToString() ?? string.Empty;
        PolicyMaxGrantDurationDaysText = policy.MaxGrantDurationDays?.ToString() ?? string.Empty;
        _departmentPolicyUpdatedAt = policy.UpdatedAt;
        OnPropertyChanged(nameof(DepartmentPolicyUpdatedAtLabel));
    }

    private void ResetDepartmentPolicyState()
    {
        _loadedPolicyDepartmentId = string.Empty;
        _loadedDefaultGrantDurationDays = null;
        _loadedMaxGrantDurationDays = null;
        PolicyAutoApproveIntraTeam = false;
        PolicyAutoApproveCrossTeam = false;
        PolicyDefaultGrantDurationDaysText = string.Empty;
        PolicyMaxGrantDurationDaysText = string.Empty;
        DepartmentPolicyStatusMessage = string.Empty;
        DepartmentPolicyErrorMessage = string.Empty;
        _departmentPolicyUpdatedAt = null;
        OnPropertyChanged(nameof(DepartmentPolicyUpdatedAtLabel));
    }

    private bool IsSelectedDepartmentId(string departmentId)
    {
        return SelectedDepartmentNode is { IsAllUsers: false }
               && !string.IsNullOrWhiteSpace(SelectedDepartmentNode.Id)
               && string.Equals(SelectedDepartmentNode.Id, departmentId, StringComparison.OrdinalIgnoreCase);
    }

    private static bool TryParsePolicyDuration(
        string text,
        string fieldName,
        out int? value,
        out string? errorMessage)
    {
        value = null;
        errorMessage = null;

        if (string.IsNullOrWhiteSpace(text))
        {
            return true;
        }

        if (!int.TryParse(text.Trim(), out int parsed) || parsed < 1 || parsed > 36500)
        {
            errorMessage = $"{fieldName}은 1~36500 사이의 일수로 입력해 주세요.";
            return false;
        }

        value = parsed;
        return true;
    }

    /// <summary>
    /// 좌측 부서별 카운트 + 합성 "전체 사용자" 카운트를 한 번에 채우기 위해
    /// 필터 없이 사용자 목록을 1회 조회해 클라이언트에서 집계한다.
    /// 사용자 수가 매우 많아지면 백엔드에 카운트 전용 엔드포인트가 추가되는 즉시 교체.
    /// </summary>
    private async Task RefreshDepartmentMemberCountsAsync()
    {
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            // 백엔드 /admin/users 계열 엔드포인트는 limit 최대값이 100 으로 통일돼 있다는 가정
            // (HE-troubleshooting.md 2026-04-28 14:00 항목 참고). 100 초과로 호출하면 422 가 떨어진다.
            // 좌측 부서 인원 카운트도 우측 멤버 테이블과 동일하게 ACTIVE 사용자 기준으로 집계해야
            // 사용자 수가 좌/우 일치한다.
            (IReadOnlyList<UserMeDataDto> items, int total) =
                await _adminUserApiService.GetUsersAsync(
                    departmentId: null, role: null, status: "ACTIVE", query: null,
                    skip: 0, limit: 100, cts.Token);

            Dictionary<string, int> countsByDept = new();
            foreach (UserMeDataDto u in items)
            {
                string? deptId = u.Department?.Id;
                if (string.IsNullOrWhiteSpace(deptId)) { continue; }
                countsByDept[deptId] = countsByDept.TryGetValue(deptId, out int v) ? v + 1 : 1;
            }

            DispatchToUi(() =>
            {
                AllUsersNode.UpdateMemberCount(total);
                foreach (DepartmentNodeViewModel node in DepartmentNodes)
                {
                    if (node.IsAllUsers || string.IsNullOrWhiteSpace(node.Id)) { continue; }
                    int count = countsByDept.TryGetValue(node.Id!, out int v) ? v : 0;
                    node.UpdateMemberCount(count);
                }
                OnPropertyChanged(nameof(SelectedDepartmentMemberCount));
            });
        }
        catch
        {
            // 카운트 갱신은 best-effort. 실패해도 화면 동작에는 지장 없음.
        }
    }

    private async Task ReloadMembersAsync()
    {
        // 이전 호출이 진행 중이면 취소.
        _membersReloadCts?.Cancel();
        _membersReloadCts?.Dispose();
        _membersReloadCts = new CancellationTokenSource();
        CancellationToken ct = _membersReloadCts.Token;

        IsLoadingMembers = true;
        ErrorMessage = string.Empty;
        try
        {
            using CancellationTokenSource timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeoutCts.CancelAfter(ApiTimeout);

            string? deptId = SelectedDepartmentNode?.IsAllUsers == true
                ? null
                : SelectedDepartmentNode?.Id;
            string? role = _selectedRoleFilter?.Value;
            string? status = _selectedStatusFilter?.Value;
            string trimmedQuery = (_globalSearchText ?? string.Empty).Trim();
            SearchField selectedField = _selectedSearchField?.Field ?? SearchField.All;

            // 부서 필터 + 검색어가 있고 좌측에서 특정 부서를 고르지 않은 경우:
            // 백엔드의 q 가 부서명을 검색 인덱스에 포함하지 않을 수 있으므로,
            // 프런트가 이미 보유한 부서 목록에서 이름 부분일치 부서를 찾아
            // department_id 로 정확히 좁혀 호출한다(새로 만든 부서도 즉시 검색 가능).
            //   매칭 0건 → 즉시 빈 결과 / 1건 → department_id 사용 / 2+건 → q 없이 받아 클라이언트 필터링.
            string? backendQuery = trimmedQuery.Length > 0 ? trimmedQuery : null;
            bool resolveDeptByName = selectedField == SearchField.Department
                && trimmedQuery.Length > 0
                && deptId is null;

            if (resolveDeptByName)
            {
                List<DepartmentNodeViewModel> matching = new();
                foreach (DepartmentNodeViewModel n in DepartmentNodes)
                {
                    if (n.IsAllUsers || string.IsNullOrWhiteSpace(n.Id)) { continue; }
                    if (!string.IsNullOrWhiteSpace(n.Name)
                        && n.Name.Contains(trimmedQuery, StringComparison.InvariantCultureIgnoreCase))
                    {
                        matching.Add(n);
                    }
                }

                if (matching.Count == 0)
                {
                    // 매칭 부서 없음 → API 호출 없이 빈 결과로 종료.
                    if (ct.IsCancellationRequested) { return; }
                    DispatchToUi(() =>
                    {
                        ClearMembersAndDetach();
                        OnPropertyChanged(nameof(IsMembersEmpty));
                        OnPropertyChanged(nameof(SelectedDepartmentMemberCount));
                    });
                    return;
                }

                if (matching.Count == 1)
                {
                    // 단일 매칭 → 정확히 그 부서로 한정. q 는 보내지 않음.
                    deptId = matching[0].Id;
                    backendQuery = null;
                }
                else
                {
                    // 다중 매칭 → q/department_id 둘 다 비우고 받아서 클라이언트 필터링.
                    backendQuery = null;
                }
            }

            (IReadOnlyList<UserMeDataDto> items, int _) =
                await _adminUserApiService.GetUsersAsync(
                    departmentId: deptId,
                    role: role,
                    status: status,
                    query: backendQuery,
                    skip: 0,
                    limit: 100,  // /admin/users 계열은 백엔드 limit 최대값 100
                    timeoutCts.Token);

            if (ct.IsCancellationRequested) { return; }

            // 클라이언트 추가 필터링:
            //  · 전체 / 검색어 비어있음 → 추가 필터 없음.
            //  · 이름·이메일 → 백엔드 q 결과를 해당 필드로 한 번 더 좁힘.
            //  · 부서(단일 매칭) → 이미 department_id 로 정확히 좁혔으므로 추가 필터 불필요(skip).
            //  · 부서(다중 매칭) → 받은 결과를 부서명 부분일치로 좁힘.
            IEnumerable<UserMeDataDto> filtered = items;
            bool needsClientFilter = trimmedQuery.Length > 0
                && selectedField != SearchField.All
                && !(selectedField == SearchField.Department && resolveDeptByName && deptId is not null);
            if (needsClientFilter)
            {
                filtered = items.Where(u => MatchesSearchField(u, selectedField, trimmedQuery));
            }

            DispatchToUi(() =>
            {
                ClearMembersAndDetach();
                foreach (UserMeDataDto u in filtered)
                {
                    if (string.IsNullOrWhiteSpace(u.Id)) { continue; }
                    Members.Add(new MemberItemViewModel(u, ResolveDepartmentNode));
                }
                OnPropertyChanged(nameof(IsMembersEmpty));
                OnPropertyChanged(nameof(SelectedDepartmentMemberCount));
            });
        }
        catch (OperationCanceledException)
        {
            // 다음 호출에 의해 취소된 케이스. 무시.
        }
        catch (ApiException apiEx)
        {
            // 디버깅이 다시 필요하면 ResponseBody/StatusCode 를 Debug.WriteLine 으로 임시 노출.
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] HTTP {(int)apiEx.StatusCode} @ {apiEx.RequestPath} :: {apiEx.ResponseBody}");
            DispatchToUi(() => ErrorMessage = MapMemberLoadError(apiEx));
        }
        catch (Exception ex)
        {
            System.Diagnostics.Debug.WriteLine($"[admin/users] {ex.GetType().Name}: {ex.Message}");
            DispatchToUi(() => ErrorMessage = "구성원 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsLoadingMembers = false);
        }
    }

    // ---------------- Edit-Mode Toggle ----------------

    private void ToggleEditDepartments()
    {
        if (IsEditingDepartments)
        {
            // 편집 종료 시 부속 상태(추가 입력/삭제 확인/이름 변경/체크박스) 도 함께 초기화한다.
            IsAddingDepartment = false;
            NewDepartmentName = string.Empty;
            IsConfirmingDelete = false;
            DetachRenamingNode();
            ClearAllChecks();
            IsEditingDepartments = false;
        }
        else
        {
            ErrorMessage = string.Empty;
            IsEditingDepartments = true;
        }
    }

    /// <summary>모든 부서 노드의 체크박스를 해제한다(편집 종료/삭제 후 재진입 대비).</summary>
    private void ClearAllChecks()
    {
        foreach (DepartmentNodeViewModel node in DepartmentNodes)
        {
            if (node.IsChecked) { node.IsChecked = false; }
        }
    }

    // ---------------- Add Department ----------------

    private void StartAddDepartment()
    {
        RefreshDepartmentParentOptions();
        NewDepartmentName = string.Empty;
        NewDepartmentParentId = SelectedDepartmentNode is { IsAllUsers: false }
            ? SelectedDepartmentNode.Id ?? string.Empty
            : string.Empty;
        IsAddingDepartment = true;
        ErrorMessage = string.Empty;
    }

    private void CancelAddDepartment()
    {
        IsAddingDepartment = false;
        NewDepartmentName = string.Empty;
        NewDepartmentParentId = string.Empty;
    }

    private bool CanConfirmAddDepartment()
    {
        return IsAddingDepartment
               && !IsSubmitting
               && !string.IsNullOrWhiteSpace(_newDepartmentName);
    }

    private async Task ConfirmAddDepartmentAsync()
    {
        string name = _newDepartmentName.Trim();
        if (string.IsNullOrWhiteSpace(name)) { return; }

        IsSubmitting = true;
        ErrorMessage = string.Empty;
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            string? parentId = string.IsNullOrWhiteSpace(_newDepartmentParentId)
                ? null
                : _newDepartmentParentId;
            DepartmentDto created = await _departmentApiService.CreateDepartmentAsync(name, parentId, cts.Token);

            DispatchToUi(() =>
            {
                int depth = ResolveDepartmentNode(created.ParentId)?.Depth + 1 ?? 0;
                DepartmentNodeViewModel node = new(created.Id, created.Name, created.ParentId, memberCount: 0, depth);
                InsertDepartmentNodeInTreeOrder(node);
                SelectedDepartmentNode = node;
                IsAddingDepartment = false;
                NewDepartmentName = string.Empty;
                NewDepartmentParentId = string.Empty;
            });
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() => ErrorMessage = MapDepartmentMutationError("부서 추가", apiEx));
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "부서 추가에 실패했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    // ---------------- Delete Department(s) ----------------
    // 편집 모드에서 좌측 부서 행 체크박스로 다중 선택 후 일괄 삭제한다.
    // 기존: 좌측에서 단일 선택된 부서 1건을 삭제하는 동작이었음.
    // 변경: 사용성 개선 차원에서 체크박스 기반 다중 선택 → 한 번에 일괄 삭제로 변경.

    /// <summary>현재 체크된 부서 노드 수(합성 항목 '전체 사용자' 제외).</summary>
    public int CheckedDepartmentCount
    {
        get
        {
            int count = 0;
            foreach (DepartmentNodeViewModel node in DepartmentNodes)
            {
                if (!node.IsAllUsers && node.IsChecked) { count++; }
            }
            return count;
        }
    }

    /// <summary>체크된 부서가 1개 이상 존재하는지 여부(부서 삭제 버튼 활성 조건).</summary>
    public bool HasCheckedDepartments => CheckedDepartmentCount > 0;

    private bool CanDeleteCheckedDepartments()
    {
        // 부서 삭제는 편집 모드에서만 노출/가능. 체크된 부서가 1건 이상일 때 활성화.
        return IsEditingDepartments
               && !IsSubmitting
               && HasCheckedDepartments;
    }

    private void StartDeleteDepartment()
    {
        if (!CanDeleteCheckedDepartments()) { return; }
        ErrorMessage = string.Empty;
        IsConfirmingDelete = true;
    }

    private void CancelDeleteDepartment()
    {
        IsConfirmingDelete = false;
    }

    private async Task ConfirmDeleteDepartmentAsync()
    {
        // 체크된 노드들을 한꺼번에 삭제. 한 건씩 순차 호출하고, 부분 실패 메시지를 모아 노출.
        // (백엔드가 사용자 잔존 시 409/422 등으로 거절할 수 있으므로 일부 성공/일부 실패 케이스를 가정.)
        List<DepartmentNodeViewModel> targets = new();
        foreach (DepartmentNodeViewModel node in DepartmentNodes)
        {
            if (!node.IsAllUsers && node.IsChecked && !string.IsNullOrWhiteSpace(node.Id))
            {
                targets.Add(node);
            }
        }
        if (targets.Count == 0)
        {
            IsConfirmingDelete = false;
            return;
        }

        IsSubmitting = true;
        ErrorMessage = string.Empty;
        List<string> failures = new();
        try
        {
            foreach (DepartmentNodeViewModel node in targets)
            {
                try
                {
                    using CancellationTokenSource cts = new(ApiTimeout);
                    await _departmentApiService.DeleteDepartmentAsync(node.Id!, cts.Token);
                    DispatchToUi(() => DepartmentNodes.Remove(node));
                }
                catch (ApiException apiEx)
                {
                    failures.Add($"'{node.Name}': {MapDepartmentMutationError("부서 삭제", apiEx)}");
                }
                catch (Exception)
                {
                    failures.Add($"'{node.Name}' 부서 삭제에 실패했습니다.");
                }
            }

            DispatchToUi(() =>
            {
                IsConfirmingDelete = false;
                // 삭제 결과로 현재 선택된 노드가 사라졌으면 우측 패널을 '전체 사용자'로 복귀.
                if (SelectedDepartmentNode is null || !DepartmentNodes.Contains(SelectedDepartmentNode))
                {
                    SelectedDepartmentNode = AllUsersNode;
                }
                ErrorMessage = failures.Count > 0 ? string.Join(" / ", failures) : string.Empty;
                OnPropertyChanged(nameof(CheckedDepartmentCount));
                OnPropertyChanged(nameof(HasCheckedDepartments));
            });
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    // ---------------- Rename Department ----------------

    private void StartRenameDepartment(DepartmentNodeViewModel? node)
    {
        if (node is null || node.IsAllUsers || string.IsNullOrWhiteSpace(node.Id))
        {
            return;
        }

        // 다른 노드가 이미 편집 중이라면 그 편집을 먼저 취소(이벤트 구독도 함께 정리).
        if (_renamingNode is not null && !ReferenceEquals(_renamingNode, node))
        {
            DetachRenamingNode();
        }

        ErrorMessage = string.Empty;
        node.EditingName = node.Name;
        node.IsRenaming = true;
        _renamingNode = node;
        // EditingName 이 바뀔 때마다 '확인' 버튼의 CanExecute 를 재평가하도록 PropertyChanged 구독.
        _renamingNode.PropertyChanged += OnRenamingNodePropertyChanged;
        RaiseCommandCanExecute();
    }

    private void CancelRenameDepartment()
    {
        if (_renamingNode is null) { return; }
        DetachRenamingNode();
        RaiseCommandCanExecute();
    }

    /// <summary>편집 중인 노드의 상태를 정리하고 PropertyChanged 구독을 해제한다.</summary>
    private void DetachRenamingNode()
    {
        if (_renamingNode is null) { return; }
        _renamingNode.PropertyChanged -= OnRenamingNodePropertyChanged;
        _renamingNode.IsRenaming = false;
        _renamingNode.EditingName = string.Empty;
        _renamingNode = null;
    }

    private void OnRenamingNodePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(DepartmentNodeViewModel.EditingName)
            || e.PropertyName == nameof(DepartmentNodeViewModel.Name))
        {
            (ConfirmRenameDepartmentCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        }
    }

    private bool CanConfirmRenameDepartment()
    {
        return !IsSubmitting
               && _renamingNode is not null
               && !string.IsNullOrWhiteSpace(_renamingNode.EditingName)
               && !string.Equals(_renamingNode.EditingName.Trim(), _renamingNode.Name, StringComparison.Ordinal);
    }

    private async Task ConfirmRenameDepartmentAsync()
    {
        DepartmentNodeViewModel? node = _renamingNode;
        if (node is null || string.IsNullOrWhiteSpace(node.Id)) { return; }

        string newName = (node.EditingName ?? string.Empty).Trim();
        if (string.IsNullOrWhiteSpace(newName)) { return; }

        IsSubmitting = true;
        ErrorMessage = string.Empty;
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            DepartmentDto updated =
                await _departmentApiService.RenameDepartmentAsync(node.Id!, newName, cts.Token);

            DispatchToUi(() =>
            {
                string finalName = string.IsNullOrWhiteSpace(updated.Name) ? newName : updated.Name;
                // 노드의 Name 만 갱신하면 됨:
                //  • 우측 멤버 행: 각 MemberItemViewModel 이 노드의 PropertyChanged 를 구독하므로 자동 전파.
                //  • 우측 헤더(SelectedDepartmentName): OnDepartmentNodePropertyChanged 가 자동 전파.
                //  • 좌측 트리: 노드 자체의 Name 바인딩이 자동 갱신.
                node.ApplyRenamed(finalName);
                // PropertyChanged 구독 해제 + 노드 상태 정리.
                DetachRenamingNode();
            });
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() => ErrorMessage = MapRenameDepartmentError(apiEx));
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "부서 이름 변경에 실패했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    // ---------------- Member-row Edit / Remove ----------------

    private void InviteUser()
    {
        // 사용자 초대 화면/다이얼로그가 추가되면 NavigateTo 또는 Dialog 호출로 교체.
        Session.Notifications.SetStatus("사용자 초대 기능은 추후 제공될 예정입니다.");
    }

    private void RefreshDepartmentEditOptions()
    {
        DepartmentEditOptions.Clear();
        foreach (DepartmentNodeViewModel node in DepartmentNodes)
        {
            if (node.IsAllUsers) { continue; }
            DepartmentEditOptions.Add(node);
        }
    }

    private void RefreshDepartmentParentOptions()
    {
        string previous = _newDepartmentParentId;
        DepartmentParentOptions.Clear();
        DepartmentParentOptions.Add(DepartmentParentOption.Root);

        foreach (DepartmentNodeViewModel node in DepartmentNodes)
        {
            if (node.IsAllUsers || string.IsNullOrWhiteSpace(node.Id)) { continue; }
            string indent = node.Depth <= 0 ? string.Empty : new string(' ', node.Depth * 2);
            DepartmentParentOptions.Add(new DepartmentParentOption(
                node.Id!,
                $"{indent}{node.Name}"));
        }

        NewDepartmentParentId = DepartmentParentOptions.Any(o => string.Equals(o.Id, previous, StringComparison.Ordinal))
            ? previous
            : string.Empty;
    }

    private void StartEditMember(MemberItemViewModel? member)
    {
        if (member is null || string.IsNullOrWhiteSpace(member.Id)) { return; }

        // 다른 행이 편집 중이라면 먼저 정리.
        if (_editingMember is not null && !ReferenceEquals(_editingMember, member))
        {
            _editingMember.PropertyChanged -= OnEditingMemberPropertyChanged;
            _editingMember.IsEditing = false;
            _editingMember = null;
        }

        // 부서/권한 콤보 옵션이 비어 있으면 채워 둔다(부서 로드 시점과 편집 시점 어긋남 방지).
        if (DepartmentEditOptions.Count == 0)
        {
            RefreshDepartmentEditOptions();
        }

        ErrorMessage = string.Empty;
        member.BeginEdit();
        member.IsEditing = true;
        _editingMember = member;
        _editingMember.PropertyChanged += OnEditingMemberPropertyChanged;
        RaiseCommandCanExecute();
    }

    private void CancelEditMember()
    {
        if (_editingMember is null) { return; }
        _editingMember.PropertyChanged -= OnEditingMemberPropertyChanged;
        _editingMember.IsEditing = false;
        _editingMember = null;
        RaiseCommandCanExecute();
    }

    private bool CanConfirmEditMember()
    {
        // 편집 모드 진입 시 항상 누를 수 있도록 단순화.
        // '변경점 없음' 케이스는 ConfirmEditMemberAsync 내부에서 그냥 모드 종료로 처리.
        return !IsSubmitting && _editingMember is not null;
    }

    private Task ConfirmEditMemberAsync()
    {
        MemberItemViewModel? member = _editingMember;
        if (member is null || string.IsNullOrWhiteSpace(member.Id)) { return Task.CompletedTask; }

        string? newDeptId = string.Equals(member.EditingDepartmentId, member.DepartmentId, StringComparison.Ordinal)
            ? null : member.EditingDepartmentId;
        string? newRole = string.Equals(member.EditingRoleRaw, member.RoleRaw, StringComparison.OrdinalIgnoreCase)
            ? null : member.EditingRoleRaw;

        System.Diagnostics.Debug.WriteLine(
            $"[admin/users] EDIT 시도 user_id={member.Id} dept_old='{member.DepartmentId}' dept_new='{member.EditingDepartmentId}'(send='{newDeptId ?? "null"}') role_old='{member.RoleRaw}' role_new='{member.EditingRoleRaw}'(send='{newRole ?? "null"}')");

        if (string.IsNullOrWhiteSpace(newDeptId) && string.IsNullOrWhiteSpace(newRole))
        {
            // 변경점이 없으면 그냥 편집 모드 종료.
            System.Diagnostics.Debug.WriteLine("[admin/users] EDIT 변경점 없음 → 모드 종료");
            CancelEditMember();
            return Task.CompletedTask;
        }

        // 관리자 권한 부여인 경우 즉시 저장하지 않고 확인 모달을 먼저 띄운다.
        // 모달의 '확인'에서 ConfirmAdminPromotionAsync 가 실제 PATCH 호출을 진행한다.
        if (!string.IsNullOrWhiteSpace(newRole)
            && string.Equals(newRole, "ADMIN", StringComparison.OrdinalIgnoreCase))
        {
            _promotingMember = member;
            _pendingEditDeptId = newDeptId;
            _pendingEditRole = newRole;
            ErrorMessage = string.Empty;
            OnPropertyChanged(nameof(IsConfirmingAdminPromotion));
            OnPropertyChanged(nameof(PromotingMember));
            (ConfirmAdminPromotionCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
            return Task.CompletedTask;
        }

        return PerformMemberEditAsync(member, newDeptId, newRole);
    }

    /// <summary>
    /// 멤버 편집의 실제 PATCH 호출. 평소엔 ConfirmEditMemberAsync 가 직접 호출하지만,
    /// 관리자 권한 부여 케이스에서는 ConfirmAdminPromotionAsync 가 모달 확인 후 호출한다.
    /// </summary>
    private async Task PerformMemberEditAsync(MemberItemViewModel member, string? newDeptId, string? newRole)
    {
        IsSubmitting = true;
        ErrorMessage = string.Empty;
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            string? normalizedNewRole = string.IsNullOrWhiteSpace(newRole)
                ? null
                : newRole.Trim().ToUpperInvariant();
            string? targetDeptId = string.IsNullOrWhiteSpace(newDeptId)
                ? member.DepartmentId
                : newDeptId.Trim();

            bool wasManager = string.Equals(member.RoleRaw, "MANAGER", StringComparison.OrdinalIgnoreCase);
            bool assignManager = string.Equals(normalizedNewRole, "MANAGER", StringComparison.OrdinalIgnoreCase);
            bool removeManager = string.Equals(normalizedNewRole, "ENGINEER", StringComparison.OrdinalIgnoreCase);
            bool moveManager = wasManager
                && normalizedNewRole is null
                && !string.IsNullOrWhiteSpace(newDeptId)
                && !string.Equals(member.DepartmentId, targetDeptId, StringComparison.Ordinal);

            if ((assignManager || moveManager) && string.IsNullOrWhiteSpace(targetDeptId))
            {
                DispatchToUi(() => ErrorMessage = "부서장 등록에는 대상 부서 선택이 필요합니다.");
                return;
            }

            UserMeDataDto? updatedFromDepartment = null;
            if (!string.IsNullOrWhiteSpace(newDeptId))
            {
                updatedFromDepartment = await _adminUserApiService.UpdateUserAsync(
                    member.Id, newDeptId, role: null, status: null, cts.Token);
            }

            if (removeManager || moveManager)
            {
                if (string.IsNullOrWhiteSpace(member.DepartmentId))
                {
                    DispatchToUi(() => ErrorMessage = "부서장 해제를 위해 기존 부서 정보를 확인할 수 없습니다. BE/PM 확인이 필요합니다.");
                    return;
                }

                await _departmentApiService.RemoveDepartmentManagerAsync(
                    member.DepartmentId, member.Id, cts.Token);
            }

            if (assignManager || moveManager)
            {
                await _departmentApiService.AssignDepartmentManagerAsync(
                    targetDeptId!, member.Id, cts.Token);
            }

            UserMeDataDto updated = assignManager || removeManager || moveManager
                ? await _adminUserApiService.GetUserAsync(member.Id, cts.Token)
                : updatedFromDepartment ?? await _adminUserApiService.UpdateUserAsync(
                    member.Id, departmentId: null, role: normalizedNewRole, status: null, cts.Token);
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] EDIT 성공 user_id={member.Id} dept_id={updated.Department?.Id} role={updated.Role}");

            DispatchToUi(() =>
            {
                member.ApplyUpdate(updated);
                member.PropertyChanged -= OnEditingMemberPropertyChanged;
                member.IsEditing = false;
                _editingMember = null;
                // 부서가 바뀌었으면 좌측 부서 카운트도 다시 계산.
                if (!string.IsNullOrWhiteSpace(newDeptId))
                {
                    _ = RefreshDepartmentMemberCountsAsync();
                }
            });
        }
        catch (ApiException apiEx)
        {
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] EDIT 실패 HTTP {(int)apiEx.StatusCode} @ {apiEx.RequestPath} :: {apiEx.ResponseBody}");
            DispatchToUi(() => ErrorMessage = MapMemberMutationError("사용자 정보 변경", apiEx));
        }
        catch (Exception ex)
        {
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] EDIT 예외 {ex.GetType().Name}: {ex.Message}");
            DispatchToUi(() => ErrorMessage = "사용자 정보 변경에 실패했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    // ---------------- Admin Promotion Confirm ----------------

    private void CancelAdminPromotion()
    {
        _promotingMember = null;
        _pendingEditDeptId = null;
        _pendingEditRole = null;
        OnPropertyChanged(nameof(IsConfirmingAdminPromotion));
        OnPropertyChanged(nameof(PromotingMember));
        (ConfirmAdminPromotionCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
    }

    private async Task ConfirmAdminPromotionAsync()
    {
        MemberItemViewModel? member = _promotingMember;
        string? deptId = _pendingEditDeptId;
        string? role = _pendingEditRole;
        if (member is null || string.IsNullOrWhiteSpace(role)) { return; }

        // 모달은 닫고, 실제 저장 진행.
        _promotingMember = null;
        _pendingEditDeptId = null;
        _pendingEditRole = null;
        OnPropertyChanged(nameof(IsConfirmingAdminPromotion));
        OnPropertyChanged(nameof(PromotingMember));
        (ConfirmAdminPromotionCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();

        await PerformMemberEditAsync(member, deptId, role);
    }

    private void OnEditingMemberPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(MemberItemViewModel.EditingDepartmentId)
            || e.PropertyName == nameof(MemberItemViewModel.EditingRoleRaw))
        {
            (ConfirmEditMemberCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        }
    }

    private void StartRemoveMember(MemberItemViewModel? member)
    {
        if (member is null || string.IsNullOrWhiteSpace(member.Id)) { return; }

        // 운영 정책: ADMIN 사용자는 이 화면에서 제거할 수 없다.
        // UI 측에서는 CanRemove=false 로 '제거' 버튼이 보이지 않지만,
        // 다른 경로(키보드 단축키/단위 테스트 등)로 호출될 가능성에 대비한 방어 코드.
        if (!member.CanRemove)
        {
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] REMOVE 차단: 관리자 사용자(user_id={member.Id}) 는 이 화면에서 제거 불가.");
            return;
        }

        ErrorMessage = string.Empty;
        _removingMember = member;
        OnPropertyChanged(nameof(IsConfirmingRemoveMember));
        OnPropertyChanged(nameof(RemovingMember));
        RaiseCommandCanExecute();
    }

    private void CancelRemoveMember()
    {
        if (_removingMember is null) { return; }
        _removingMember = null;
        OnPropertyChanged(nameof(IsConfirmingRemoveMember));
        OnPropertyChanged(nameof(RemovingMember));
        RaiseCommandCanExecute();
    }

    private bool CanConfirmRemoveMember()
    {
        return !IsSubmitting && _removingMember is not null;
    }

    private async Task ConfirmRemoveMemberAsync()
    {
        MemberItemViewModel? member = _removingMember;
        if (member is null || string.IsNullOrWhiteSpace(member.Id)) { return; }

        IsSubmitting = true;
        ErrorMessage = string.Empty;
        // 백엔드 admin_service.delete_user: PII 스크럽 + status=DELETED 로 soft delete.
        // 자기 자신/관리자/이미 삭제된 사용자는 백엔드가 거절하므로 비즈니스 에러를 매핑한다.
        System.Diagnostics.Debug.WriteLine(
            $"[admin/users] DELETE 시도 user_id={member.Id} login_id={member.Email}");
        try
        {
            using CancellationTokenSource cts = new(ApiTimeout);
            await _adminUserApiService.DeleteUserAsync(member.Id, cts.Token);
            System.Diagnostics.Debug.WriteLine($"[admin/users] DELETE 성공 user_id={member.Id}");

            DispatchToUi(() =>
            {
                Members.Remove(member);
                _removingMember = null;
                OnPropertyChanged(nameof(IsConfirmingRemoveMember));
                OnPropertyChanged(nameof(RemovingMember));
                OnPropertyChanged(nameof(IsMembersEmpty));
                _ = RefreshDepartmentMemberCountsAsync();
            });
        }
        catch (ApiException apiEx)
        {
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] DELETE 실패 HTTP {(int)apiEx.StatusCode} @ {apiEx.RequestPath} :: {apiEx.ResponseBody}");
            DispatchToUi(() => ErrorMessage = MapMemberDeleteError(apiEx));
        }
        catch (Exception ex)
        {
            System.Diagnostics.Debug.WriteLine(
                $"[admin/users] DELETE 예외 {ex.GetType().Name}: {ex.Message}");
            DispatchToUi(() => ErrorMessage = "사용자 삭제에 실패했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    /// <summary>
    /// 사용자 삭제 전용 에러 매퍼. 백엔드 admin_service.delete_user 가 던지는
    /// 비즈니스 에러를 사용자 친화 메시지로 분기.
    /// 백엔드 응답 본문 예: {"error":"ADMIN_TARGET_PROTECTED","message":"...","status_code":403}
    /// "error" 코드(UPPER_SNAKE_CASE) 를 키워드로 분기한다.
    /// </summary>
    private static string MapMemberDeleteError(ApiException exception)
    {
        string body = exception.ResponseBody ?? string.Empty;
        bool isSelfAction = body.Contains("ADMIN_SELF_ACTION_FORBIDDEN", StringComparison.OrdinalIgnoreCase);
        bool isAdminProtected = body.Contains("ADMIN_TARGET_PROTECTED", StringComparison.OrdinalIgnoreCase);
        bool isAlreadyDeleted = body.Contains("already deleted", StringComparison.OrdinalIgnoreCase)
                                || body.Contains("INVALID_STATUS_TRANSITION", StringComparison.OrdinalIgnoreCase);

        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => "사용자 삭제 권한이 필요합니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden when isSelfAction
                => "본인 계정은 삭제할 수 없습니다.",
            System.Net.HttpStatusCode.Forbidden when isAdminProtected
                => "다른 관리자 계정은 삭제할 수 없습니다.",
            System.Net.HttpStatusCode.Forbidden
                => "이 사용자를 삭제할 권한이 없습니다.",
            System.Net.HttpStatusCode.NotFound
                => "해당 사용자를 찾을 수 없습니다(이미 삭제되었을 수 있습니다).",
            System.Net.HttpStatusCode.Conflict when isAlreadyDeleted
                => "이미 삭제된 사용자입니다.",
            System.Net.HttpStatusCode.Conflict
                => "현재 상태에서는 사용자를 삭제할 수 없습니다.",
            (System.Net.HttpStatusCode)422 when isAlreadyDeleted
                => "이미 삭제된 사용자입니다.",
            (System.Net.HttpStatusCode)422
                => "요청 형식이 올바르지 않습니다.",
            _ => "사용자 삭제에 실패했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private static string MapMemberMutationError(string action, ApiException exception)
    {
        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => $"{action} 권한이 필요합니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden    => $"{action} 권한이 없습니다.",
            System.Net.HttpStatusCode.NotFound     => "해당 사용자를 찾을 수 없습니다(이미 처리되었을 수 있습니다).",
            System.Net.HttpStatusCode.Conflict     => $"{action}을(를) 처리할 수 없는 상태입니다.",
            (System.Net.HttpStatusCode)422         => "요청 형식이 올바르지 않습니다.",
            _                                       => $"{action}에 실패했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    // ---------------- Helpers ----------------

    private static List<DepartmentNodeViewModel> BuildDepartmentNodesFromTree(
        IEnumerable<DepartmentTreeNodeDto> roots)
    {
        List<DepartmentNodeViewModel> result = new();
        HashSet<string> visited = new(StringComparer.Ordinal);

        void AddNode(DepartmentTreeNodeDto dto, int depth)
        {
            if (string.IsNullOrWhiteSpace(dto.Id) || string.IsNullOrWhiteSpace(dto.Name))
            {
                return;
            }
            if (!visited.Add(dto.Id))
            {
                return;
            }

            result.Add(new DepartmentNodeViewModel(dto.Id, dto.Name, dto.ParentId, memberCount: 0, depth));

            foreach (DepartmentTreeNodeDto child in dto.Children)
            {
                AddNode(child, depth + 1);
            }
        }

        foreach (DepartmentTreeNodeDto root in roots)
        {
            AddNode(root, depth: 0);
        }

        return result;
    }

    private void InsertDepartmentNodeInTreeOrder(DepartmentNodeViewModel node)
    {
        if (string.IsNullOrWhiteSpace(node.ParentId))
        {
            DepartmentNodes.Add(node);
            return;
        }

        int parentIndex = -1;
        int parentDepth = -1;
        for (int i = 0; i < DepartmentNodes.Count; i++)
        {
            DepartmentNodeViewModel current = DepartmentNodes[i];
            if (string.Equals(current.Id, node.ParentId, StringComparison.Ordinal))
            {
                parentIndex = i;
                parentDepth = current.Depth;
                break;
            }
        }

        if (parentIndex < 0)
        {
            DepartmentNodes.Add(node);
            return;
        }

        int insertIndex = parentIndex + 1;
        while (insertIndex < DepartmentNodes.Count
               && DepartmentNodes[insertIndex].Depth > parentDepth)
        {
            insertIndex++;
        }

        DepartmentNodes.Insert(insertIndex, node);
    }

    private void OnDepartmentsCollectionChanged(object? sender, NotifyCollectionChangedEventArgs e)
    {
        // 새로 추가된 노드의 IsChecked 변경을 감지하기 위해 PropertyChanged 를 구독한다.
        if (e.NewItems is not null)
        {
            foreach (object? item in e.NewItems)
            {
                if (item is DepartmentNodeViewModel node)
                {
                    node.PropertyChanged += OnDepartmentNodePropertyChanged;
                }
            }
        }
        if (e.OldItems is not null)
        {
            foreach (object? item in e.OldItems)
            {
                if (item is DepartmentNodeViewModel node)
                {
                    node.PropertyChanged -= OnDepartmentNodePropertyChanged;
                }
            }
        }
        OnPropertyChanged(nameof(SelectedDepartmentMemberCount));
        OnPropertyChanged(nameof(DepartmentCount));
        OnPropertyChanged(nameof(CheckedDepartmentCount));
        OnPropertyChanged(nameof(HasCheckedDepartments));

        // B+ 단일 소스화: 부서 노드가 추가/삭제되면 멤버 행이 들고 있는 노드 참조도 재해석 해야 한다.
        // (멤버가 부서보다 먼저 로드된 케이스에서 신규 노드 adopt, 또는 노드 삭제 시 구독 해제.)
        RebindAllMemberDepartments();
    }

    /// <summary>
    /// 각 부서 노드의 PropertyChanged 를 부모 VM 에서도 일부 반영한다.
    /// <list type="bullet">
    ///   <item>IsChecked: '부서 삭제' 버튼 활성/비활성 즉시 갱신.</item>
    ///   <item>Name: 현재 선택된 노드의 이름이 바뀌면 우측 헤더(SelectedDepartmentName) 도 자동 동기화.</item>
    /// </list>
    /// </summary>
    private void OnDepartmentNodePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(DepartmentNodeViewModel.IsChecked))
        {
            OnPropertyChanged(nameof(CheckedDepartmentCount));
            OnPropertyChanged(nameof(HasCheckedDepartments));
            (StartDeleteDepartmentCommand as RelayCommand)?.RaiseCanExecuteChanged();
            (ConfirmDeleteDepartmentCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
            return;
        }

        if (e.PropertyName == nameof(DepartmentNodeViewModel.Name)
            && ReferenceEquals(sender, _selectedDepartmentNode))
        {
            // 좌측에서 현재 선택된 부서를 rename 하면 우측 헤더 부서명도 자동 갱신.
            OnPropertyChanged(nameof(SelectedDepartmentName));
        }

        if (e.PropertyName == nameof(DepartmentNodeViewModel.Name))
        {
            RefreshDepartmentParentOptions();
        }
    }

    // ───────────── B+ 단일 소스화: 멤버 ↔ 부서 노드 바인딩 헬퍼 ─────────────

    /// <summary>
    /// 멤버 행이 표시할 부서 노드를 ID 로 찾아 반환. 합성 항목('전체 사용자') 은 제외한다.
    /// MemberItemViewModel 생성자와 RebindDepartment 에서 resolver 로 사용된다.
    /// </summary>
    private DepartmentNodeViewModel? ResolveDepartmentNode(string? deptId)
    {
        if (string.IsNullOrWhiteSpace(deptId)) { return null; }
        foreach (DepartmentNodeViewModel node in DepartmentNodes)
        {
            if (node.IsAllUsers) { continue; }
            if (string.Equals(node.Id, deptId, StringComparison.Ordinal))
            {
                return node;
            }
        }
        return null;
    }

    /// <summary>
    /// 부서 콜렉션이 추가/삭제되었을 때, 모든 멤버 행이 자기 노드 참조를 다시 해석하도록 한다.
    /// (부서 추가: 이전에 해석 못 한 행이 새 노드를 adopt / 부서 삭제: 사라진 노드 구독 해제.)
    /// </summary>
    private void RebindAllMemberDepartments()
    {
        foreach (MemberItemViewModel m in Members)
        {
            m.RebindDepartment();
        }
    }

    /// <summary>
    /// Members.Clear 전에 각 행의 부서 노드 PropertyChanged 구독을 먼저 해제한다.
    /// (구독을 끊지 않으면 노드가 행을 GC 로부터 보호하여 메모리 누수가 발생.)
    /// </summary>
    private void ClearMembersAndDetach()
    {
        foreach (MemberItemViewModel m in Members)
        {
            m.Detach();
        }
        Members.Clear();
    }

    private void RaiseCommandCanExecute()
    {
        (ToggleEditDepartmentsCommand as RelayCommand)?.RaiseCanExecuteChanged();
        (StartAddDepartmentCommand as RelayCommand)?.RaiseCanExecuteChanged();
        (ConfirmAddDepartmentCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (StartDeleteDepartmentCommand as RelayCommand)?.RaiseCanExecuteChanged();
        (ConfirmDeleteDepartmentCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (ConfirmRenameDepartmentCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (ConfirmEditMemberCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (ConfirmRemoveMemberCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        _saveDepartmentPolicyCommand.RaiseCanExecuteChanged();
    }

    private static string MapDepartmentLoadError(ApiException exception)
    {
        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => "인증이 만료되었습니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden    => "이 화면에 접근할 권한이 없습니다.",
            _                                       => "부서 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private static string MapMemberLoadError(ApiException exception)
    {
        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => "인증이 만료되었습니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden    => "구성원 목록을 볼 권한이 없습니다.",
            _                                       => "구성원 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private static string MapDepartmentMutationError(string action, ApiException exception)
    {
        // 409 Conflict 의 의미는 액션마다 다르다.
        //  • 부서 추가: 이미 사용 중인 이름 (BE 의 unique 제약 위반)
        //  • 부서 삭제: 해당 부서에 소속된 사용자가 남아있음
        if (exception.StatusCode == System.Net.HttpStatusCode.Conflict)
        {
            return action == "부서 추가"
                ? "이미 사용 중인 부서명입니다."
                : "해당 부서에 소속된 사용자가 있어 처리할 수 없습니다.";
        }

        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => $"{action} 권한이 필요합니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden    => $"{action} 권한이 없습니다.",
            System.Net.HttpStatusCode.NotFound     => "해당 부서를 찾을 수 없습니다(이미 삭제되었을 수 있습니다).",
            (System.Net.HttpStatusCode)422         => "요청 형식이 올바르지 않습니다.",
            _                                       => $"{action}에 실패했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private static string MapRenameDepartmentError(ApiException exception)
    {
        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => "부서 이름 변경 권한이 필요합니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden    => "부서 이름 변경 권한이 없습니다.",
            System.Net.HttpStatusCode.NotFound     => "해당 부서를 찾을 수 없습니다(이미 삭제되었을 수 있습니다).",
            System.Net.HttpStatusCode.Conflict     => "이미 사용 중인 부서명입니다.",
            (System.Net.HttpStatusCode)422         => "부서명이 올바르지 않습니다.",
            _                                       => "부서 이름 변경에 실패했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private static void DispatchToUi(Action action)
    {
        Application? app = Application.Current;
        if (app is null) { action(); return; }
        if (app.Dispatcher.CheckAccess()) { action(); }
        else { app.Dispatcher.Invoke(action); }
    }

    /// <summary>
    /// 단일 사용자 응답이 선택된 검색 필드(이름/이메일/부서) 에서 부분일치하는지 판단한다.
    /// "전체" 는 호출자 측에서 분기되므로 여기로 들어오지 않는다(방어적으로 true 반환).
    /// 비교는 InvariantCultureIgnoreCase 부분일치(Contains).
    /// </summary>
    private static bool MatchesSearchField(UserMeDataDto user, SearchField field, string queryText)
    {
        string trimmed = queryText.Trim();
        if (trimmed.Length == 0) { return true; }

        string? haystack = field switch
        {
            SearchField.Name       => user.Name,
            SearchField.Email      => user.LoginId,
            SearchField.Department => user.Department?.Name,
            _ => null
        };

        if (string.IsNullOrWhiteSpace(haystack)) { return false; }
        return haystack.Contains(trimmed, StringComparison.InvariantCultureIgnoreCase);
    }
}

// ====================================================================
// 좌측 부서 트리 한 항목.
// IsAllUsers = true 인 합성 항목은 부서 카운트와 분리된 "전체 사용자" 노드로 사용된다.
// ====================================================================
public sealed class DepartmentNodeViewModel : ObservableObject
{
    private int _memberCount;
    private bool _isChecked;
    private bool _isRenaming;
    private string _name;
    private string _editingName = string.Empty;

    private DepartmentNodeViewModel(string? id, string name, string? parentId, int memberCount, bool isAllUsers, int depth)
    {
        Id = id;
        _name = name;
        ParentId = parentId;
        _memberCount = memberCount;
        IsAllUsers = isAllUsers;
        Depth = Math.Max(0, depth);
    }

    public DepartmentNodeViewModel(string id, string name, string? parentId, int memberCount, int depth = 0)
        : this(id, name, parentId, memberCount, isAllUsers: false, depth)
    {
    }

    public static DepartmentNodeViewModel CreateAllUsers()
        => new(id: null, name: "전체 사용자", parentId: null, memberCount: 0, isAllUsers: true, depth: 0);

    public string? Id { get; }
    public string? ParentId { get; }
    public bool IsAllUsers { get; }
    public int Depth { get; }
    public Thickness TreeIndent => new(Math.Min(Depth, 8) * 14, 0, 0, 0);
    public string TreeMarker => Depth == 0 ? "•" : "└";

    /// <summary>표시되는 부서명. 이름 변경이 성공하면 즉시 갱신된다.</summary>
    public string Name
    {
        get => _name;
        private set => SetProperty(ref _name, value);
    }

    public int MemberCount
    {
        get => _memberCount;
        private set => SetProperty(ref _memberCount, value);
    }

    /// <summary>
    /// 편집 모드의 부서 행 좌측 체크박스 상태. 합성 항목('전체 사용자')에는 체크박스가 노출되지 않으므로 의미 없음.
    /// 추후 다중 선택 삭제 등 일괄 액션이 추가될 때 이 값을 묶어서 처리한다.
    /// </summary>
    public bool IsChecked
    {
        get => _isChecked;
        set => SetProperty(ref _isChecked, value);
    }

    /// <summary>이름 변경 인라인 입력 노출 여부.</summary>
    public bool IsRenaming
    {
        get => _isRenaming;
        internal set => SetProperty(ref _isRenaming, value);
    }

    /// <summary>이름 변경 인라인 TextBox 의 작업 텍스트.</summary>
    public string EditingName
    {
        get => _editingName;
        set => SetProperty(ref _editingName, value ?? string.Empty);
    }

    public void UpdateMemberCount(int count) => MemberCount = count < 0 ? 0 : count;

    /// <summary>API 응답으로 받은 새 이름을 노드에 반영한다(부모 VM 에서 호출).</summary>
    internal void ApplyRenamed(string newName) => Name = newName;
}

// ====================================================================
// 우측 멤버 테이블 한 행.
// UserMeDataDto 응답을 표시 친화 형태로 가공하며, 인라인 편집을 위해 ObservableObject 를 상속.
// ====================================================================
public sealed class MemberItemViewModel : ObservableObject
{
    private string _departmentId;
    // ───────────── B+ 단일 소스화 ─────────────
    // 부서 이름은 자체 보관하지 않는다. 좌측 부서 트리(_departmentNode)의 Name 을 그대로 표시하며,
    // 노드를 해석할 수 없는 경우(아직 부서 콜렉션이 비어있거나 부서가 삭제된 경우) 만 폴백 이름을 사용한다.
    // 이렇게 하면 부서 이름이 변경됐을 때 좌/우/헤더가 모두 한 번의 PropertyChanged 로 자동 동기화된다.
    private DepartmentNodeViewModel? _departmentNode;
    private string _fallbackDepartmentName;
    private readonly Func<string?, DepartmentNodeViewModel?>? _deptResolver;

    private string _roleRaw;
    private string _roleLabel;
    private bool _isEditing;
    private string _editingDepartmentId;
    private string _editingRoleRaw = "ENGINEER";

    public MemberItemViewModel(UserMeDataDto dto, Func<string?, DepartmentNodeViewModel?>? departmentResolver = null)
    {
        ArgumentNullException.ThrowIfNull(dto);

        Id = dto.Id ?? string.Empty;
        Name = string.IsNullOrWhiteSpace(dto.Name) ? "—" : dto.Name;
        Email = string.IsNullOrWhiteSpace(dto.LoginId) ? "—" : dto.LoginId;

        // 부서 식별자와 폴백 이름만 자체 보관. 표시 이름은 _departmentNode.Name 을 따라간다.
        _departmentId = dto.Department?.Id ?? string.Empty;
        _fallbackDepartmentName = string.IsNullOrWhiteSpace(dto.Department?.Name) ? "—" : dto.Department!.Name!;
        _editingDepartmentId = _departmentId;

        _deptResolver = departmentResolver;
        AttachToDepartmentNode(_deptResolver?.Invoke(_departmentId));

        _roleRaw = (dto.Role ?? string.Empty).ToUpperInvariant();
        _editingRoleRaw = string.IsNullOrWhiteSpace(_roleRaw) ? "ENGINEER" : _roleRaw;
        _roleLabel = MapRoleLabel(_roleRaw, dto.Role);

        StatusRaw = (dto.Status ?? string.Empty).ToUpperInvariant();
        StatusLabel = StatusRaw switch
        {
            "ACTIVE"   => "활성",
            "PENDING"  => "대기",
            "REJECTED" => "거절",
            "DELETED"  => "삭제됨",
            ""         => "—",
            _           => dto.Status!
        };
        IsActive = StatusRaw == "ACTIVE";

        Initial = string.IsNullOrWhiteSpace(Name) || Name == "—" ? "?" : Name[..1];
    }

    public string Id { get; }
    public string Name { get; }
    public string Email { get; }
    public string StatusRaw { get; }
    public string StatusLabel { get; }
    public bool IsActive { get; }
    public string Initial { get; }

    public string DepartmentId
    {
        get => _departmentId;
        private set
        {
            if (SetProperty(ref _departmentId, value ?? string.Empty))
            {
                // 부서가 변경되면 새 ID 로 노드 참조를 재해석해 표시 이름이 자동 동기화되도록 한다.
                AttachToDepartmentNode(_deptResolver?.Invoke(_departmentId));
            }
        }
    }

    /// <summary>
    /// 표시용 부서명(읽기 전용 계산 속성).
    /// 좌측 부서 노드의 Name 을 그대로 노출하며, 노드를 해석할 수 없을 때만 폴백 이름을 사용한다.
    /// 노드의 Name 이 변경되면 OnDepartmentNodePropertyChanged 가 PropertyChanged 를 자동 전파하므로
    /// 좌측에서 부서 이름을 바꾸기만 해도 우측 멤버 행이 즉시 갱신된다.
    /// </summary>
    public string DepartmentName =>
        _departmentNode is not null && !string.IsNullOrWhiteSpace(_departmentNode.Name)
            ? _departmentNode.Name
            : _fallbackDepartmentName;

    public string RoleRaw
    {
        get => _roleRaw;
        private set
        {
            // RoleRaw 가 바뀌면 권한 편집 가능 여부(CanEditRole)와 제거 가능 여부(CanRemove)도
            // 함께 갱신해야 한다(둘 다 ADMIN 여부에 의존하므로).
            if (SetProperty(ref _roleRaw, value ?? string.Empty))
            {
                OnPropertyChanged(nameof(CanEditRole));
                OnPropertyChanged(nameof(CanRemove));
            }
        }
    }

    public string RoleLabel
    {
        get => _roleLabel;
        private set => SetProperty(ref _roleLabel, value ?? string.Empty);
    }

    /// <summary>
    /// 권한 콤보(편집 모드)에 노출할지 여부.
    /// 운영 정책: ADMIN 권한은 불변이며 이 화면에서 변경 불가.
    /// 매니저 ↔ 엔지니어 사이의 스왑만 허용하므로 ADMIN 행에서는 false 를 반환하여
    /// XAML 측에서 권한 콤보 대신 읽기 텍스트(RoleLabel)만 보이도록 한다.
    /// </summary>
    public bool CanEditRole =>
        !string.Equals(_roleRaw, "ADMIN", StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// 액션 컬럼의 '제거' 버튼 노출 여부.
    /// 운영 정책: 관리자(ADMIN) 사용자는 이 화면에서 제거할 수 없다.
    /// (ADMIN 행에서는 false 를 반환하여 '제거' 버튼이 숨겨지도록 함.)
    /// </summary>
    public bool CanRemove =>
        !string.Equals(_roleRaw, "ADMIN", StringComparison.OrdinalIgnoreCase);

    /// <summary>편집 모드(드롭다운 표시) 여부.</summary>
    public bool IsEditing
    {
        get => _isEditing;
        internal set => SetProperty(ref _isEditing, value);
    }

    /// <summary>편집 모드의 부서 콤보박스 작업값.</summary>
    public string EditingDepartmentId
    {
        get => _editingDepartmentId;
        set => SetProperty(ref _editingDepartmentId, value ?? string.Empty);
    }

    /// <summary>편집 모드의 권한 콤보박스 작업값(ADMIN/ENGINEER).</summary>
    public string EditingRoleRaw
    {
        get => _editingRoleRaw;
        set => SetProperty(ref _editingRoleRaw, value ?? "ENGINEER");
    }

    /// <summary>편집 진입 시 작업 필드를 현재값으로 초기화.</summary>
    internal void BeginEdit()
    {
        EditingDepartmentId = DepartmentId;
        EditingRoleRaw = string.IsNullOrWhiteSpace(RoleRaw) ? "ENGINEER" : RoleRaw;
    }

    /// <summary>API 응답으로 받은 갱신 사용자 정보를 행에 반영.</summary>
    internal void ApplyUpdate(UserMeDataDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        // 폴백 이름을 응답으로 갱신. (부서 노드를 해석하지 못한 경우의 표시용)
        if (!string.IsNullOrWhiteSpace(dto.Department?.Name))
        {
            _fallbackDepartmentName = dto.Department!.Name!;
        }
        // DepartmentId setter 안에서 AttachToDepartmentNode 가 호출되어 DepartmentName 도 자동 갱신.
        // 단, 부서 ID 가 그대로면 setter 가 단락되므로 폴백만 업데이트된 케이스를 위해 명시적으로 한 번 더 통지.
        DepartmentId = dto.Department?.Id ?? string.Empty;
        OnPropertyChanged(nameof(DepartmentName));

        string normalizedRole = (dto.Role ?? string.Empty).ToUpperInvariant();
        RoleRaw = normalizedRole;
        RoleLabel = MapRoleLabel(normalizedRole, dto.Role);
    }

    // ───────────── B+ 단일 소스화: 부서 노드 바인딩 ─────────────

    /// <summary>
    /// 현재 부서 ID 를 다시 resolver 에 통과시켜 노드 참조를 갱신한다.
    /// 부모 VM 이 부서 콜렉션 변경(추가/삭제) 시 호출하여, 그 시점에야 해석 가능해진 노드를 재바인딩하거나
    /// 사라진 노드의 구독을 정리한다.
    /// </summary>
    internal void RebindDepartment()
    {
        AttachToDepartmentNode(_deptResolver?.Invoke(_departmentId));
    }

    /// <summary>
    /// 이 행이 콜렉션에서 제거되기 전에 호출하여 노드 PropertyChanged 구독을 해제한다.
    /// (호출하지 않으면 노드가 행을 GC 로부터 보호하여 메모리 누수가 발생한다.)
    /// </summary>
    internal void Detach()
    {
        AttachToDepartmentNode(null);
    }

    private void AttachToDepartmentNode(DepartmentNodeViewModel? node)
    {
        if (ReferenceEquals(_departmentNode, node)) { return; }

        if (_departmentNode is not null)
        {
            _departmentNode.PropertyChanged -= OnDepartmentNodePropertyChanged;
        }
        _departmentNode = node;
        if (_departmentNode is not null)
        {
            _departmentNode.PropertyChanged += OnDepartmentNodePropertyChanged;
        }
        // 표시 이름의 출처가 바뀌었으므로 즉시 통지.
        OnPropertyChanged(nameof(DepartmentName));
    }

    private void OnDepartmentNodePropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(DepartmentNodeViewModel.Name))
        {
            // 좌측 부서 트리에서 이름이 바뀌면 우측 멤버 행도 자동으로 다시 그려진다.
            OnPropertyChanged(nameof(DepartmentName));
        }
    }

    private static string MapRoleLabel(string normalized, string? raw)
    {
        return normalized switch
        {
            "ADMIN"    => "관리자",
            "MANAGER"  => "부서장",
            "ENGINEER" => "엔지니어",
            ""         => "—",
            _           => raw ?? "—"
        };
    }
}

/// <summary>권한 필터 콤보 옵션.</summary>
public sealed class RoleFilterOption
{
    public RoleFilterOption(string? value, string label)
    {
        Value = value;
        Label = label;
    }

    /// <summary>API 의 role 파라미터에 그대로 실어 보낼 값. null 이면 필터 적용 안 함.</summary>
    public string? Value { get; }
    public string Label { get; }
}

/// <summary>상태 필터 콤보 옵션.</summary>
public sealed class StatusFilterOption
{
    public StatusFilterOption(string? value, string label)
    {
        Value = value;
        Label = label;
    }

    /// <summary>API 의 status 파라미터. null 이면 필터 적용 안 함.</summary>
    public string? Value { get; }
    public string Label { get; }
}

/// <summary>검색 박스 좌측 드롭다운에서 고를 수 있는 검색 필드.</summary>
public enum SearchField
{
    All,
    Name,
    Email,
    Department
}

/// <summary>검색 필드 콤보 옵션(라벨/값 페어).</summary>
public sealed class SearchFieldOption
{
    public SearchFieldOption(SearchField field, string label)
    {
        Field = field;
        Label = label;
    }

    public SearchField Field { get; }
    public string Label { get; }
}

/// <summary>행 인라인 편집의 권한 콤보 옵션. 표시는 한국어 라벨, 값은 백엔드 enum.</summary>
public sealed class RoleEditOption
{
    public RoleEditOption(string value, string label)
    {
        Value = value;
        Label = label;
    }

    public string Value { get; }
    public string Label { get; }
}

/// <summary>새 부서 생성 시 상위 부서를 고르는 콤보 옵션.</summary>
public sealed class DepartmentParentOption
{
    public static DepartmentParentOption Root { get; } = new(string.Empty, "루트 부서");

    public DepartmentParentOption(string id, string name)
    {
        Id = id ?? string.Empty;
        Name = string.IsNullOrWhiteSpace(name) ? "이름 없는 부서" : name;
    }

    public string Id { get; }
    public string Name { get; }
}
