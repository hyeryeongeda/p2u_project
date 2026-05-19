using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Collections.Specialized;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Data;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Drawings;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.State;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

public class HomeViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IDrawingListService _drawingListService;
    private readonly IDrawingResultService? _drawingResultService;
    private readonly RelayCommand<DrawingListItem> _openDrawingCommand;
    private readonly RelayCommand<DrawingListItem> _openProcessingDetailCommand;
    private readonly RelayCommand _dismissToastCommand;
    private readonly RelayCommand _openUiFromToastCommand;
    private readonly RelayCommand _selectMineScopeCommand;
    private readonly RelayCommand _selectDepartmentScopeCommand;
    private readonly RelayCommand _toggleDrawingEditModeCommand;
    private readonly AsyncRelayCommand _deleteSelectedDrawingsCommand;

    private readonly ObservableCollection<DrawingListItem> _allItems = new();
    private readonly ObservableCollection<string> _selectedDrawingIds = new();
    private string _searchText = string.Empty;
    private DrawingSortMode _sortMode = DrawingSortMode.Latest;
    private DrawingScope _selectedDrawingScope = DrawingScope.Mine;
    private bool _isLoading;
    private bool _isOpeningDrawing;
    private bool _isDrawingEditMode;
    private bool _isDeletingDrawings;
    private bool _isUpdatingBulkSelection;
    private string _homeStatusMessage = string.Empty;
    private string _homeErrorMessage = string.Empty;

    // 처리 중인 도면 추적 / 완료 토스트 상태
    private DrawingListItem? _processingItem;
    private DrawingListItem? _toastItem;
    private bool _isToastVisible;
    private string _toastTitle = string.Empty;
    private string _toastSubtitle = string.Empty;

    public HomeViewModel(
        AppSession session,
        INavigationService navigationService,
        IDrawingListService drawingListService,
        IAuthTokenProvider authTokenProvider,
        INotificationService notificationService,
        IDrawingResultService? drawingResultService = null,
        bool isEmbedded = false)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _drawingListService = drawingListService ?? throw new ArgumentNullException(nameof(drawingListService));
        _drawingResultService = drawingResultService;
        IsEmbedded = isEmbedded;

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider, notificationService);

        DrawingsView = CollectionViewSource.GetDefaultView(_allItems);
        DrawingsView.Filter = FilterByText;
        ApplySortInternal();

        NewDrawingCommand = new RelayCommand(StartNewDrawing);
        SearchCommand = new RelayCommand(() => DrawingsView.Refresh());

        SortLatestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Latest);
        SortModifiedCommand = new RelayCommand(() => SortMode = DrawingSortMode.Modified);
        SortOldestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Oldest);

        _selectMineScopeCommand = new RelayCommand(() => SelectedDrawingScope = DrawingScope.Mine);
        SelectMineScopeCommand = _selectMineScopeCommand;

        _selectDepartmentScopeCommand = new RelayCommand(
            () => SelectedDrawingScope = DrawingScope.Department,
            () => Permissions.CanViewAccessibleDrawings);
        SelectDepartmentScopeCommand = _selectDepartmentScopeCommand;

        _openDrawingCommand = new RelayCommand<DrawingListItem>(
            item => _ = OpenDrawingAsync(item),
            item => item is not null && !IsLoading && !IsOpeningDrawing && !IsEditMode && !IsDeletingDrawings);
        OpenDrawingCommand = _openDrawingCommand;

        _openProcessingDetailCommand = new RelayCommand<DrawingListItem>(
            OpenProcessingDetail,
            item => item is not null && ShouldResumeStatusPolling(item));
        OpenProcessingDetailCommand = _openProcessingDetailCommand;

        _dismissToastCommand = new RelayCommand(DismissToast);
        DismissToastCommand = _dismissToastCommand;

        _openUiFromToastCommand = new RelayCommand(OpenUiFromToast, () => _toastItem is not null);
        OpenUiFromToastCommand = _openUiFromToastCommand;

        _toggleDrawingEditModeCommand = new RelayCommand(ToggleDrawingEditMode, () => !IsLoading && !IsDeletingDrawings);
        ToggleDrawingEditModeCommand = _toggleDrawingEditModeCommand;

        _deleteSelectedDrawingsCommand = new AsyncRelayCommand(DeleteSelectedDrawingsAsync, CanDeleteSelectedDrawings);
        DeleteSelectedDrawingsCommand = _deleteSelectedDrawingsCommand;

        // 업로드 직후 추가되는 "생성 중" 도면들을 실시간으로 목록에 반영.
        Session.Analysis.PendingDrawings.CollectionChanged += OnPendingDrawingsChanged;
    }

    public UserMenuContext UserMenu { get; }

    /// <summary>매니저 대시보드 탭 안에 임베드된 상태인지 여부. true 이면 자체 AppHeaderView 를 숨긴다.</summary>
    public bool IsEmbedded { get; }

    /// <summary>자체 헤더/AppHeader 를 표시할지 여부. XAML 바인딩 편의용(IsEmbedded 의 반대값).</summary>
    public bool ShowOwnChrome => !IsEmbedded;

    public ICollectionView DrawingsView { get; }

    public string SearchText
    {
        get => _searchText;
        set
        {
            if (SetProperty(ref _searchText, value))
            {
                DrawingsView.Refresh();
                OnPropertyChanged(nameof(ItemCountLabel));
                OnPropertyChanged(nameof(VisibleDrawingCount));
                OnPropertyChanged(nameof(IsDrawingListEmpty));
                OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
                OnPropertyChanged(nameof(BulkSelectionState));
                LogFilterTrace();
            }
        }
    }

    public DrawingSortMode SortMode
    {
        get => _sortMode;
        private set
        {
            if (SetProperty(ref _sortMode, value))
            {
                ApplySortInternal();
                OnPropertyChanged(nameof(IsLatestSort));
                OnPropertyChanged(nameof(IsModifiedSort));
                OnPropertyChanged(nameof(IsOldestSort));
            }
        }
    }

    public bool IsLatestSort => SortMode == DrawingSortMode.Latest;
    public bool IsModifiedSort => SortMode == DrawingSortMode.Modified;
    public bool IsOldestSort => SortMode == DrawingSortMode.Oldest;

    public DrawingScope SelectedDrawingScope
    {
        get => _selectedDrawingScope;
        private set
        {
            if (SetProperty(ref _selectedDrawingScope, value))
            {
                OnPropertyChanged(nameof(IsMineScope));
                OnPropertyChanged(nameof(IsDepartmentScope));
                _ = LoadAsync();
            }
        }
    }

    public bool IsMineScope => SelectedDrawingScope == DrawingScope.Mine;

    public bool IsDepartmentScope => SelectedDrawingScope == DrawingScope.Department;

    /// <summary>
    /// 현재 사용자의 권한 매트릭스. role 분기는 본 객체의 capability 플래그를 본다.
    /// AuthState.Permissions 의 단순 프록시로, 새 인스턴스로 갱신될 때 PropertyChanged 가 전파된다.
    /// </summary>
    public UserPermissions Permissions => Session.Auth.Permissions;

    /// <summary>"내가 작성한" / "부서/접근 가능한" 도면 범위 토글을 노출할지 여부.</summary>
    public bool HasDrawingScopeSelector => Permissions.CanViewAccessibleDrawings;

    public bool IsLoading
    {
        get => _isLoading;
        private set
        {
            if (SetProperty(ref _isLoading, value))
            {
                RaiseCommandState();
            }
        }
    }

    public bool IsOpeningDrawing
    {
        get => _isOpeningDrawing;
        private set
        {
            if (SetProperty(ref _isOpeningDrawing, value))
            {
                RaiseCommandState();
            }
        }
    }

    public bool IsEditMode
    {
        get => _isDrawingEditMode;
        set
        {
            if (SetProperty(ref _isDrawingEditMode, value))
            {
                if (value)
                {
                    HomeStatusMessage = string.Empty;
                    HomeErrorMessage = string.Empty;
                }
                else
                {
                    ClearDrawingSelection();
                }

                OnPropertyChanged(nameof(DrawingEditModeButtonText));
                OnPropertyChanged(nameof(EditModeButtonText));
                OnPropertyChanged(nameof(CanShowDrawingDeleteButton));
                RaiseCommandState();
            }
        }
    }

    public bool IsDeletingDrawings
    {
        get => _isDeletingDrawings;
        private set
        {
            if (SetProperty(ref _isDeletingDrawings, value))
            {
                RaiseCommandState();
            }
        }
    }

    public string DrawingEditModeButtonText => IsEditMode ? "취소" : "편집";

    public string EditModeButtonText => IsEditMode ? "취소" : "편집";

    public bool CanShowDrawingDeleteButton => IsEditMode;

    public IReadOnlyList<string> SelectedDrawingIds => _selectedDrawingIds;

    public int SelectedDrawingCount => _selectedDrawingIds.Count;

    public int SelectedCount => SelectedDrawingCount;

    public bool HasSelectedDrawings => SelectedDrawingCount > 0;

    public bool IsAllVisibleDrawingsSelected
    {
        get
        {
            List<DrawingListItem> visibleItems = GetVisibleDrawingItems().ToList();
            return visibleItems.Count > 0 && visibleItems.All(item => item.IsSelectedForDeletion);
        }
        set
        {
            if (IsAllVisibleDrawingsSelected == value)
            {
                return;
            }

            _isUpdatingBulkSelection = true;
            try
            {
                foreach (DrawingListItem item in GetVisibleDrawingItems())
                {
                    item.IsSelectedForDeletion = value;
                }
            }
            finally
            {
                _isUpdatingBulkSelection = false;
            }

            RebuildSelectedDrawingIds();
            OnPropertyChanged();
        }
    }

    public bool? BulkSelectionState
    {
        get
        {
            List<DrawingListItem> visibleItems = GetVisibleDrawingItems().ToList();
            if (visibleItems.Count == 0)
            {
                return false;
            }

            int selectedCount = visibleItems.Count(item => item.IsSelectedForDeletion);
            if (selectedCount == 0)
            {
                return false;
            }

            return selectedCount == visibleItems.Count ? true : null;
        }
        set
        {
            bool shouldSelectAll = value == true;

            _isUpdatingBulkSelection = true;
            try
            {
                foreach (DrawingListItem item in GetVisibleDrawingItems())
                {
                    item.IsSelectedForDeletion = shouldSelectAll;
                }
            }
            finally
            {
                _isUpdatingBulkSelection = false;
            }

            RebuildSelectedDrawingIds();
            OnPropertyChanged();
            OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
        }
    }

    public string HomeStatusMessage
    {
        get => _homeStatusMessage;
        private set
        {
            if (SetProperty(ref _homeStatusMessage, value))
            {
                OnPropertyChanged(nameof(HasHomeStatusMessage));
            }
        }
    }

    public bool HasHomeStatusMessage => !string.IsNullOrWhiteSpace(HomeStatusMessage);

    public string HomeErrorMessage
    {
        get => _homeErrorMessage;
        private set
        {
            if (SetProperty(ref _homeErrorMessage, value))
            {
                OnPropertyChanged(nameof(HasHomeErrorMessage));
            }
        }
    }

    public bool HasHomeErrorMessage => !string.IsNullOrWhiteSpace(HomeErrorMessage);

    public bool IsDrawingListEmpty => DrawingsView.Cast<object>().Count() == 0;

    public int VisibleDrawingCount => DrawingsView.Cast<object>().Count();

    public string ItemCountLabel
    {
        get
        {
            int count = DrawingsView.Cast<object>().Count();
            return $"{count}개 · 정렬";
        }
    }

    /// <summary>완료 토스트 노출 여부.</summary>
    public bool IsToastVisible
    {
        get => _isToastVisible;
        private set => SetProperty(ref _isToastVisible, value);
    }

    /// <summary>토스트 제목(예: "CDU-02 Rev.4 완료").</summary>
    public string ToastTitle
    {
        get => _toastTitle;
        private set => SetProperty(ref _toastTitle, value);
    }

    /// <summary>토스트 부제(예: "정확도 100% · 201개 심볼 · UI 자동 생성 완료").</summary>
    public string ToastSubtitle
    {
        get => _toastSubtitle;
        private set => SetProperty(ref _toastSubtitle, value);
    }

    public ICommand NewDrawingCommand { get; }
    public ICommand SearchCommand { get; }

    public ICommand SortLatestCommand { get; }
    public ICommand SortModifiedCommand { get; }
    public ICommand SortOldestCommand { get; }
    public ICommand SelectMineScopeCommand { get; }
    public ICommand SelectDepartmentScopeCommand { get; }

    public ICommand OpenDrawingCommand { get; }

    /// <summary>"생성 중" 배지 클릭 시 진행 상세 화면으로 이동.</summary>
    public ICommand OpenProcessingDetailCommand { get; }

    /// <summary>완료 토스트 - "나중에" 버튼: 토스트만 닫는다.</summary>
    public ICommand DismissToastCommand { get; }

    /// <summary>완료 토스트 - "UI 열기" 버튼: 결과 화면으로 즉시 이동.</summary>
    public ICommand OpenUiFromToastCommand { get; }

    public ICommand ToggleDrawingEditModeCommand { get; }

    public ICommand DeleteSelectedDrawingsCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.Workflow.NavigateTo(WorkflowStep.Home);
        UserMenu.Refresh();
        RefreshRoleState();
        SyncProcessingStateFromSession();

        // 백그라운드에서 분석이 완료되어 토스트가 큐잉돼 있으면 이번 진입에서 소비한다.
        TryConsumePendingCompletionToast();

        _ = LoadAsync();
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(AnalysisState.IsAnalyzing)
            or nameof(AnalysisState.AnalysisStage)
            or nameof(AnalysisState.AnalysisResult)
            or nameof(WorkflowState.CurrentDrawingItem)
            or nameof(AnalysisState.AnalysisProgress)
            or nameof(NotificationState.StatusMessage))
        {
            SyncProcessingStateFromSession();
        }

        if (e.PropertyName == nameof(AuthState.CurrentUserRole)
            || e.PropertyName == nameof(AuthState.Permissions))
        {
            RefreshRoleState();
        }

        // 백그라운드 분석이 막 완료된 직후. HomeView 가 활성 상태라면 그 자리에서 토스트를 띄운다.
        // 비활성 상태(다른 화면) 라면 다음 OnNavigatedTo 에서 소비된다.
        if (e.PropertyName == nameof(NotificationState.PendingCompletionToast))
        {
            TryConsumePendingCompletionToast();
        }
    }

    private async Task LoadAsync()
    {
        if (IsLoading)
        {
            return;
        }

        IsLoading = true;
        HomeErrorMessage = string.Empty;

        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(10));
            IReadOnlyList<DrawingListItem> items = await _drawingListService.GetDrawingsAsync(SelectedDrawingScope, cts.Token);

            ClearDrawingItems();
            ClearDrawingSelection();
            ReconcileResolvedPendingDrawings(items);

            // 1) 업로드 직후 진입한 "생성 중" 로컬 도면을 먼저 prepend.
            //    (서버 응답이 늦어도 사용자에겐 즉시 보이도록.)
            foreach (DrawingListItem pending in Session.Analysis.PendingDrawings)
            {
                if (pending.Scope == SelectedDrawingScope
                    && IsMergeablePendingDrawing(pending)
                    && ShouldIncludeForSelectedScope(pending))
                {
                    AddDrawingItem(pending);
                }
            }

            // 2) 백엔드에서 받아온 도면 목록을 추가. PendingDrawings 와 Id 가 겹치면 백엔드 항목은 스킵.
            HashSet<string> pendingIds = Session.Analysis.PendingDrawings
                .Select(p => p.Id)
                .Where(id => !string.IsNullOrWhiteSpace(id))
                .ToHashSet(StringComparer.OrdinalIgnoreCase);

            foreach (DrawingListItem item in items)
            {
                if (!string.IsNullOrWhiteSpace(item.Id) && pendingIds.Contains(item.Id))
                {
                    continue;
                }
                if (ShouldIncludeForSelectedScope(item))
                {
                    AddDrawingItem(item);
                }
            }

            RenderDiagnosticsLogger.LogDrawingListMergeTrace(
                serverItemCount: items.Count,
                pendingItemCount: Session.Analysis.PendingDrawings.Count,
                mergedItemCount: _allItems.Count,
                localItemCount: _allItems.Count(IsLocalDrawing),
                selectedScope: SelectedDrawingScope.ToString());

            ApplySortInternal();
            OnPropertyChanged(nameof(ItemCountLabel));
            OnPropertyChanged(nameof(VisibleDrawingCount));
            OnPropertyChanged(nameof(IsDrawingListEmpty));
            OnPropertyChanged(nameof(BulkSelectionState));
            LogFilterTrace();
            HomeStatusMessage = string.Empty;

            // 목록을 다시 로드한 직후에도 세션의 처리 중 상태가 있으면 즉시 반영.
            SyncProcessingStateFromSession();
            await RefreshProcessingProgressFromStatusAsync(cts.Token);
        }
        catch (Exception ex)
        {
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = $"Failed to load drawings. {ex.Message}";
        }
        finally
        {
            IsLoading = false;
        }
    }

    /// <summary>
    /// 업로드 화면에서 PendingDrawings 에 새 항목이 추가되면 즉시 _allItems 상단에 반영한다.
    /// (사용자가 업로드 후 대시보드로 돌아왔을 때 새 도면이 즉시 보이게 함.)
    /// </summary>
    private void OnPendingDrawingsChanged(object? sender, NotifyCollectionChangedEventArgs e)
    {
        if (e.Action == NotifyCollectionChangedAction.Add && e.NewItems is not null)
        {
            foreach (DrawingListItem newItem in e.NewItems.OfType<DrawingListItem>())
            {
                if (newItem.Scope != SelectedDrawingScope
                    || !IsMergeablePendingDrawing(newItem)
                    || !ShouldIncludeForSelectedScope(newItem))
                {
                    continue;
                }

                // 이미 같은 Id 가 _allItems 에 있으면 스킵(중복 방지).
                bool alreadyPresent = !string.IsNullOrWhiteSpace(newItem.Id)
                    && _allItems.Any(existing => string.Equals(existing.Id, newItem.Id, StringComparison.OrdinalIgnoreCase));

                if (!alreadyPresent)
                {
                    InsertDrawingItem(0, newItem);
                }
            }

            DrawingsView.Refresh();
            OnPropertyChanged(nameof(ItemCountLabel));
            OnPropertyChanged(nameof(VisibleDrawingCount));
            OnPropertyChanged(nameof(IsDrawingListEmpty));
            OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
            OnPropertyChanged(nameof(BulkSelectionState));

            // 새로 들어온 pending 항목이 처리 중일 가능성이 높으므로 세션 동기화 재실행.
            SyncProcessingStateFromSession();
        }
        else if (e.Action == NotifyCollectionChangedAction.Remove && e.OldItems is not null)
        {
            foreach (DrawingListItem removed in e.OldItems.OfType<DrawingListItem>())
            {
                RemoveDrawingItem(removed);
            }

            DrawingsView.Refresh();
            OnPropertyChanged(nameof(ItemCountLabel));
            OnPropertyChanged(nameof(VisibleDrawingCount));
            OnPropertyChanged(nameof(IsDrawingListEmpty));
            OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
            OnPropertyChanged(nameof(BulkSelectionState));
        }
    }

    private void ReconcileResolvedPendingDrawings(IReadOnlyList<DrawingListItem> serverItems)
    {
        HashSet<string> serverIds = serverItems
            .Select(item => item.Id)
            .Where(id => !string.IsNullOrWhiteSpace(id) && Guid.TryParse(id, out _))
            .ToHashSet(StringComparer.OrdinalIgnoreCase);

        List<DrawingListItem> resolvedItems = Session.Analysis.PendingDrawings
            .Where(item =>
                (IsLocalId(item.Id) && (DrawingStatusMapper.IsCompleted(item.Status) || DrawingStatusMapper.IsUploaded(item.Status)))
                || (!item.IsProcessing
                    && !string.IsNullOrWhiteSpace(item.Id)
                    && Guid.TryParse(item.Id, out _)
                    && serverIds.Contains(item.Id)))
            .ToList();

        foreach (DrawingListItem item in resolvedItems)
        {
            Session.Analysis.PendingDrawings.Remove(item);
        }
    }

    private async Task RefreshProcessingProgressFromStatusAsync(CancellationToken cancellationToken)
    {
        foreach (DrawingListItem item in _allItems.Where(ShouldResumeStatusPolling).ToArray())
        {
            int beforeProgress = item.Progress;
            string beforeStatus = item.Status;

            if (TryApplySessionProgress(item))
            {
                RenderDiagnosticsLogger.LogDashboardStatusRefreshTrace(
                    item.Id,
                    beforeProgress,
                    item.Progress,
                    item.Progress,
                    beforeStatus,
                    item.Status,
                    "session-sync");
                continue;
            }

            if (!Guid.TryParse(item.Id, out _))
            {
                continue;
            }

            try
            {
                DrawingStatusSnapshot? snapshot = await _drawingListService.GetDrawingStatusAsync(item.Id, cancellationToken);
                if (snapshot is null)
                {
                    RenderDiagnosticsLogger.LogDashboardStatusRefreshTrace(
                        item.Id,
                        beforeProgress,
                        null,
                        item.Progress,
                        beforeStatus,
                        item.Status,
                        "status-unavailable");
                    continue;
                }

                string statusForDisplay = string.IsNullOrWhiteSpace(snapshot.Status)
                    ? item.Status
                    : snapshot.Status;

                if (!string.IsNullOrWhiteSpace(snapshot.Status))
                {
                    item.Status = snapshot.Status;
                }

                item.Progress = ResolveDisplayProgress(
                    statusForDisplay,
                    snapshot.Progress,
                    item.Progress);
                if (DrawingStatusMapper.IsProcessing(statusForDisplay)
                    || DrawingStatusMapper.IsUploaded(statusForDisplay))
                {
                    item.CurrentStepText = ResolveStageLabel(
                        AnalysisProgressStage.Analyzing,
                        snapshot.ProgressStep);
                }

                RenderDiagnosticsLogger.LogDashboardStatusRefreshTrace(
                    item.Id,
                    beforeProgress,
                    snapshot.Progress,
                    item.Progress,
                    beforeStatus,
                    item.Status,
                    "status-refetch");
            }
            catch (OperationCanceledException)
            {
                RenderDiagnosticsLogger.LogDashboardStatusRefreshTrace(
                    item.Id,
                    beforeProgress,
                    null,
                    item.Progress,
                    beforeStatus,
                    item.Status,
                    "status-refetch-cancelled");
            }
            catch (Exception ex)
            {
                RenderDiagnosticsLogger.LogDashboardStatusRefreshTrace(
                    item.Id,
                    beforeProgress,
                    null,
                    item.Progress,
                    beforeStatus,
                    item.Status,
                    $"status-refetch-failed:{ex.GetType().Name}");
            }
        }
    }

    private bool TryApplySessionProgress(DrawingListItem item)
    {
        DrawingListItem? sessionItem = Session.Workflow.CurrentDrawingItem;
        if (sessionItem is null
            || string.IsNullOrWhiteSpace(item.Id)
            || !string.Equals(item.Id, sessionItem.Id, StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        string statusForDisplay = item.Status;
        if (IsProcessingDisplayStage(Session.Analysis.AnalysisStage))
        {
            statusForDisplay = DrawingStatusMapper.ToApiValue(DrawingStatus.Processing);
            item.Status = statusForDisplay;
            item.CurrentStepText = ResolveStageLabel(
                Session.Analysis.AnalysisStage,
                Session.Analysis.AnalysisProgressStep);
        }

        item.Progress = ResolveDisplayProgress(
            statusForDisplay,
            Session.Analysis.AnalysisProgress,
            item.Progress);

        return true;
    }

    private static int ResolveDisplayProgress(string? status, int? progress, int currentProgress)
    {
        int nextProgress = DrawingProgressNormalizer.NormalizeDisplayProgress(status, progress);
        return progress.HasValue && nextProgress > 0
            ? DrawingProgressNormalizer.PreserveNonDecreasingProgress(status, currentProgress, nextProgress)
            : nextProgress;
    }

    protected override void DisposeCore()
    {
        Session.Analysis.PendingDrawings.CollectionChanged -= OnPendingDrawingsChanged;
        foreach (DrawingListItem item in _allItems)
        {
            item.PropertyChanged -= OnDrawingItemPropertyChanged;
        }
        base.DisposeCore();
    }

    private void AddDrawingItem(DrawingListItem item)
    {
        item.PropertyChanged -= OnDrawingItemPropertyChanged;
        item.PropertyChanged += OnDrawingItemPropertyChanged;
        _allItems.Add(item);
    }

    private void InsertDrawingItem(int index, DrawingListItem item)
    {
        item.PropertyChanged -= OnDrawingItemPropertyChanged;
        item.PropertyChanged += OnDrawingItemPropertyChanged;
        _allItems.Insert(index, item);
    }

    private void RemoveDrawingItem(DrawingListItem item)
    {
        item.PropertyChanged -= OnDrawingItemPropertyChanged;
        _allItems.Remove(item);
        RemoveSelectedDrawingId(item.Id);
    }

    private void ClearDrawingItems()
    {
        foreach (DrawingListItem item in _allItems)
        {
            item.PropertyChanged -= OnDrawingItemPropertyChanged;
        }

        _allItems.Clear();
    }

    private void OnDrawingItemPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName != nameof(DrawingListItem.IsSelectedForDeletion)
            || sender is not DrawingListItem item)
        {
            return;
        }

        if (item.IsSelectedForDeletion)
        {
            AddSelectedDrawingId(item.Id);
        }
        else
        {
            RemoveSelectedDrawingId(item.Id);
        }

        if (!_isUpdatingBulkSelection)
        {
            OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
            OnPropertyChanged(nameof(BulkSelectionState));
        }
    }

    private void AddSelectedDrawingId(string id)
    {
        if (string.IsNullOrWhiteSpace(id)
            || _selectedDrawingIds.Any(value => string.Equals(value, id, StringComparison.OrdinalIgnoreCase)))
        {
            return;
        }

        _selectedDrawingIds.Add(id);
        RaiseSelectionStateChanged();
    }

    private void RemoveSelectedDrawingId(string id)
    {
        if (string.IsNullOrWhiteSpace(id))
        {
            return;
        }

        string? existing = _selectedDrawingIds.FirstOrDefault(value => string.Equals(value, id, StringComparison.OrdinalIgnoreCase));
        if (existing is null)
        {
            return;
        }

        _selectedDrawingIds.Remove(existing);
        RaiseSelectionStateChanged();
    }

    private void ClearDrawingSelection()
    {
        foreach (DrawingListItem item in _allItems.Where(item => item.IsSelectedForDeletion).ToList())
        {
            item.IsSelectedForDeletion = false;
        }

        if (_selectedDrawingIds.Count == 0)
        {
            RaiseSelectionStateChanged();
            return;
        }

        _selectedDrawingIds.Clear();
        RaiseSelectionStateChanged();
    }

    private void RebuildSelectedDrawingIds()
    {
        _selectedDrawingIds.Clear();
        foreach (DrawingListItem item in _allItems.Where(item => item.IsSelectedForDeletion))
        {
            if (!string.IsNullOrWhiteSpace(item.Id)
                && !_selectedDrawingIds.Any(value => string.Equals(value, item.Id, StringComparison.OrdinalIgnoreCase)))
            {
                _selectedDrawingIds.Add(item.Id);
            }
        }

        RaiseSelectionStateChanged();
    }

    private void RaiseSelectionStateChanged()
    {
        OnPropertyChanged(nameof(SelectedDrawingIds));
        OnPropertyChanged(nameof(SelectedDrawingCount));
        OnPropertyChanged(nameof(SelectedCount));
        OnPropertyChanged(nameof(HasSelectedDrawings));
        OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
        OnPropertyChanged(nameof(BulkSelectionState));
        _deleteSelectedDrawingsCommand.RaiseCanExecuteChanged();
    }

    private IEnumerable<DrawingListItem> GetVisibleDrawingItems()
    {
        return DrawingsView.Cast<object>().OfType<DrawingListItem>();
    }

    private bool FilterByText(object obj)
    {
        if (obj is not DrawingListItem item)
        {
            return false;
        }

        if (string.IsNullOrWhiteSpace(_searchText))
        {
            return true;
        }

        string search = _searchText.Trim();
        return item.Title.Contains(search, StringComparison.OrdinalIgnoreCase)
            || item.DisplayAuthorLabel.Contains(search, StringComparison.OrdinalIgnoreCase);
    }

    private bool ShouldIncludeForSelectedScope(DrawingListItem item)
    {
        if (SelectedDrawingScope == DrawingScope.Department)
        {
            return ShouldIncludeForDepartmentScope(item);
        }

        return ShouldIncludeForMineScope(item);
    }

    private bool ShouldIncludeForMineScope(DrawingListItem item)
    {
        if (IsLocalDrawing(item))
        {
            return item.Scope == DrawingScope.Mine;
        }

        if (IsOwnedByCurrentUser(item))
        {
            return true;
        }

        if (!HasCurrentUserId() || !HasOwnerId(item))
        {
            return item.Scope == DrawingScope.Mine;
        }

        return false;
    }

    private bool ShouldIncludeForDepartmentScope(DrawingListItem item)
    {
        if (IsLocalDrawing(item) || IsOwnedByCurrentUser(item))
        {
            return false;
        }

        if (!HasCurrentUserId() || !HasOwnerId(item))
        {
            return item.Scope == DrawingScope.Department;
        }

        // Visible-scope API responses may omit or mislabel scope; owner id keeps the fallback narrow.
        return true;
    }

    private bool IsOwnedByCurrentUser(DrawingListItem item)
    {
        string? currentUserId = Session.Auth.CurrentUserId;
        return !string.IsNullOrWhiteSpace(currentUserId)
            && !string.IsNullOrWhiteSpace(item.OwnerId)
            && string.Equals(item.OwnerId.Trim(), currentUserId.Trim(), StringComparison.OrdinalIgnoreCase);
    }

    private bool HasCurrentUserId()
    {
        return !string.IsNullOrWhiteSpace(Session.Auth.CurrentUserId);
    }

    private static bool HasOwnerId(DrawingListItem item)
    {
        return !string.IsNullOrWhiteSpace(item.OwnerId);
    }

    private void LogFilterTrace()
    {
        string search = _searchText.Trim();
        List<(string Id, string Title, string Reason)> removedItems = _allItems
            .Where(item => !FilterByText(item))
            .Select(item => (
                item.Id,
                item.Title,
                string.IsNullOrWhiteSpace(search) ? "unknown" : "search"))
            .Take(20)
            .ToList();
        int visibleCount = DrawingsView.Cast<object>().Count();

        RenderDiagnosticsLogger.LogDrawingListFilterTrace(
            beforeFilterCount: _allItems.Count,
            afterFilterCount: visibleCount,
            removedItems: removedItems,
            selectedScope: SelectedDrawingScope.ToString(),
            searchKeyword: search,
            visibleFinalCount: visibleCount);
    }

    private void RefreshRoleState()
    {
        if (!Permissions.CanViewAccessibleDrawings && SelectedDrawingScope == DrawingScope.Department)
        {
            SelectedDrawingScope = DrawingScope.Mine;
        }

        OnPropertyChanged(nameof(Permissions));
        OnPropertyChanged(nameof(HasDrawingScopeSelector));
        _selectDepartmentScopeCommand.RaiseCanExecuteChanged();
    }

    private void ApplySortInternal()
    {
        DrawingsView.SortDescriptions.Clear();
        switch (SortMode)
        {
            case DrawingSortMode.Latest:
                DrawingsView.SortDescriptions.Add(new SortDescription(nameof(DrawingListItem.CreatedAt), ListSortDirection.Descending));
                break;
            case DrawingSortMode.Modified:
                DrawingsView.SortDescriptions.Add(new SortDescription(nameof(DrawingListItem.ModifiedAt), ListSortDirection.Descending));
                break;
            case DrawingSortMode.Oldest:
                DrawingsView.SortDescriptions.Add(new SortDescription(nameof(DrawingListItem.CreatedAt), ListSortDirection.Ascending));
                break;
        }

        DrawingsView.Refresh();
        OnPropertyChanged(nameof(ItemCountLabel));
        OnPropertyChanged(nameof(VisibleDrawingCount));
        OnPropertyChanged(nameof(IsDrawingListEmpty));
        OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
        OnPropertyChanged(nameof(BulkSelectionState));
    }

    private void StartNewDrawing()
    {
        Session.BeginNewWorkflow();
        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void ToggleDrawingEditMode()
    {
        if (IsEditMode)
        {
            EndDrawingEditMode();
            return;
        }

        IsEditMode = true;
        HomeStatusMessage = string.Empty;
        HomeErrorMessage = string.Empty;
    }

    private void EndDrawingEditMode()
    {
        IsEditMode = false;
    }

    private bool CanDeleteSelectedDrawings()
    {
        return IsEditMode
            && HasSelectedDrawings
            && !IsLoading
            && !IsOpeningDrawing
            && !IsDeletingDrawings;
    }

    private async Task DeleteSelectedDrawingsAsync()
    {
        if (!CanDeleteSelectedDrawings())
        {
            return;
        }

        string[] selectedIds = _selectedDrawingIds.ToArray();
        MessageBoxResult result = MessageBox.Show(
            Application.Current?.MainWindow,
            $"선택한 {selectedIds.Length}개 도면을 삭제하시겠습니까?",
            "도면 삭제",
            MessageBoxButton.OKCancel,
            MessageBoxImage.Warning);

        if (result != MessageBoxResult.OK)
        {
            EndDrawingEditMode();
            return;
        }

        IsDeletingDrawings = true;
        HomeStatusMessage = "선택한 도면을 삭제하는 중입니다...";
        HomeErrorMessage = string.Empty;

        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(30));
            foreach (string drawingId in selectedIds)
            {
                await _drawingListService.DeleteDrawingAsync(drawingId, cts.Token);
            }

            foreach (DrawingListItem item in _allItems
                         .Where(item => selectedIds.Contains(item.Id, StringComparer.OrdinalIgnoreCase))
                         .ToList())
            {
                RemoveDrawingItem(item);
            }

            HomeStatusMessage = $"{selectedIds.Length}개 도면을 삭제했습니다.";
            OnPropertyChanged(nameof(ItemCountLabel));
            OnPropertyChanged(nameof(VisibleDrawingCount));
            OnPropertyChanged(nameof(IsDrawingListEmpty));
            DrawingsView.Refresh();
            OnPropertyChanged(nameof(IsAllVisibleDrawingsSelected));
            OnPropertyChanged(nameof(BulkSelectionState));
            EndDrawingEditMode();
        }
        catch (OperationCanceledException)
        {
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = "도면 삭제 시간이 초과되었습니다. 다시 시도해 주세요.";
        }
        catch (Exception ex)
        {
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = $"도면 삭제에 실패했습니다. {ex.Message}";
        }
        finally
        {
            IsDeletingDrawings = false;
        }
    }

    private async Task OpenDrawingAsync(DrawingListItem? item)
    {
        if (item is null)
        {
            return;
        }

        if (_drawingResultService is not { } drawingResultService)
        {
            OpenMockDrawing(item);
            return;
        }

        await OpenRealDrawingAsync(item, drawingResultService);
    }

    private async Task OpenRealDrawingAsync(
        DrawingListItem item,
        IDrawingResultService drawingResultService)
    {
        if (IsOpeningDrawing)
        {
            return;
        }

        if (!Guid.TryParse(item.Id, out _))
        {
            RenderDiagnosticsLogger.LogAnalysisFlowTrace(
                "dashboard-open",
                item,
                "none",
                willCallUpload: false,
                willCallRun: false,
                willPollStatus: false,
                willFetchResult: false,
                navigationTarget: nameof(HomeViewModel),
                reason: "invalid-or-local-id");
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = "This drawing cannot be opened from the real API because its id is not a valid server drawing id.";
            return;
        }

        if (ShouldResumeStatusPolling(item))
        {
            OpenExistingProcessingDrawing(item, "dashboard-open-status");
            return;
        }

        if (DrawingStatusMapper.IsFailed(item.Status))
        {
            OpenExistingFailedDrawing(item);
            return;
        }

        if (!CanRequestResult(item))
        {
            RenderDiagnosticsLogger.LogAnalysisFlowTrace(
                "dashboard-open",
                item,
                "none",
                willCallUpload: false,
                willCallRun: false,
                willPollStatus: false,
                willFetchResult: false,
                navigationTarget: nameof(HomeViewModel),
                reason: "unsupported-status");
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = $"'{item.Title}' is not ready yet. Current status: {item.Status}.";
            return;
        }

        IsOpeningDrawing = true;
        HomeStatusMessage = $"Opening '{item.Title}'...";
        HomeErrorMessage = string.Empty;

        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(30));
            DrawingFile drawingFile = CreateDrawingFile(item);
            RenderDiagnosticsLogger.LogAnalysisFlowTrace(
                "open-completed",
                item,
                "GET /api/v1/drawings/{id}/result?filter=true",
                willCallUpload: false,
                willCallRun: false,
                willPollStatus: false,
                willFetchResult: true,
                navigationTarget: nameof(ResultReviewViewModel),
                reason: "completed-existing-drawing");
            AnalysisResult analysisResult = await drawingResultService.GetAnalysisResultAsync(item.Id, cts.Token);

            Session.Workflow.AttachDrawingItem(item);
            Session.Workflow.SelectFile(drawingFile);
            Session.ResetResults();
            // 이미 완료된 도면 결과를 로드해 결과 화면으로 직행하는 케이스 — 완료 상태로 atomic 전이.
            Session.Analysis.CompleteAnalysis(analysisResult);
            Session.Notifications.SetStatus($"{item.Title} analysis result loaded.");
            Session.Notifications.ClearTransient();
            Session.Workflow.NavigateTo(WorkflowStep.ResultReview);

            HomeStatusMessage = string.Empty;
            _navigationService.NavigateTo<ResultReviewViewModel>();
        }
        catch (OperationCanceledException)
        {
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = "Opening the drawing timed out. Please try again.";
        }
        catch (Exception ex)
        {
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = BuildOpenErrorMessage(ex);
        }
        finally
        {
            IsOpeningDrawing = false;
        }
    }

    private void OpenMockDrawing(DrawingListItem item)
    {
        DrawingFile drawingFile = CreateDrawingFile(item);

        Session.Workflow.AttachDrawingItem(item);
        Session.Workflow.SelectFile(drawingFile);
        Session.ResetResults();
        // Mock 결과 로드 후 결과 화면으로 직행. CompleteAnalysis 가 Progress=100/Stage=Completed/Analyzing=false 까지 한 번에 처리.
        Session.Analysis.CompleteAnalysis(MockAnalysisService.CreateMockResult(
            drawingFile,
            requestedSceneName: item.SceneFileName));
        Session.Notifications.SetStatus($"{item.Title} mock analysis result loaded.");
        Session.Notifications.ClearTransient();
        Session.Workflow.NavigateTo(WorkflowStep.ResultReview);

        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    /// <summary>
    /// 세션 상태(IsAnalyzing/AnalysisStage/AnalysisResult/CurrentDrawingItem)를 보고
    /// 도면 목록 아이템의 Status 와 완료 토스트 노출 상태를 동기화한다.
    /// </summary>
    private void SyncProcessingStateFromSession()
    {
        DrawingListItem? sessionItem = Session.Workflow.CurrentDrawingItem;
        DrawingListItem? listItem = sessionItem is null
            ? null
            : _allItems.FirstOrDefault(i =>
                !string.IsNullOrWhiteSpace(i.Id)
                && string.Equals(i.Id, sessionItem.Id, StringComparison.OrdinalIgnoreCase));

        // "처리 중" 의 단일한 신호로 IsAnalyzing 만 사용한다.
        // (AnalysisStage 의 기본값이 Preparing 이라 stage 만 보면 앱 시작 직후에도 처리 중으로 오인될 수 있다.)
        bool isInProgress = Session.Analysis.IsAnalyzing;

        // 1) 처리 진입: 세션이 처리 중 상태이고 목록에 매칭되는 행이 있으면 마킹.
        if (isInProgress && listItem is not null)
        {
            // 처리 중인 아이템이 바뀌었다면 이전 마킹 해제.
            if (_processingItem is not null && !ReferenceEquals(_processingItem, listItem))
            {
                _processingItem.Status = string.Empty;
                _processingItem.Progress = 0;
                _processingItem.CurrentStepText = string.Empty;
            }
            listItem.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Processing);
            // 진행률/단계 텍스트를 카드 내부에 노출하기 위해 세션 상태를 복사.
            listItem.Progress = ResolveDisplayProgress(
                listItem.Status,
                Session.Analysis.AnalysisProgress,
                listItem.Progress);
            listItem.CurrentStepText = ResolveStageLabel(
                Session.Analysis.AnalysisStage,
                Session.Analysis.AnalysisProgressStep);
            _processingItem = listItem;
            _openProcessingDetailCommand.RaiseCanExecuteChanged();
            return;
        }

        // 2) 처리 완료: 직전까지 처리 중이던 아이템이 있고 결과가 도착한 경우.
        //    카드 상태만 완료로 갱신한다. 토스트 노출은 AnalysisRunner 가 세팅하는
        //    Notifications.PendingCompletionToast 를 통해 별도 경로(TryConsumePendingCompletionToast) 에서 처리한다.
        if (!isInProgress
            && _processingItem is not null
            && Session.Analysis.AnalysisStage == AnalysisProgressStage.Completed
            && Session.Analysis.AnalysisResult is not null)
        {
            DrawingListItem completed = _processingItem;
            completed.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Completed);
            completed.Progress = 100;
            completed.CurrentStepText = string.Empty;

            _processingItem = null;
            _openProcessingDetailCommand.RaiseCanExecuteChanged();
            return;
        }

        // 3) 처리 실패: Failed 단계로 전환된 경우.
        if (!isInProgress
            && _processingItem is not null
            && Session.Analysis.AnalysisStage == AnalysisProgressStage.Failed)
        {
            _processingItem.Status = DrawingStatusMapper.ToApiValue(DrawingStatus.Failed);
            _processingItem.Progress = 0;
            _processingItem.CurrentStepText = "처리 실패";
            _processingItem = null;
            _openProcessingDetailCommand.RaiseCanExecuteChanged();
            return;
        }

        // 4) 그 외(취소 등)에는 마킹 해제만 수행.
        if (!isInProgress && _processingItem is not null)
        {
            _processingItem.Status = string.Empty;
            _processingItem.Progress = 0;
            _processingItem.CurrentStepText = string.Empty;
            _processingItem = null;
            _openProcessingDetailCommand.RaiseCanExecuteChanged();
        }
    }

    /// <summary>
    /// AnalysisStage → 카드 내부에 표시할 한글 단계 라벨 매핑.
    /// </summary>
    private static bool IsProcessingDisplayStage(AnalysisProgressStage stage)
    {
        return stage is AnalysisProgressStage.Preparing
            or AnalysisProgressStage.Uploading
            or AnalysisProgressStage.RequestingAnalysis
            or AnalysisProgressStage.Analyzing
            or AnalysisProgressStage.LoadingResult;
    }

    private static string ResolveStageLabel(AnalysisProgressStage stage, string? progressStep = null)
    {
        if (!string.IsNullOrWhiteSpace(progressStep))
        {
            return AnalysisProgressStepMapper.ResolveDashboardText(progressStep, stage);
        }

        return stage switch
        {
            AnalysisProgressStage.Preparing => "준비 중...",
            AnalysisProgressStage.Uploading => "파싱 중...",
            AnalysisProgressStage.RequestingAnalysis => "심볼 인식 중...",
            AnalysisProgressStage.Analyzing => "심볼 인식 중...",
            AnalysisProgressStage.LoadingResult => "토폴로지 분석 중...",
            AnalysisProgressStage.Completed => "분석 완료",
            AnalysisProgressStage.Failed => "처리 실패",
            _ => "처리 중..."
        };
    }

    /// <summary>
    /// AnalysisRunner 가 NotificationState.PendingCompletionToast 에 박아 둔 완료 신호를 1회 소비해 토스트로 표시한다.
    /// HomeView 가 활성/비활성 어디든 호출되도록 OnNavigatedTo 와 OnSessionPropertyChanged 양쪽에서 들어온다.
    /// 이미 표시 중인 토스트가 있으면 새 신호로 교체한다.
    /// </summary>
    private void TryConsumePendingCompletionToast()
    {
        // ConsumeCompletionToast 는 읽으면서 동시에 슬롯을 비운다 — 한 번만 노출되도록 보장.
        CompletionToastInfo? info = Session.Notifications.ConsumeCompletionToast();
        if (info is null) { return; }

        _toastItem = info.Drawing;
        ToastTitle = $"{info.Drawing.Title} 완료";

        string completionLabel = info.AutoSaved
            ? "UI 자동 생성 및 자동 저장 완료"
            : "UI 자동 생성 완료";

        ToastSubtitle = info.SymbolCount > 0
            ? $"정확도 100% · {info.SymbolCount}개 심볼 · {completionLabel}"
            : completionLabel;

        IsToastVisible = true;
        _openUiFromToastCommand.RaiseCanExecuteChanged();
    }

    private void DismissToast()
    {
        IsToastVisible = false;
        _toastItem = null;
        _openUiFromToastCommand.RaiseCanExecuteChanged();
    }

    private void OpenUiFromToast()
    {
        if (_toastItem is null)
        {
            return;
        }

        DrawingListItem item = _toastItem;
        DismissToast();
        _ = OpenDrawingAsync(item);
    }

    private void OpenProcessingDetail(DrawingListItem? item)
    {
        if (item is null || !ShouldResumeStatusPolling(item))
        {
            return;
        }

        OpenExistingProcessingDrawing(item, "processing-badge");
    }

    private void OpenExistingProcessingDrawing(DrawingListItem item, string reason)
    {
        DrawingFile drawingFile = CreateDrawingFile(item);
        bool sameActiveDrawing = Session.Workflow.CurrentDrawingItem is not null
            && string.Equals(Session.Workflow.CurrentDrawingItem.Id, item.Id, StringComparison.OrdinalIgnoreCase);

        if (Session.Analysis.IsAnalyzing && !sameActiveDrawing)
        {
            RenderDiagnosticsLogger.LogAnalysisFlowTrace(
                "open-processing",
                item,
                "none",
                willCallUpload: false,
                willCallRun: false,
                willPollStatus: false,
                willFetchResult: false,
                navigationTarget: nameof(HomeViewModel),
                reason: "another-analysis-running");
            HomeStatusMessage = "Another drawing is currently being analyzed. Please try again after it finishes.";
            HomeErrorMessage = string.Empty;
            return;
        }

        RenderDiagnosticsLogger.LogAnalysisFlowTrace(
            "open-processing",
            item,
            "GET /api/v1/drawings/{id}/status",
            willCallUpload: false,
            willCallRun: false,
            willPollStatus: true,
            willFetchResult: true,
            navigationTarget: nameof(AnalysisProgressViewModel),
            reason: reason);
        RenderDiagnosticsLogger.LogAnalysisLoopTrace(
            "open-processing",
            item,
            "dashboard click",
            requestRun: false,
            willCallUpload: false,
            willCallRun: false,
            willPollStatus: true,
            cancellationReason: AnalysisCancellationReason.None.ToString(),
            latestServerStatus: item.Status,
            latestServerProgress: item.Progress,
            displayedProgress: item.Progress,
            displayedStageText: nameof(AnalysisProgressStage.Analyzing),
            nextNavigationTarget: nameof(AnalysisProgressViewModel));
        Session.Workflow.AttachDrawingItem(item);
        Session.Workflow.SelectFile(drawingFile);
        if (!Session.Analysis.IsAnalyzing)
        {
            Session.ResetResults();
            // 기존 처리 중인 도면을 다시 열어 폴링하는 흐름 — 카드의 "처리 중" 표시와 일관되도록 stage 를 Analyzing 으로 강제.
            Session.Analysis.SetStage(AnalysisProgressStage.Analyzing);
            Session.Notifications.SetStatus($"{item.Title} analysis status is being checked.");
            Session.Notifications.ClearTransient();
        }
        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }

    private void OpenExistingFailedDrawing(DrawingListItem item)
    {
        DrawingFile drawingFile = CreateDrawingFile(item);
        RenderDiagnosticsLogger.LogAnalysisFlowTrace(
            "open-failed",
            item,
            "none",
            willCallUpload: false,
            willCallRun: false,
            willPollStatus: false,
            willFetchResult: false,
            navigationTarget: nameof(AnalysisProgressViewModel),
            reason: "failed-existing-drawing");
        Session.Workflow.AttachDrawingItem(item);
        Session.Workflow.SelectFile(drawingFile);
        Session.ResetResults();
        // 실패 상태로 진입(이미 처리 중이 아니므로 BeginAnalysis 가 아닌 SetStage 로 stage 만 표기).
        Session.Analysis.SetStage(AnalysisProgressStage.Failed);
        Session.Notifications.SetStatus($"{item.Title} analysis failed.");
        Session.Notifications.SetError("This drawing is marked as failed. Retry will request analysis for the existing drawing id.");
        Session.Notifications.ClearConfirmation();
        _navigationService.NavigateTo<AnalysisProgressViewModel>();
    }

    private static DrawingFile CreateDrawingFile(DrawingListItem item)
    {
        string fileName = FirstNotEmpty(item.FileName, item.Title.Replace("  ", " ").Trim()) ?? "drawing";
        string extension = NormalizeExtension(item.InputFormat, fileName);
        string filePath = string.IsNullOrWhiteSpace(item.SourceFile)
            ? $@"C:\PIDAutoUI\Drawings\{item.Id}\{Path.GetFileNameWithoutExtension(fileName)}{extension}"
            : item.SourceFile;

        return new DrawingFile
        {
            FileName = Path.HasExtension(fileName) ? fileName : $"{fileName}{extension}",
            FilePath = filePath,
            Extension = extension,
            FileSizeBytes = item.FileSizeBytes > 0 ? item.FileSizeBytes : 3_145_728
        };
    }

    private static bool CanRequestResult(DrawingListItem item)
    {
        return string.IsNullOrWhiteSpace(item.Status)
            || DrawingStatusMapper.IsCompleted(item.Status);
    }

    private static bool ShouldResumeStatusPolling(DrawingListItem item)
    {
        return DrawingStatusMapper.IsProcessing(item.Status)
            || DrawingStatusMapper.IsUploaded(item.Status);
    }

    private static bool IsLocalId(string? value)
    {
        return value?.StartsWith("local-", StringComparison.OrdinalIgnoreCase) == true;
    }

    private static bool IsLocalDrawing(DrawingListItem item)
    {
        return IsLocalId(item.Id);
    }

    private static bool IsMergeablePendingDrawing(DrawingListItem item)
    {
        if (!IsLocalId(item.Id))
        {
            return false;
        }

        return item.IsProcessing || item.IsFailed;
    }

    private static string BuildOpenErrorMessage(Exception exception)
    {
        string message = exception.Message;

        if (IsResultNotReadyMessage(message)
            || message.Contains("HTTP 409", StringComparison.OrdinalIgnoreCase))
        {
            return "The analysis result is not ready yet. Please try again after analysis is completed.";
        }

        if (message.Contains("HTTP 404", StringComparison.OrdinalIgnoreCase))
        {
            return "The drawing could not be found on the server.";
        }

        if (message.Contains("HTTP 422", StringComparison.OrdinalIgnoreCase))
        {
            return "The drawing id was rejected by the server. Refresh the list and try again.";
        }

        return $"Failed to open the drawing. {message}";
    }

    private static bool IsResultNotReadyMessage(string message)
    {
        return message.Contains("RESULT_NOT_READY", StringComparison.OrdinalIgnoreCase)
            || message.Contains("ResultNotReady", StringComparison.OrdinalIgnoreCase)
            || message.Contains("result_not_ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("not ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("not_ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("분석 결과가 아직 준비", StringComparison.OrdinalIgnoreCase)
            || message.Contains("결과가 아직 준비", StringComparison.OrdinalIgnoreCase);
    }

    private static string NormalizeExtension(string? inputFormat, string fileName)
    {
        string extension = Path.GetExtension(fileName);
        if (!string.IsNullOrWhiteSpace(extension))
        {
            return extension.ToLowerInvariant();
        }

        string normalized = (inputFormat ?? string.Empty).Trim().TrimStart('.').ToLowerInvariant();
        return string.IsNullOrWhiteSpace(normalized) ? ".dwg" : $".{normalized}";
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value))?.Trim();
    }

    private void RaiseCommandState()
    {
        _openDrawingCommand.RaiseCanExecuteChanged();
        _toggleDrawingEditModeCommand.RaiseCanExecuteChanged();
        _deleteSelectedDrawingsCommand.RaiseCanExecuteChanged();
    }
}

public enum DrawingSortMode
{
    Latest,
    Modified,
    Oldest
}
