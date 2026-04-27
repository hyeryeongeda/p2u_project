using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Data;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Drawings;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Auth;

namespace frontend.ViewModels.Workflow;

/// <summary>
/// 메인 대시보드 ViewModel.
/// 상단: 로그인 사용자 식별/메뉴(내 정보 수정, 로그아웃)
/// 본문: 도면 목록 검색, 정렬(최신순/수정순/오래된순), 새 도면 UI 생성 진입
/// 도면 데이터: <see cref="IDrawingListService"/> 가 제공(현재 mock).
/// </summary>
public class HomeViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IDrawingListService _drawingListService;
    private readonly IAuthTokenProvider _authTokenProvider;

    private readonly ObservableCollection<DrawingListItem> _allItems = new();
    private string _searchText = string.Empty;
    private DrawingSortMode _sortMode = DrawingSortMode.Latest;
    private bool _isUserMenuOpen;
    private bool _isLoading;

    public HomeViewModel(
        AppSession session,
        INavigationService navigationService,
        IDrawingListService drawingListService,
        IAuthTokenProvider authTokenProvider)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _drawingListService = drawingListService ?? throw new ArgumentNullException(nameof(drawingListService));
        _authTokenProvider = authTokenProvider ?? throw new ArgumentNullException(nameof(authTokenProvider));

        DrawingsView = CollectionViewSource.GetDefaultView(_allItems);
        DrawingsView.Filter = FilterByText;
        ApplySortInternal();

        NewDrawingCommand = new RelayCommand(StartNewDrawing);
        SearchCommand = new RelayCommand(() => DrawingsView.Refresh());
        ToggleUserMenuCommand = new RelayCommand(() => IsUserMenuOpen = !IsUserMenuOpen);
        EditProfileCommand = new RelayCommand(EditProfile);
        LogoutCommand = new RelayCommand(Logout);

        SortLatestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Latest);
        SortModifiedCommand = new RelayCommand(() => SortMode = DrawingSortMode.Modified);
        SortOldestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Oldest);

        OpenDrawingCommand = new RelayCommand<DrawingListItem>(OpenDrawing);

        _ = LoadAsync();
    }

    /// <summary>도면 목록(필터/정렬 적용된 뷰).</summary>
    public ICollectionView DrawingsView { get; }

    /// <summary>현재 검색 텍스트(제목 부분 일치).</summary>
    public string SearchText
    {
        get => _searchText;
        set
        {
            if (SetProperty(ref _searchText, value))
            {
                DrawingsView.Refresh();
                OnPropertyChanged(nameof(ItemCountLabel));
            }
        }
    }

    /// <summary>현재 적용된 정렬 모드.</summary>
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

    /// <summary>로딩 상태(목록 가져오는 중).</summary>
    public bool IsLoading
    {
        get => _isLoading;
        private set => SetProperty(ref _isLoading, value);
    }

    /// <summary>사용자 메뉴 펼침 상태(상단 우측 드롭다운).</summary>
    public bool IsUserMenuOpen
    {
        get => _isUserMenuOpen;
        set => SetProperty(ref _isUserMenuOpen, value);
    }

    /// <summary>
    /// 상단 우측 표시용 사용자명.
    /// 회원가입 시 저장된 이름(<see cref="AppSession.CurrentUserName"/>) 이 있으면 그것을 사용,
    /// 없으면 이메일 로컬 파트로 fallback. 어느 쪽이든 끝에 "님" 을 붙인다.
    /// </summary>
    public string UserDisplayName
    {
        get
        {
            string? name = Session.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return $"{name.Trim()}님";
            }

            string? identifier = Session.CurrentUserIdentifier;
            if (string.IsNullOrWhiteSpace(identifier))
            {
                return "사용자";
            }

            int at = identifier.IndexOf('@');
            string local = at > 0 ? identifier[..at] : identifier;
            return $"{local}님";
        }
    }

    /// <summary>
    /// 아바타 원형에 표시할 한 글자.
    /// 이름이 있으면 이름의 첫 글자(예: "싸피" → "싸"), 없으면 이메일 로컬파트의 첫 글자.
    /// </summary>
    public string UserAvatarInitial
    {
        get
        {
            string? name = Session.CurrentUserName;
            if (!string.IsNullOrWhiteSpace(name))
            {
                return name.Trim()[..1];
            }

            string? identifier = Session.CurrentUserIdentifier;
            if (string.IsNullOrWhiteSpace(identifier))
            {
                return "?";
            }

            int at = identifier.IndexOf('@');
            string local = at > 0 ? identifier[..at] : identifier;
            return local.Length > 0 ? local[..1].ToUpperInvariant() : "?";
        }
    }

    /// <summary>"X개 · 정렬" 형식의 카운트 라벨.</summary>
    public string ItemCountLabel
    {
        get
        {
            int count = DrawingsView.Cast<object>().Count();
            return $"{count}개 · 정렬";
        }
    }

    public ICommand NewDrawingCommand { get; }
    public ICommand SearchCommand { get; }
    public ICommand ToggleUserMenuCommand { get; }
    public ICommand EditProfileCommand { get; }
    public ICommand LogoutCommand { get; }

    public ICommand SortLatestCommand { get; }
    public ICommand SortModifiedCommand { get; }
    public ICommand SortOldestCommand { get; }

    public ICommand OpenDrawingCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.Home;
        // 사용자 식별자가 변경되었을 수 있으므로 표시명도 갱신.
        OnPropertyChanged(nameof(UserDisplayName));
        OnPropertyChanged(nameof(UserAvatarInitial));
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(AppSession.CurrentUserIdentifier)
            || e.PropertyName == nameof(AppSession.CurrentUserName))
        {
            OnPropertyChanged(nameof(UserDisplayName));
            OnPropertyChanged(nameof(UserAvatarInitial));
        }
    }

    private async Task LoadAsync()
    {
        IsLoading = true;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(10));
            IReadOnlyList<DrawingListItem> items = await _drawingListService.GetDrawingsAsync(cts.Token);

            _allItems.Clear();
            foreach (DrawingListItem item in items)
            {
                _allItems.Add(item);
            }

            ApplySortInternal();
            OnPropertyChanged(nameof(ItemCountLabel));
        }
        catch (Exception)
        {
            // 목록 로딩 실패는 빈 화면으로 표시(상태 표시는 추후 보강).
        }
        finally
        {
            IsLoading = false;
        }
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

        return item.Title.Contains(_searchText.Trim(), StringComparison.OrdinalIgnoreCase);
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
    }

    private void StartNewDrawing()
    {
        Session.BeginNewWorkflow();
        _navigationService.NavigateTo<UploadViewModel>();
    }

    private void OpenDrawing(DrawingListItem? item)
    {
        if (item is null) { return; }

        // 클릭한 도면을 mock 분석 결과로 만들어 결과 리뷰 화면으로 진입.
        // 추후 백엔드 도면 상세 API 연동 시 교체.
        DrawingFile drawingFile = CreateDrawingFile(item);

        Session.SelectedDrawingFile = drawingFile;
        Session.ResetResults();
        Session.AnalysisProgress = 100;
        Session.AnalysisResult = MockAnalysisService.CreateMockResult(
            drawingFile,
            requestedSceneName: item.SceneFileName);
        Session.StatusMessage = $"{item.Title} 의 분석 결과를 열었습니다.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;
        Session.AutoOpenResultWhenReady = false;
        Session.CurrentStep = WorkflowStep.ResultReview;

        _navigationService.NavigateTo<ResultReviewViewModel>();
    }

    private void EditProfile()
    {
        // TODO: 내 정보 수정 화면(프로필 ViewModel) 구현 후 연결.
        IsUserMenuOpen = false;
        Session.StatusMessage = "내 정보 수정 화면은 추후 제공될 예정입니다.";
    }

    private void Logout()
    {
        IsUserMenuOpen = false;

        // 토큰 / 세션 컨텍스트 정리 후 로그인 화면으로 이동.
        _authTokenProvider.Clear();
        Session.CurrentUserIdentifier = null;
        Session.CurrentUserRole = null;
        Session.CurrentUserName = null;
        Session.ResetResults();
        Session.SelectedDrawingFile = null;

        _navigationService.NavigateTo<LoginViewModel>(clearHistory: true);
    }

    private static DrawingFile CreateDrawingFile(DrawingListItem item)
    {
        string fileName = item.Title.Replace("  ", " ").Trim();
        return new DrawingFile
        {
            FileName = $"{fileName}.dwg",
            FilePath = $@"C:\PIDAutoUI\Drawings\{item.Id}\{fileName}.dwg",
            Extension = ".dwg",
            FileSizeBytes = 3_145_728
        };
    }
}

/// <summary>도면 목록 정렬 모드.</summary>
public enum DrawingSortMode
{
    /// <summary>최신순(등록일 내림차순).</summary>
    Latest,

    /// <summary>수정순(수정일 내림차순).</summary>
    Modified,

    /// <summary>오래된순(등록일 오름차순).</summary>
    Oldest
}
