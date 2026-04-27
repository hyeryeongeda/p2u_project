using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.Linq;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Api;
using frontend.Services.Navigation;
using frontend.State;
using frontend.ViewModels.Diagram;
using frontend.ViewModels.Shell;

namespace frontend.ViewModels.Workflow;

/// <summary>
/// 도면 상세 화면 ViewModel.
/// 상단 사용자 메뉴 + 브레드크럼 + 도면 메타 카드(제목/이름수정/내보내기) + 줌 툴바 + 다이어그램 캔버스 + 레전드.
/// 데이터 출처: <see cref="AppSession.CurrentDrawingItem"/> (대시보드에서 도면 클릭 시 채워짐) 와
/// <see cref="AppSession.AnalysisResult"/> (mock 분석 결과 또는 실제 분석 결과).
/// </summary>
public class ResultReviewViewModel : ViewModelBase
{
    private const double MinZoom = 0.4;
    private const double MaxZoom = 3.0;
    private const double ZoomStep = 0.1;

    private readonly INavigationService _navigationService;
    private DiagramRendererViewModel? _diagramRenderer;
    private bool _isEditingTitle;
    private string _editedTitle = string.Empty;
    private string _drawingTitleOverride = string.Empty;
    private double _zoomLevel = 1.0;

    public ResultReviewViewModel(
        AppSession session,
        INavigationService navigationService,
        IAuthTokenProvider authTokenProvider)
        : base(session)
    {
        _navigationService = navigationService ?? throw new ArgumentNullException(nameof(navigationService));

        UserMenu = new UserMenuContext(session, navigationService, authTokenProvider);

        GoToDashboardCommand = new RelayCommand(() => _navigationService.NavigateTo<HomeViewModel>(clearHistory: true));
        ExportCommand = new RelayCommand(Export);

        StartEditTitleCommand = new RelayCommand(StartEditTitle);
        ConfirmEditTitleCommand = new RelayCommand(ConfirmEditTitle);
        CancelEditTitleCommand = new RelayCommand(CancelEditTitle);

        ZoomInCommand = new RelayCommand(() => ZoomLevel = Clamp(ZoomLevel + ZoomStep));
        ZoomOutCommand = new RelayCommand(() => ZoomLevel = Clamp(ZoomLevel - ZoomStep));
        ResetZoomCommand = new RelayCommand(() => ZoomLevel = 1.0);
    }

    /// <summary>상단 공유 헤더가 바인딩하는 사용자 메뉴 컨텍스트.</summary>
    public UserMenuContext UserMenu { get; }

    /// <summary>
    /// 화면에 표시할 도면 제목.
    /// 사용자가 이름을 변경했으면 그것, 아니면 세션의 도면 메타에서 가져온다.
    /// 추후 백엔드 rename API 가 추가되면 ConfirmEditTitle 에서 호출.
    /// </summary>
    public string DrawingTitle
    {
        get
        {
            if (!string.IsNullOrWhiteSpace(_drawingTitleOverride))
            {
                return _drawingTitleOverride;
            }

            string? fromItem = Session.CurrentDrawingItem?.Title;
            if (!string.IsNullOrWhiteSpace(fromItem))
            {
                return fromItem;
            }

            string? fromFile = Session.SelectedDrawingFile?.FileName;
            return string.IsNullOrWhiteSpace(fromFile) ? "(이름 없음)" : fromFile;
        }
    }

    /// <summary>이름 수정 모드.</summary>
    public bool IsEditingTitle
    {
        get => _isEditingTitle;
        private set => SetProperty(ref _isEditingTitle, value);
    }

    /// <summary>이름 수정 모드일 때 TextBox 가 바인딩하는 임시 값.</summary>
    public string EditedTitle
    {
        get => _editedTitle;
        set => SetProperty(ref _editedTitle, value);
    }

    public string DisplayUploadDate => Session.CurrentDrawingItem?.DisplayCreatedDate ?? "-";

    public string DisplayModifiedDate => Session.CurrentDrawingItem?.DisplayModifiedDate ?? "-";

    /// <summary>표시용 파일명. 분석 결과 파일이 있으면 그것을 우선 사용.</summary>
    public string DisplayFileName
    {
        get
        {
            string? fromFile = Session.SelectedDrawingFile?.FileName;
            if (!string.IsNullOrWhiteSpace(fromFile))
            {
                return fromFile;
            }

            string? fromScene = Session.CurrentDrawingItem?.SceneFileName;
            return string.IsNullOrWhiteSpace(fromScene) ? "-" : $"{fromScene}.json";
        }
    }

    /// <summary>현재 줌 배율(0.4 ~ 3.0).</summary>
    public double ZoomLevel
    {
        get => _zoomLevel;
        private set
        {
            double clamped = Clamp(value);
            if (SetProperty(ref _zoomLevel, clamped))
            {
                OnPropertyChanged(nameof(ZoomLevelLabel));
            }
        }
    }

    /// <summary>"100%" 형식의 줌 배율 라벨.</summary>
    public string ZoomLevelLabel => ((int)Math.Round(ZoomLevel * 100)).ToString(CultureInfo.InvariantCulture) + "%";

    public DiagramRendererViewModel? DiagramRenderer
    {
        get => _diagramRenderer;
        private set => SetProperty(ref _diagramRenderer, value);
    }

    public bool HasDiagramRenderer => DiagramRenderer is not null;

    /// <summary>다이어그램 헤더 안내 문구(예: "CDU-02 공정 모니터링").</summary>
    public string DiagramHeadline => string.IsNullOrWhiteSpace(DrawingTitle)
        ? "공정 모니터링"
        : $"{DrawingTitle} 공정 모니터링";

    /// <summary>다이어그램 우상단 업데이트 시각 라벨(현재는 mock).</summary>
    public string DiagramUpdatedLabel => "업데이트 · 방금";

    public string Summary => Session.AnalysisResult?.Summary ?? "분석 결과가 없습니다.";

    public IReadOnlyList<ReviewIssue> ReviewIssues => Session.AnalysisResult?.ReviewIssues ?? Array.Empty<ReviewIssue>();

    public ICommand GoToDashboardCommand { get; }
    public ICommand ExportCommand { get; }
    public ICommand StartEditTitleCommand { get; }
    public ICommand ConfirmEditTitleCommand { get; }
    public ICommand CancelEditTitleCommand { get; }
    public ICommand ZoomInCommand { get; }
    public ICommand ZoomOutCommand { get; }
    public ICommand ResetZoomCommand { get; }

    public override void OnNavigatedTo()
    {
        Session.CurrentStep = WorkflowStep.ResultReview;
        UserMenu.Refresh();

        if (Session.AnalysisResult is null)
        {
            Session.StatusMessage = "표시할 분석 결과가 없습니다. 도면을 먼저 분석해 주세요.";
            Session.ErrorMessage = "분석 결과가 비어 있습니다.";
            RefreshDiagramRenderer();
            return;
        }

        RefreshDiagramRenderer();
        Session.StatusMessage = "도면 상세 화면을 불러왔습니다.";
        Session.ErrorMessage = string.Empty;

        OnPropertyChanged(nameof(DrawingTitle));
        OnPropertyChanged(nameof(DisplayUploadDate));
        OnPropertyChanged(nameof(DisplayModifiedDate));
        OnPropertyChanged(nameof(DisplayFileName));
        OnPropertyChanged(nameof(DiagramHeadline));
    }

    protected override void OnSessionPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(AppSession.AnalysisResult))
        {
            OnPropertyChanged(nameof(Summary));
            OnPropertyChanged(nameof(ReviewIssues));
            RefreshDiagramRenderer();
            OnPropertyChanged(nameof(HasDiagramRenderer));
        }

        if (e.PropertyName == nameof(AppSession.CurrentDrawingItem))
        {
            // 도면 메타 변경 시 표시값들 새로 고침.
            _drawingTitleOverride = string.Empty;
            OnPropertyChanged(nameof(DrawingTitle));
            OnPropertyChanged(nameof(DisplayUploadDate));
            OnPropertyChanged(nameof(DisplayModifiedDate));
            OnPropertyChanged(nameof(DisplayFileName));
            OnPropertyChanged(nameof(DiagramHeadline));
        }

        if (e.PropertyName == nameof(AppSession.SelectedDrawingFile))
        {
            OnPropertyChanged(nameof(DisplayFileName));
            OnPropertyChanged(nameof(DrawingTitle));
        }
    }

    private void StartEditTitle()
    {
        EditedTitle = DrawingTitle;
        IsEditingTitle = true;
    }

    private void ConfirmEditTitle()
    {
        string trimmed = (EditedTitle ?? string.Empty).Trim();
        if (string.IsNullOrWhiteSpace(trimmed))
        {
            // 빈 값으로 저장하지 않음. 그냥 편집 모드만 종료.
            IsEditingTitle = false;
            return;
        }

        // 클라이언트 단에서만 표시명을 갈아끼움. 서버 rename API 가 추가되면 이 자리에서 호출.
        _drawingTitleOverride = trimmed;
        IsEditingTitle = false;
        OnPropertyChanged(nameof(DrawingTitle));
        OnPropertyChanged(nameof(DiagramHeadline));
        Session.StatusMessage = "도면 이름을 변경했습니다(로컬 표시).";
    }

    private void CancelEditTitle()
    {
        IsEditingTitle = false;
        EditedTitle = string.Empty;
    }

    private void Export()
    {
        // TODO: 백엔드 export API(또는 클라이언트 PDF/이미지 생성) 연결.
        Session.StatusMessage = "내보내기 기능은 추후 제공될 예정입니다.";
    }

    private void RefreshDiagramRenderer()
    {
        if (Session.AnalysisResult?.DiagramScene is { } scene)
        {
            RenderDiagnosticsLogger.LogRendererBinding("ResultReviewViewModel", scene);
            DiagramRenderer = new DiagramRendererViewModel(scene);
        }
        else
        {
            DiagramRenderer = null;
        }

        OnPropertyChanged(nameof(HasDiagramRenderer));
    }

    private static double Clamp(double value)
    {
        if (value < MinZoom) { return MinZoom; }
        if (value > MaxZoom) { return MaxZoom; }
        return value;
    }
}
