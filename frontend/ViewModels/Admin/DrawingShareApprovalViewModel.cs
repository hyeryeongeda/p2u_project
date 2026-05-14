using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Api;
using frontend.Services.Drawings;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Admin;

public sealed class DrawingShareApprovalViewModel : ViewModelBase
{
    private readonly IDrawingAccessGrantService _grantService;
    private bool _isLoading;
    private bool _isSubmitting;
    private string _errorMessage = string.Empty;
    private string _statusMessage = string.Empty;
    private int _selectedTabIndex;
    private DrawingGrantRequestItemViewModel? _pendingActionRequest;
    private DrawingGrantRequestAction _pendingAction = DrawingGrantRequestAction.None;

    public DrawingShareApprovalViewModel(
        AppSession session,
        INavigationService navigationService,
        IDrawingAccessGrantService grantService,
        IAuthTokenProvider authTokenProvider)
        : base(session)
    {
        _grantService = grantService ?? throw new ArgumentNullException(nameof(grantService));

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);
        IncomingRequests = new ObservableCollection<DrawingGrantRequestItemViewModel>();
        OutgoingRequests = new ObservableCollection<DrawingGrantRequestItemViewModel>();

        RefreshCommand = new AsyncRelayCommand(
            () => LoadRequestsAsync(clearMessages: true),
            () => !IsBusy && !IsConfirmingRequestAction);
        ApproveCommand = new RelayCommand<DrawingGrantRequestItemViewModel>(
            ShowApproveConfirmation,
            CanActOnRequest);
        RejectCommand = new RelayCommand<DrawingGrantRequestItemViewModel>(
            ShowRejectConfirmation,
            CanActOnRequest);
        ConfirmRequestActionCommand = new RelayCommand(
            () => _ = ConfirmRequestActionAsync(),
            () => IsConfirmingRequestAction && !IsBusy);
        CancelRequestActionCommand = new RelayCommand(
            CancelRequestAction,
            () => IsConfirmingRequestAction && !IsBusy);
    }

    public UserMenuContext UserMenu { get; }

    public ObservableCollection<DrawingGrantRequestItemViewModel> IncomingRequests { get; }

    public ObservableCollection<DrawingGrantRequestItemViewModel> OutgoingRequests { get; }

    public ICommand RefreshCommand { get; }

    public ICommand ApproveCommand { get; }

    public ICommand RejectCommand { get; }

    public ICommand ConfirmRequestActionCommand { get; }

    public ICommand CancelRequestActionCommand { get; }

    public int SelectedTabIndex
    {
        get => _selectedTabIndex;
        set => SetProperty(ref _selectedTabIndex, value);
    }

    public bool IsLoading
    {
        get => _isLoading;
        private set
        {
            if (SetProperty(ref _isLoading, value))
            {
                OnPropertyChanged(nameof(IsBusy));
                OnPropertyChanged(nameof(HasIncomingEmpty));
                OnPropertyChanged(nameof(HasOutgoingEmpty));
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

    public bool IsBusy => IsLoading || IsSubmitting;

    public bool IsConfirmingRequestAction =>
        _pendingActionRequest is not null
        && _pendingAction is DrawingGrantRequestAction.Approve or DrawingGrantRequestAction.Reject;

    public string PendingRequestActionTitle => _pendingAction switch
    {
        DrawingGrantRequestAction.Approve => "도면 공유 요청 승인",
        DrawingGrantRequestAction.Reject => "도면 공유 요청 거절",
        _ => string.Empty
    };

    public string PendingRequestActionMessage => _pendingAction switch
    {
        DrawingGrantRequestAction.Approve => "표시된 공유 범위와 만료 일시로 접근 권한을 부여합니다.",
        DrawingGrantRequestAction.Reject => "이 요청을 거절하면 대상 사용자는 이 도면에 접근할 수 없습니다.",
        _ => string.Empty
    };

    public string PendingRequestActionSummary =>
        _pendingActionRequest is null
            ? string.Empty
            : $"{_pendingActionRequest.DrawingDisplay} · {_pendingActionRequest.GranteeDisplay} · {_pendingActionRequest.ScopeLabel}";

    public string PendingRequestActionPrimaryText => _pendingAction switch
    {
        DrawingGrantRequestAction.Approve => "승인",
        DrawingGrantRequestAction.Reject => "거절",
        _ => "확인"
    };

    public int IncomingCount => IncomingRequests.Count;

    public int OutgoingCount => OutgoingRequests.Count;

    public bool HasIncomingEmpty => !IsLoading && IncomingRequests.Count == 0;

    public bool HasOutgoingEmpty => !IsLoading && OutgoingRequests.Count == 0;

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

    public string StatusMessage
    {
        get => _statusMessage;
        private set
        {
            if (SetProperty(ref _statusMessage, value))
            {
                OnPropertyChanged(nameof(HasStatusMessage));
            }
        }
    }

    public bool HasStatusMessage => !string.IsNullOrWhiteSpace(StatusMessage);

    public override void OnNavigatedTo()
    {
        UserMenu.Refresh();
        _ = LoadRequestsAsync(clearMessages: true);
    }

    protected override void DisposeCore()
    {
        UserMenu.Dispose();
        base.DisposeCore();
    }

    private async Task LoadRequestsAsync(bool clearMessages)
    {
        if (!Session.Auth.Permissions.CanManageDrawingAccess)
        {
            ErrorMessage = "승인 요청을 조회할 권한이 없습니다.";
            return;
        }

        if (clearMessages)
        {
            ErrorMessage = string.Empty;
            StatusMessage = string.Empty;
        }

        IsLoading = true;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            Task<IReadOnlyList<DrawingAccessGrantItem>> incomingTask =
                _grantService.GetIncomingGrantRequestsAsync(cts.Token);
            Task<IReadOnlyList<DrawingAccessGrantItem>> outgoingTask =
                _grantService.GetOutgoingGrantRequestsAsync(cts.Token);

            await Task.WhenAll(incomingTask, outgoingTask);

            DispatchToUi(() =>
            {
                ReplaceItems(IncomingRequests, incomingTask.Result, isIncoming: true);
                ReplaceItems(OutgoingRequests, outgoingTask.Result, isIncoming: false);
                RaiseListProperties();
            });
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() => ErrorMessage = MapLoadError(apiEx));
        }
        catch (OperationCanceledException)
        {
            DispatchToUi(() => ErrorMessage = "승인 요청 조회 시간이 초과되었습니다. 잠시 후 다시 시도해 주세요.");
        }
        catch (Exception)
        {
            DispatchToUi(() => ErrorMessage = "승인 요청을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.");
        }
        finally
        {
            DispatchToUi(() => IsLoading = false);
        }
    }

    private async Task ApproveAsync(DrawingGrantRequestItemViewModel? item)
    {
        if (!CanActOnRequest(item))
        {
            return;
        }

        ErrorMessage = string.Empty;
        StatusMessage = string.Empty;
        IsSubmitting = true;
        try
        {
            StatusMessage = "승인 요청을 처리하는 중입니다.";
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            await _grantService.ApproveGrantAsync(item!.GrantId, cts.Token);
            StatusMessage = "도면 공유 요청을 승인했습니다.";
            await LoadRequestsAsync(clearMessages: false);
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() =>
            {
                StatusMessage = string.Empty;
                ErrorMessage = MapActionError("승인", apiEx);
            });
        }
        catch (OperationCanceledException)
        {
            DispatchToUi(() =>
            {
                StatusMessage = string.Empty;
                ErrorMessage = "승인 처리 시간이 초과되었습니다. 목록은 유지됩니다.";
            });
        }
        catch (Exception)
        {
            DispatchToUi(() =>
            {
                StatusMessage = string.Empty;
                ErrorMessage = "승인 처리에 실패했습니다. 목록은 유지됩니다.";
            });
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    private async Task RejectAsync(DrawingGrantRequestItemViewModel? item)
    {
        if (!CanActOnRequest(item))
        {
            return;
        }

        ErrorMessage = string.Empty;
        StatusMessage = string.Empty;
        IsSubmitting = true;
        try
        {
            StatusMessage = "거절 요청을 처리하는 중입니다.";
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(20));
            await _grantService.RejectGrantAsync(item!.GrantId, null, cts.Token);
            StatusMessage = "도면 공유 요청을 거절했습니다.";
            await LoadRequestsAsync(clearMessages: false);
        }
        catch (ApiException apiEx)
        {
            DispatchToUi(() =>
            {
                StatusMessage = string.Empty;
                ErrorMessage = MapActionError("거절", apiEx);
            });
        }
        catch (OperationCanceledException)
        {
            DispatchToUi(() =>
            {
                StatusMessage = string.Empty;
                ErrorMessage = "거절 처리 시간이 초과되었습니다. 목록은 유지됩니다.";
            });
        }
        catch (Exception)
        {
            DispatchToUi(() =>
            {
                StatusMessage = string.Empty;
                ErrorMessage = "거절 처리에 실패했습니다. 목록은 유지됩니다.";
            });
        }
        finally
        {
            DispatchToUi(() => IsSubmitting = false);
        }
    }

    private bool CanActOnRequest(DrawingGrantRequestItemViewModel? item)
    {
        return item is not null
            && item.CanApproveOrReject
            && !IsBusy
            && !IsConfirmingRequestAction
            && Session.Auth.Permissions.CanManageDrawingAccess;
    }

    private void ShowApproveConfirmation(DrawingGrantRequestItemViewModel? item)
    {
        ShowRequestActionConfirmation(item, DrawingGrantRequestAction.Approve);
    }

    private void ShowRejectConfirmation(DrawingGrantRequestItemViewModel? item)
    {
        ShowRequestActionConfirmation(item, DrawingGrantRequestAction.Reject);
    }

    private void ShowRequestActionConfirmation(
        DrawingGrantRequestItemViewModel? item,
        DrawingGrantRequestAction action)
    {
        if (!CanActOnRequest(item))
        {
            return;
        }

        _pendingActionRequest = item;
        _pendingAction = action;
        ErrorMessage = string.Empty;
        StatusMessage = "요청 내용을 확인한 뒤 처리해 주세요.";
        RaisePendingActionProperties();
        RaiseCommandCanExecute();
    }

    private async Task ConfirmRequestActionAsync()
    {
        DrawingGrantRequestItemViewModel? item = _pendingActionRequest;
        DrawingGrantRequestAction action = _pendingAction;

        ClearPendingAction();

        if (action == DrawingGrantRequestAction.Approve)
        {
            await ApproveAsync(item);
            return;
        }

        if (action == DrawingGrantRequestAction.Reject)
        {
            await RejectAsync(item);
        }
    }

    private void CancelRequestAction()
    {
        ClearPendingAction();
        StatusMessage = "요청 처리를 취소했습니다.";
    }

    private void ClearPendingAction()
    {
        _pendingActionRequest = null;
        _pendingAction = DrawingGrantRequestAction.None;
        RaisePendingActionProperties();
        RaiseCommandCanExecute();
    }

    private static void ReplaceItems(
        ObservableCollection<DrawingGrantRequestItemViewModel> target,
        IReadOnlyList<DrawingAccessGrantItem> source,
        bool isIncoming)
    {
        target.Clear();
        foreach (DrawingAccessGrantItem item in source)
        {
            if (string.IsNullOrWhiteSpace(item.Id))
            {
                continue;
            }

            target.Add(new DrawingGrantRequestItemViewModel(item, isIncoming));
        }
    }

    private void RaiseListProperties()
    {
        OnPropertyChanged(nameof(IncomingCount));
        OnPropertyChanged(nameof(OutgoingCount));
        OnPropertyChanged(nameof(HasIncomingEmpty));
        OnPropertyChanged(nameof(HasOutgoingEmpty));
        RaiseCommandCanExecute();
    }

    private void RaiseCommandCanExecute()
    {
        (RefreshCommand as AsyncRelayCommand)?.RaiseCanExecuteChanged();
        (ApproveCommand as RelayCommand<DrawingGrantRequestItemViewModel>)?.RaiseCanExecuteChanged();
        (RejectCommand as RelayCommand<DrawingGrantRequestItemViewModel>)?.RaiseCanExecuteChanged();
        (ConfirmRequestActionCommand as RelayCommand)?.RaiseCanExecuteChanged();
        (CancelRequestActionCommand as RelayCommand)?.RaiseCanExecuteChanged();
    }

    private void RaisePendingActionProperties()
    {
        OnPropertyChanged(nameof(IsConfirmingRequestAction));
        OnPropertyChanged(nameof(PendingRequestActionTitle));
        OnPropertyChanged(nameof(PendingRequestActionMessage));
        OnPropertyChanged(nameof(PendingRequestActionSummary));
        OnPropertyChanged(nameof(PendingRequestActionPrimaryText));
    }

    private static string MapLoadError(ApiException exception)
    {
        return exception.StatusCode switch
        {
            HttpStatusCode.Unauthorized => "로그인이 만료되었습니다. 다시 로그인해 주세요.",
            HttpStatusCode.Forbidden => "승인 요청을 조회할 권한이 없습니다.",
            (HttpStatusCode)422 => "승인 요청 조회 조건이 올바르지 않습니다.",
            _ when (int)exception.StatusCode >= 500 => "서버 오류로 승인 요청을 조회하지 못했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "승인 요청을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."
        };
    }

    private static string MapActionError(string action, ApiException exception)
    {
        return exception.StatusCode switch
        {
            HttpStatusCode.Unauthorized => $"{action} 권한 확인을 위해 다시 로그인해 주세요.",
            HttpStatusCode.Forbidden => $"이 도면 공유 요청을 {action}할 권한이 없습니다.",
            HttpStatusCode.NotFound => "해당 승인 요청을 찾을 수 없습니다. 목록을 새로고침해 주세요.",
            HttpStatusCode.Conflict => $"이미 처리된 요청이라 {action}할 수 없습니다.",
            (HttpStatusCode)422 => $"{action} 요청 형식이 올바르지 않습니다.",
            _ when (int)exception.StatusCode >= 500 => $"서버 오류로 {action} 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.",
            _ => $"{action} 처리에 실패했습니다. 목록은 유지됩니다."
        };
    }

    private static void DispatchToUi(Action action)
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

    private enum DrawingGrantRequestAction
    {
        None,
        Approve,
        Reject
    }
}

public sealed class DrawingGrantRequestItemViewModel
{
    public DrawingGrantRequestItemViewModel(DrawingAccessGrantItem item, bool isIncoming)
    {
        ArgumentNullException.ThrowIfNull(item);

        GrantId = item.Id;
        DrawingId = item.DrawingId;
        GranteeUserId = item.GranteeUserId;
        RequestedBy = item.RequestedBy;
        ApproverUserId = item.ApproverUserId;
        Status = item.Status;
        Scope = item.Scope;
        RejectionReason = item.RejectionReason;
        IsIncoming = isIncoming;

        DrawingDisplay = string.IsNullOrWhiteSpace(DrawingId)
            ? "도면 정보 없음"
            : $"도면 ID: {DrawingId}";
        GranteeDisplay = UserDisplayName.Resolve(
            displayName: item.GranteeDisplayName,
            name: item.GranteeName,
            email: item.GranteeEmail,
            departmentName: item.GranteeDepartmentName,
            role: item.GranteeRole);
        RequesterDisplay = ResolveUserReferenceDisplay(RequestedBy);
        ApproverDisplay = ResolveUserReferenceDisplay(ApproverUserId);

        StatusLabel = ResolveStatusLabel(Status);
        ScopeLabel = ResolveScopeLabel(Scope);
        CreatedAtDisplay = FormatDate(item.CreatedAt);
        ExpiresAtDisplay = item.ExpiresAt.HasValue ? FormatDate(item.ExpiresAt.Value) : "만료일 없음";
        ProcessedAtDisplay = ResolveProcessedAt(item);
    }

    public string GrantId { get; }

    public string DrawingId { get; }

    public string GranteeUserId { get; }

    public string RequestedBy { get; }

    public string ApproverUserId { get; }

    public string Status { get; }

    public string Scope { get; }

    public string RejectionReason { get; }

    public bool IsIncoming { get; }

    public bool CanApproveOrReject =>
        string.Equals(Status, "PENDING_LEAD", StringComparison.OrdinalIgnoreCase)
        || string.Equals(Status, "PENDING_CHIEF", StringComparison.OrdinalIgnoreCase);

    public string DrawingDisplay { get; }

    public string GranteeDisplay { get; }

    public string RequesterDisplay { get; }

    public string ApproverDisplay { get; }

    public string StatusLabel { get; }

    public string ScopeLabel { get; }

    public string CreatedAtDisplay { get; }

    public string ExpiresAtDisplay { get; }

    public string ProcessedAtDisplay { get; }

    public string ActionHint => CanApproveOrReject
        ? "처리 대기 중인 요청입니다."
        : "이미 처리된 요청입니다.";

    private static string ResolveProcessedAt(DrawingAccessGrantItem item)
    {
        DateTime? value = item.ApprovedAt ?? item.RejectedAt ?? item.RevokedAt;
        return value.HasValue ? FormatDate(value.Value) : "처리 일시 없음";
    }

    private static string FormatDate(DateTime value)
    {
        return value == DateTime.MinValue
            ? "일시 정보 없음"
            : value.ToString("yyyy-MM-dd HH:mm");
    }

    private static string ResolveUserReferenceDisplay(string? value)
    {
        return UserDisplayName.Resolve(email: value, fallback: value);
    }

    private static string ResolveStatusLabel(string? status)
    {
        return status?.Trim().ToUpperInvariant() switch
        {
            "PENDING_LEAD" => "부서장 승인 대기",
            "PENDING_CHIEF" => "상위 승인 대기",
            "APPROVED" => "승인됨",
            "REJECTED" => "거절됨",
            "REVOKED" => "회수됨",
            null or "" => "상태 정보 없음",
            _ => status!
        };
    }

    private static string ResolveScopeLabel(string? scope)
    {
        return scope?.Trim().ToUpperInvariant() switch
        {
            "INTRA_TEAM" => "부서 내 공유",
            "CROSS_TEAM" => "부서 간 공유",
            "OWNER_SELF" => "소유자 직접 승인",
            null or "" => "범위 정보 없음",
            _ => scope!
        };
    }
}
