using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.IO;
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

public class HomeViewModel : ViewModelBase
{
    private readonly INavigationService _navigationService;
    private readonly IDrawingListService _drawingListService;
    private readonly IDrawingResultService? _drawingResultService;
    private readonly RelayCommand<DrawingListItem> _openDrawingCommand;

    private readonly ObservableCollection<DrawingListItem> _allItems = new();
    private string _searchText = string.Empty;
    private DrawingSortMode _sortMode = DrawingSortMode.Latest;
    private bool _isLoading;
    private bool _isOpeningDrawing;
    private string _homeStatusMessage = string.Empty;
    private string _homeErrorMessage = string.Empty;

    public HomeViewModel(
        AppSession session,
        INavigationService navigationService,
        IDrawingListService drawingListService,
        IAuthTokenProvider authTokenProvider,
        IDrawingResultService? drawingResultService = null)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));
        _drawingListService = drawingListService ?? throw new ArgumentNullException(nameof(drawingListService));
        _drawingResultService = drawingResultService;

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);

        DrawingsView = CollectionViewSource.GetDefaultView(_allItems);
        DrawingsView.Filter = FilterByText;
        ApplySortInternal();

        NewDrawingCommand = new RelayCommand(StartNewDrawing);
        SearchCommand = new RelayCommand(() => DrawingsView.Refresh());

        SortLatestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Latest);
        SortModifiedCommand = new RelayCommand(() => SortMode = DrawingSortMode.Modified);
        SortOldestCommand = new RelayCommand(() => SortMode = DrawingSortMode.Oldest);

        _openDrawingCommand = new RelayCommand<DrawingListItem>(
            item => _ = OpenDrawingAsync(item),
            item => item is not null && !IsLoading && !IsOpeningDrawing);
        OpenDrawingCommand = _openDrawingCommand;

        _ = LoadAsync();
    }

    public UserMenuContext UserMenu { get; }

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
                OnPropertyChanged(nameof(IsDrawingListEmpty));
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
        UserMenu.Refresh();
    }

    private async Task LoadAsync()
    {
        IsLoading = true;
        HomeErrorMessage = string.Empty;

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
            OnPropertyChanged(nameof(IsDrawingListEmpty));
            HomeStatusMessage = items.Count == 0
                ? "No drawings were found."
                : string.Empty;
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
        OnPropertyChanged(nameof(IsDrawingListEmpty));
    }

    private void StartNewDrawing()
    {
        Session.BeginNewWorkflow();
        _navigationService.NavigateTo<UploadViewModel>();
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
            HomeStatusMessage = string.Empty;
            HomeErrorMessage = "This drawing cannot be opened from the real API because its id is not a valid server drawing id.";
            return;
        }

        if (!CanRequestResult(item))
        {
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
            AnalysisResult analysisResult = await drawingResultService.GetAnalysisResultAsync(item.Id, cts.Token);

            Session.CurrentDrawingItem = item;
            Session.SelectedDrawingFile = drawingFile;
            Session.ResetResults();
            Session.AnalysisProgress = 100;
            Session.AnalysisStage = AnalysisProgressStage.Completed;
            Session.AnalysisResult = analysisResult;
            Session.StatusMessage = $"{item.Title} analysis result loaded.";
            Session.ErrorMessage = string.Empty;
            Session.ConfirmationMessage = string.Empty;
            Session.AutoOpenResultWhenReady = false;
            Session.CurrentStep = WorkflowStep.ResultReview;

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

        Session.CurrentDrawingItem = item;
        Session.SelectedDrawingFile = drawingFile;
        Session.ResetResults();
        Session.AnalysisProgress = 100;
        Session.AnalysisResult = MockAnalysisService.CreateMockResult(
            drawingFile,
            requestedSceneName: item.SceneFileName);
        Session.StatusMessage = $"{item.Title} mock analysis result loaded.";
        Session.ErrorMessage = string.Empty;
        Session.ConfirmationMessage = string.Empty;
        Session.AutoOpenResultWhenReady = false;
        Session.CurrentStep = WorkflowStep.ResultReview;

        _navigationService.NavigateTo<ResultReviewViewModel>();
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
            || string.Equals(item.Status, "COMPLETED", StringComparison.OrdinalIgnoreCase);
    }

    private static string BuildOpenErrorMessage(Exception exception)
    {
        string message = exception.Message;

        if (message.Contains("HTTP 404", StringComparison.OrdinalIgnoreCase))
        {
            return "The drawing could not be found on the server.";
        }

        if (message.Contains("HTTP 409", StringComparison.OrdinalIgnoreCase)
            || message.Contains("not ready", StringComparison.OrdinalIgnoreCase)
            || message.Contains("ResultNotReady", StringComparison.OrdinalIgnoreCase))
        {
            return "The analysis result is not ready yet. Please try again after analysis is completed.";
        }

        if (message.Contains("HTTP 422", StringComparison.OrdinalIgnoreCase))
        {
            return "The drawing id was rejected by the server. Refresh the list and try again.";
        }

        return $"Failed to open the drawing. {message}";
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
    }
}

public enum DrawingSortMode
{
    Latest,
    Modified,
    Oldest
}
