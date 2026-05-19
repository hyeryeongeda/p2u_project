using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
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
/// 관리자 - 회원가입 승인 화면 ViewModel.
/// 좌측: PENDING 사용자 목록(GET /api/v1/admin/users/pending).
/// 우측: 선택된 사용자 상세 + 부서 변경 콤보박스 + 거절/승인 액션.
/// 부서 콤보박스는 GET /api/v1/departments 결과를 재사용한다(SignUp 화면과 동일 자원).
/// </summary>
public sealed class UserApprovalViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly AdminUserApiService _adminUserApiService;
    private readonly AuthApiService _authApiService;

    private PendingUserItemViewModel? _selectedUser;
    private DepartmentOption? _selectedDepartment;
    private bool _isLoadingUsers;
    private bool _isLoadingDepartments;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;

    public UserApprovalViewModel(
        AppSession session,
        INavigationService navigationService,
        AdminUserApiService adminUserApiService,
        AuthApiService authApiService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService,
        bool isEmbedded = false)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _adminUserApiService = adminUserApiService ?? throw new ArgumentNullException(nameof(adminUserApiService));
        _authApiService = authApiService ?? throw new ArgumentNullException(nameof(authApiService));

        IsEmbedded = isEmbedded;
        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        PendingUsers = new ObservableCollection<PendingUserItemViewModel>();
        DepartmentOptions = new ObservableCollection<DepartmentOption>();

        ApproveCommand = new AsyncRelayCommand(ApproveAsync, CanActOnSelected);
        RejectCommand = new AsyncRelayCommand(RejectAsync, CanActOnSelected);
        RefreshCommand = new AsyncRelayCommand(RefreshAsync, () => !IsBusy);

        // 화면 진입 직후 두 가지를 병렬로 로드.
        _ = LoadDepartmentsAsync();
        _ = LoadPendingUsersAsync();
    }

    /// <summary>상단 헤더의 사용자 메뉴 컨텍스트(공유).</summary>
    public UserMenuContext UserMenu { get; }

    /// <summary>
    /// 본 화면이 다른 화면(예: AdminDashboardView) 안에 탭으로 임베드되었는지 여부.
    /// 생성 시점에 한 번 확정되며 이후 변하지 않는다.
    /// 현재 본 화면은 AdminDashboardView 안에서만 사용되므로 자체 헤더/타이틀 분기 바인딩은 모두 정리되어 있고,
    /// 본 플래그는 AdminDashboardViewModel 의 Debug 계약(자식 VM 이 embedded 모드로 주입되었는지) 검증에 사용된다.
    /// </summary>
    public bool IsEmbedded { get; }

    /// <summary>
    /// 회원가입 승인이 완료되었을 때 발행되는 이벤트.
    /// 구독자(예: AdminDashboardViewModel)는 이 이벤트를 받아 구성원 카운트 등 연관 UI를 갱신한다.
    /// </summary>
    public event Action? UserApproved;

    /// <summary>좌측 목록.</summary>
    public ObservableCollection<PendingUserItemViewModel> PendingUsers { get; }

    /// <summary>우측 상세에서 노출되는 부서 콤보박스 옵션.</summary>
    public ObservableCollection<DepartmentOption> DepartmentOptions { get; }

    /// <summary>현재 선택된 대기 사용자.</summary>
    public PendingUserItemViewModel? SelectedUser
    {
        get => _selectedUser;
        set
        {
            if (SetProperty(ref _selectedUser, value))
            {
                OnPropertyChanged(nameof(HasSelection));
                OnPropertyChanged(nameof(SelectedAvatarInitial));
                OnPropertyChanged(nameof(SelectedRoleLabel));
                ApplySelectionToDepartmentCombo();
                RaiseCommandCanExecute();
            }
        }
    }

    public bool HasSelection => SelectedUser is not null;

    /// <summary>우측 큰 아바타에 표시할 한 글자.</summary>
    public string SelectedAvatarInitial
    {
        get
        {
            string? name = SelectedUser?.Name;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return name.Trim()[..1];
            }
            return "?";
        }
    }

    /// <summary>"요청 권한" 표시값. 모든 신청자가 동일 역할이라 고정 라벨.</summary>
    public string SelectedRoleLabel => "일반 사용자 (Engineer)";

    /// <summary>승인 시 부서 배정 콤보박스의 현재 선택값.</summary>
    public DepartmentOption? SelectedDepartment
    {
        get => _selectedDepartment;
        set
        {
            if (SetProperty(ref _selectedDepartment, value))
            {
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsLoadingUsers
    {
        get => _isLoadingUsers;
        private set
        {
            if (SetProperty(ref _isLoadingUsers, value))
            {
                OnPropertyChanged(nameof(IsBusy));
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
                OnPropertyChanged(nameof(IsDepartmentSelectable));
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
                OnPropertyChanged(nameof(IsDepartmentSelectable));
                RaiseCommandCanExecute();
            }
        }
    }

    public bool IsBusy => IsLoadingUsers || IsLoadingDepartments || IsSubmitting;

    public bool IsDepartmentSelectable => !IsLoadingDepartments && !IsSubmitting;

    /// <summary>탭 카운트 표시("대기 N"). 목록 갯수 그대로 노출.</summary>
    public int PendingCount => PendingUsers.Count;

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

    public bool HasError => !string.IsNullOrWhiteSpace(ErrorMessage);

    public ICommand ApproveCommand { get; }
    public ICommand RejectCommand { get; }
    public ICommand RefreshCommand { get; }

    // ---------------- 로딩 ----------------

    /// <summary>
    /// 사용자가 새로고침 버튼을 눌렀을 때 호출. 현재 선택된 사용자 Id 를 기억해 두고
    /// 새 목록을 받은 뒤 동일 Id 가 있으면 다시 선택해, 갱신으로 선택이 사라지는 UX 를 줄인다.
    /// </summary>
    private async Task RefreshAsync()
    {
        if (IsBusy) { return; }

        string? previousSelectedId = SelectedUser?.Id;
        await LoadPendingUsersAsync().ConfigureAwait(false);

        if (string.IsNullOrEmpty(previousSelectedId))
        {
            return;
        }

        DispatchToUi(() =>
        {
            foreach (PendingUserItemViewModel item in PendingUsers)
            {
                if (string.Equals(item.Id, previousSelectedId, StringComparison.Ordinal))
                {
                    SelectedUser = item;
                    return;
                }
            }
        });
    }

    private async Task LoadDepartmentsAsync()
    {
        IsLoadingDepartments = true;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(15));
            IReadOnlyList<DepartmentDto> list =
                await _authApiService.GetDepartmentsAsync(skip: 0, limit: 500, cts.Token);

            DispatchToUi(() =>
            {
                DepartmentOptions.Clear();
                foreach (DepartmentDto d in list)
                {
                    if (string.IsNullOrWhiteSpace(d.Id) || string.IsNullOrWhiteSpace(d.Name))
                    {
                        continue;
                    }
                    DepartmentOptions.Add(new DepartmentOption(d.Id, d.Name));
                }
                ApplySelectionToDepartmentCombo();
            });
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "부서 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsLoadingDepartments = false);
        }
    }

    private async Task LoadPendingUsersAsync()
    {
        IsLoadingUsers = true;
        ErrorMessage = string.Empty;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            // 백엔드 admin 사용자 API 의 limit 최대값은 100. 100 명을 넘는 경우는
            // 페이지네이션이 필요하지만, 운영상 PENDING 100 명 초과는 드물어 단일 페이지로 처리한다.
            (IReadOnlyList<UserMeDataDto> items, int _) =
                await _adminUserApiService.GetPendingUsersAsync(skip: 0, limit: 100, cts.Token);

            DispatchToUi(() =>
            {
                PendingUsers.Clear();
                foreach (UserMeDataDto u in items)
                {
                    if (string.IsNullOrWhiteSpace(u.Id))
                    {
                        continue;
                    }
                    PendingUsers.Add(new PendingUserItemViewModel(u));
                }
                OnPropertyChanged(nameof(PendingCount));

                // 첫 항목 자동 선택(목록이 비어있지 않다면).
                SelectedUser = PendingUsers.Count > 0 ? PendingUsers[0] : null;
            });
        }
        catch (ApiException apiEx)
        {
            string message = apiEx.StatusCode switch
            {
                System.Net.HttpStatusCode.Unauthorized => "인증이 만료되었습니다. 다시 로그인해 주세요.",
                System.Net.HttpStatusCode.Forbidden    => "이 화면에 접근할 권한이 없습니다.",
                _                                       => "대기 사용자 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."
            };
            DispatchToUi(() => ErrorMessage = message);
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "대기 사용자 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsLoadingUsers = false);
        }
    }

    /// <summary>
    /// 선택이 바뀔 때마다 상세의 부서 콤보박스를 신청 시 부서로 동기화.
    /// 부서 목록이 아직 안 들어왔을 수 있으므로 매칭 실패 시 null 로 둔다.
    /// </summary>
    private void ApplySelectionToDepartmentCombo()
    {
        string? targetDepartmentId = SelectedUser?.DepartmentId;
        if (string.IsNullOrWhiteSpace(targetDepartmentId))
        {
            SelectedDepartment = null;
            return;
        }

        foreach (DepartmentOption option in DepartmentOptions)
        {
            if (string.Equals(option.Id, targetDepartmentId, StringComparison.Ordinal))
            {
                SelectedDepartment = option;
                return;
            }
        }
        SelectedDepartment = null;
    }

    // ---------------- 액션 ----------------

    private bool CanActOnSelected()
    {
        return !IsSubmitting && !IsLoadingUsers && SelectedUser is not null;
    }

    private async Task ApproveAsync()
    {
        PendingUserItemViewModel? user = SelectedUser;
        if (user is null) { return; }

        ErrorMessage = string.Empty;
        IsSubmitting = true;
        try
        {
            // 부서가 변경되었을 때만 department_id 를 본문에 실어 보냄.
            string? newDepartmentId = null;
            if (SelectedDepartment is not null
                && !string.Equals(SelectedDepartment.Id, user.DepartmentId, StringComparison.Ordinal))
            {
                newDepartmentId = SelectedDepartment.Id;
            }

            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            // 1) 가입 승인. 백엔드 approve 엔드포인트가 department_id 를 함께 처리하지 않을 수 있어
            //    승인은 그대로 호출하되, 부서 변경분은 아래 2) 단계에서 별도 PATCH 로 보장한다.
            await _adminUserApiService.ApproveUserAsync(user.Id, newDepartmentId, cts.Token);

            // 2) 부서가 변경되었다면 승인된 사용자에 대해 PATCH /admin/users/{id} 로
            //    department_id 를 명시적으로 갱신한다(approve 엔드포인트의 본문 처리 여부와 무관하게 정합성 보장).
            if (newDepartmentId is not null)
            {
                try
                {
                    await _adminUserApiService.UpdateUserAsync(
                        userId: user.Id,
                        departmentId: newDepartmentId,
                        role: null,
                        status: null,
                        cancellationToken: cts.Token);
                }
                catch (ApiException patchEx)
                {
                    // 승인 자체는 성공했지만 부서 갱신에 실패한 케이스. 사용자에게 명확히 안내한다.
                    DispatchToUi(() =>
                        ErrorMessage = "승인은 완료되었지만 부서 변경 적용에 실패했습니다. 구성원 관리에서 다시 변경해 주세요. "
                            + $"(HTTP {(int)patchEx.StatusCode})");
                }
            }

            // 처리한 항목을 목록에서 제거하고 다음 항목 자동 선택.
            DispatchToUi(() =>
            {
                RemoveProcessedAndAdvance(user);
                // 승인으로 사용자 수가 바뀌었음을 구독자(AdminDashboardViewModel)에게 알린다.
                UserApproved?.Invoke();
            });
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() => ErrorMessage = MapApprovalApiError("승인", apiEx));
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "승인 처리에 실패했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    private async Task RejectAsync()
    {
        PendingUserItemViewModel? user = SelectedUser;
        if (user is null) { return; }

        ErrorMessage = string.Empty;
        IsSubmitting = true;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            await _adminUserApiService.RejectUserAsync(user.Id, cts.Token);

            DispatchToUi(() => RemoveProcessedAndAdvance(user));
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() => ErrorMessage = MapApprovalApiError("거절", apiEx));
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "거절 처리에 실패했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    private void RemoveProcessedAndAdvance(PendingUserItemViewModel processed)
    {
        int index = PendingUsers.IndexOf(processed);
        if (index < 0) { return; }

        PendingUsers.RemoveAt(index);
        OnPropertyChanged(nameof(PendingCount));

        if (PendingUsers.Count == 0)
        {
            SelectedUser = null;
            return;
        }

        // 같은 자리(또는 마지막) 항목을 새 선택으로.
        int next = index < PendingUsers.Count ? index : PendingUsers.Count - 1;
        SelectedUser = PendingUsers[next];
    }

    private static string MapApprovalApiError(string action, ApiException exception)
    {
        return exception.StatusCode switch
        {
            System.Net.HttpStatusCode.Unauthorized => $"{action} 권한이 필요합니다. 다시 로그인해 주세요.",
            System.Net.HttpStatusCode.Forbidden    => $"{action} 권한이 없습니다.",
            System.Net.HttpStatusCode.NotFound     => "해당 사용자를 찾을 수 없습니다(이미 처리되었을 수 있습니다).",
            System.Net.HttpStatusCode.Conflict     => $"이 사용자는 이미 처리된 상태라 {action} 할 수 없습니다.",
            (System.Net.HttpStatusCode)422         => "요청 형식이 올바르지 않습니다.",
            _                                       => $"{action} 처리에 실패했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private void RaiseCommandCanExecute()
    {
        (ApproveCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (RejectCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (RefreshCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
    }

    private static void DispatchToUi(Action action)
    {
        Application? app = Application.Current;
        if (app is null) { action(); return; }
        if (app.Dispatcher.CheckAccess()) { action(); }
        else { app.Dispatcher.Invoke(action); }
    }
}

/// <summary>
/// 좌측 목록의 한 항목 + 우측 상세에 그대로 바인딩되는 표시 모델.
/// UserMeDataDto 응답을 화면 친화 형태로 가공.
/// </summary>
public sealed class PendingUserItemViewModel
{
    public PendingUserItemViewModel(UserMeDataDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        Id = dto.Id ?? string.Empty;
        Name = string.IsNullOrWhiteSpace(dto.Name) ? "—" : dto.Name;
        Email = string.IsNullOrWhiteSpace(dto.LoginId) ? "—" : dto.LoginId;
        DepartmentId = dto.Department?.Id ?? string.Empty;
        DepartmentName = string.IsNullOrWhiteSpace(dto.Department?.Name) ? "—" : dto.Department!.Name!;

        DateTimeOffset submitted = dto.CreatedAt ?? DateTimeOffset.MinValue;
        SubmittedAtDisplay = submitted == DateTimeOffset.MinValue
            ? "—"
            : submitted.LocalDateTime.ToString("yyyy-MM-dd HH:mm");

        Initial = string.IsNullOrWhiteSpace(Name) || Name == "—" ? "?" : Name[..1];
    }

    public string Id { get; }
    public string Name { get; }
    public string Email { get; }
    public string DepartmentId { get; }
    public string DepartmentName { get; }
    public string SubmittedAtDisplay { get; }
    public string Initial { get; }
}
