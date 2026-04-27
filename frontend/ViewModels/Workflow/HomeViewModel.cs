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
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

/// <summary>
/// 메인 대시보드 ViewModel.
/// 본문: 도면 목록 검색, 정렬(최신순/수정순/오래된순), 새 도면 UI 생성 진입.
/// 상단 사용자 메뉴는 공유 헤더(<see cref="UserMenuContext"/>) 로 위임.
/// 도면 데이터: <see cref="IDrawingListService"/> 가 제공(현재 mock).
/// </summary>
public class HomeViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IDrawingListService _drawingListService;

    private readonly ObservableCollection<DrawingListItem> _allItems = new();
    private string _searchText = string.Empty;
    private DrawingSortMode _sortMode = DrawingSortMode.Latest;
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

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);

        DrawingsView = CollectionViewSource.GetDefaultView(_allItems);
        DrawingsView.Filter = FilterByText;
        ApplySortInternal();

        NewDrawingCommand = new RelayCommand(StartNewDrawing);
        SearchCommand = new RelayCommand(() => DrawingsView.Refresh());

        SortLatestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Latest);
        SortModifiedCommand = new RelayCommand(() => SortMode = DrawingSortMode.Modified);
        SortOldestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Oldest);

        OpenDrawingCommand = new RelayCommand<DrawingListItem>(OpenDrawing);

        _ = LoadAsync();
    }

    /// <summary>상단 헤더가 바인딩하는 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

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

    public ICommand SortLatestCommand { get; }
    public ICommand SortModifiedCommand { get; }
    public ICommand SortOldestCommand { get; }

    public ICommand OpenDrawingCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.Home;
        // 사용자 식별자가 비동기로 갱신될 수 있으므로 표시 정보도 새로 고침.
        UserMenu.Refresh();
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

        // 상세 화면이 표시할 메타데이터(제목/등록일/수정일/파일명) 출처로 세션에 저장.
        Session.CurrentDrawingItem = item;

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
