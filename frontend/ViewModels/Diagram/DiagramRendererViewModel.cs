using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using frontend.Controls.Diagram;
using frontend.Core;
using frontend.Models.Diagram;
using frontend.Services.Analysis;

namespace frontend.ViewModels.Diagram;

public enum DiagramBackgroundMode
{
    Default,
    Light,
    PresentationDark
}

public sealed class DiagramRendererViewModel : ObservableObject
{
    private const double MinZoom = 0.02d;
    private const double MinFitZoom = 0.001d;
    private const double MaxZoom = 6d;
    private const double ZoomStepFactor = 1.12d;
    private const double ZoomChangeEpsilon = 0.0001d;
    private const double ZoomedOutThreshold = 0.6d;
    private const double ZoomedInThreshold = 1.2d;
    private const double NodeLabelVisibleZoomThreshold = ZoomedInThreshold;
    private const double DefaultAspectRatio = 16d / 9d;
    private const double MinimumReasonableAspectRatio = 0.2d;
    private const double MaximumReasonableAspectRatio = 8d;
    private const double MinimumMeaningfulSceneDimension = 1d;
    private const double MinimumUsableViewportDimension = 1d;
    private const double MinimumSettledViewportDimension = 100d;

    // Fit은 잘림 방지가 최우선이되, toolbar 아래의 실제 viewport를 최대한 활용하도록 여백을 제한한다.
    private const double FitViewportPaddingRatio = 0.035d;
    private const double FitViewportPaddingMin = 24d;
    private const double FitViewportPaddingMax = 48d;
    private const double FitAspectPriorityTolerance = 1.08d;
    private const double SceneContentAspectDivergenceRatio = 1.35d;
    private const double SymbolVisualMargin = 12d;
    private const double LineStrokeVisualMargin = 8d;
    private const double SelectionOutlineVisualMargin = 10d;
    private const double LabelVisualMargin = 16d;
    private const double AnnotationVisualMargin = 8d;
    private const double FitZeroLengthSegmentTolerance = 0.5d;
    private const double FitDisconnectedShortEdgeRatio = 0.012d;
    private const double FitDisconnectedOuterBandRatio = 0.06d;
    private const double FitDisconnectedNodeInflateRatio = 0.08d;
    private const double FitDisconnectedNodeInflateMin = 48d;
    private const double FitFrameToleranceRatio = 0.035d;

    // Scene density 적응 — 노드 수에 따라 심볼 크기·라벨 노출을 단계적으로 줄여
    // 밀집 도면의 viewport 가독성 + 렌더 비용을 동시에 완화한다.
    private const int DensityFullThreshold = 50;        // 이하: densityScale = 1.0
    private const int DensityMinThreshold = 200;        // 이상: densityScale = MinDensityScale
    private const double MinDensityScale = 0.5d;        // 최소 스케일 (상한 1.0)
    private const int MinorLabelSuppressNodeCount = 100;
    private const int MinorLabelSuppressTotalElements = 300;

    private const int FlowHighlightDurationMilliseconds = 3000;

    private double _zoom = 1d;
    private double _offsetX;
    private double _offsetY;
    private double _rotationAngle;
    private DiagramFitMode _fitMode = DiagramFitMode.Fit;
    private double _viewportWidth;
    private double _viewportHeight;
    private bool _isPanning;
    private double _panStartViewportX;
    private double _panStartViewportY;
    private double _panStartOffsetX;
    private double _panStartOffsetY;
    private double _lastFitScale = 1d;
    private readonly IReadOnlyDictionary<string, DiagramEdgeViewModel> _edgesById;
    private readonly IReadOnlyDictionary<string, DiagramNodeViewModel> _nodesById;
    private readonly ISet<DiagramEdgeViewModel> _fitIncludedEdges = new HashSet<DiagramEdgeViewModel>();
    private readonly DiagramFitBoundsSnapshot _fitBoundsSnapshot;
    private string _hoveredEdgeId = string.Empty;
    private string _hoveredNodeId = string.Empty;
    private string _selectedEdgeId = string.Empty;
    private string _selectedNodeId = string.Empty;
    private DiagramBackgroundMode _backgroundMode = DiagramBackgroundMode.Default;
    private Brush _backgroundBrush;
    private Brush _frameBackgroundBrush = DiagramVisualHelper.ToBrush("#091B2A", "#091B2A");
    private Brush _frameBorderBrush = DiagramVisualHelper.ToBrush("#24425C", "#24425C");
    private CancellationTokenSource? _flowHighlightCancellationTokenSource;
    private bool _hasAppliedViewportFit;
    private bool _isInitialFitReady;
    private string _lastFitTrigger = "not-applied";

    public DiagramRendererViewModel(DiagramScene scene)
    {
        ArgumentNullException.ThrowIfNull(scene);

        ResetToFitCommand = new RelayCommand(ResetToFit);
        ZoomInCommand = new RelayCommand(ZoomIn);
        ZoomOutCommand = new RelayCommand(ZoomOut);

        SceneWidth = scene.Width;
        SceneHeight = scene.Height;
        OriginalBackgroundBrush = DiagramVisualHelper.ToBrush(scene.BackgroundStyle.Background, "#10263B");
        _backgroundBrush = OriginalBackgroundBrush;
        IReadOnlyList<DiagramNode> renderNodes = scene.Nodes
            .Where(DiagramSymbolVisibilityPolicy.ShouldRender)
            .ToArray();

        // Approach A: 노드 위치는 DXF 원본 그대로, 엣지만 직각(0°/90°) 라우팅으로 재계산.
        // OrthogonalEdgeRouter 가 from/to 매칭되는 엣지에 한해 Z-shape 으로 재라우팅하고,
        // dangling/self-loop 엣지는 원본 segments 보존.
        IReadOnlyList<DiagramEdge> routedEdges = OrthogonalEdgeRouter.Route(scene.Edges, renderNodes);

        Edges = routedEdges
            .OrderBy(edge => edge.ZIndex)
            .Select(edge => new DiagramEdgeViewModel(edge))
            .ToArray();

        Nodes = renderNodes
            .OrderBy(node => node.ZIndex)
            .Select(node => new DiagramNodeViewModel(node))
            .ToArray();

        Panels = scene.Panels
            .OrderBy(panel => panel.ZIndex)
            .Select(panel => new DiagramPanelViewModel(panel))
            .ToArray();

        Annotations = scene.Annotations
            .OrderBy(annotation => annotation.ZIndex)
            .Select(annotation => new DiagramAnnotationViewModel(annotation))
            .ToArray();

        _edgesById = Edges
            .Where(edge => !string.IsNullOrWhiteSpace(edge.Id))
            .GroupBy(edge => edge.Id, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.First(), StringComparer.Ordinal);
        _nodesById = Nodes
            .Where(node => !string.IsNullOrWhiteSpace(node.Id))
            .GroupBy(node => node.Id, StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.First(), StringComparer.Ordinal);

        // 노드/엣지 수 기반 density factor — 한 번만 계산, 모든 node 에 전파.
        // Full 임계값 이하: 1.0 / Full~Min 사이: 선형 보간 / Min 임계값 이상: MinDensityScale
        // 부가 라벨은 노드 수 또는 총 요소 수가 임계 초과 시 강제 hide.
        int totalElements = Nodes.Count + Edges.Count;
        double densityScale;
        if (Nodes.Count <= DensityFullThreshold)
        {
            densityScale = 1d;
        }
        else if (Nodes.Count >= DensityMinThreshold)
        {
            densityScale = MinDensityScale;
        }
        else
        {
            // (Nodes.Count - Full) / (Min - Full) ∈ [0,1] 구간을 (1.0 - MinDensityScale) 만큼 감쇠
            double t = (Nodes.Count - DensityFullThreshold)
                       / (double)(DensityMinThreshold - DensityFullThreshold);
            densityScale = 1d - t * (1d - MinDensityScale);
        }
        bool suppressMinorLabel = Nodes.Count > MinorLabelSuppressNodeCount
                                  || totalElements > MinorLabelSuppressTotalElements;
        foreach (DiagramNodeViewModel n in Nodes)
        {
            n.SetSceneDensity(densityScale, suppressMinorLabel);
        }

        ApplyAdaptiveRenderingState();

        RawGeometryBounds = ComputeSourceContentBounds(includeVisualInflation: false);
        RawContentBounds = ComputeSourceContentBounds(includeVisualInflation: true);
        _fitBoundsSnapshot = ComputeFitBoundsSnapshot(includeVisualInflation: true);
        foreach (DiagramEdgeViewModel edge in _fitBoundsSnapshot.IncludedEdges)
        {
            _fitIncludedEdges.Add(edge);
        }

        VisualInflatedBounds = RawContentBounds;
        RenderWidth = Math.Max(1d, RawContentBounds.Width);
        RenderHeight = Math.Max(1d, RawContentBounds.Height);
        ContentTranslateX = -RawContentBounds.X;
        ContentTranslateY = -RawContentBounds.Y;
        EffectiveContentBounds = new Rect(0d, 0d, RenderWidth, RenderHeight);
        ContentBounds = EffectiveContentBounds;
        FitSourceBounds = _fitBoundsSnapshot.FinalFitBounds;
        FitContentBounds = TranslateBoundsToContent(_fitBoundsSnapshot.FinalFitBounds);
        LogBoundsOutlierDiagnostics();

    }

    /// <summary>
    /// 실제 도면 콘텐츠(노드/엣지/패널/주석)를 모두 감싸는 월드 좌표계 바운딩 박스.
    /// 콘텐츠가 없을 경우 scene의 선언된 크기로 폴백한다.
    /// </summary>
    private Rect ContentBounds { get; }

    public Rect RawGeometryBounds { get; }

    public Rect RawContentBounds { get; }

    public Rect VisualInflatedBounds { get; }

    public Rect EffectiveContentBounds { get; }

    public Rect FitSourceBounds { get; }

    public Rect FitContentBounds { get; }

    /// <summary>
    /// 실제 도면 콘텐츠의 가로/세로 비율 (Width / Height).
    /// 호스트 컨테이너가 도면 비율에 맞춰 높이를 자동 조정할 때 사용한다.
    /// 콘텐츠가 비어있거나 비율이 비정상인 경우 16:9로 폴백한다.
    /// </summary>
    public double ContentAspectRatio
    {
        get
        {
            Rect bounds = ViewContentBounds;
            return ResolveAspectRatio(bounds.Width, bounds.Height, DefaultAspectRatio);
        }
    }

    public double SceneAspectRatio => ResolveSceneAspectRatio();

    public double SceneWidth { get; }

    public double SceneHeight { get; }

    public double RenderWidth { get; }

    public double RenderHeight { get; }

    public double ContentTranslateX { get; }

    public double ContentTranslateY { get; }

    public double RotationBoundsTranslateX => NormalizeRotation(RotationAngle) switch
    {
        90d => ContentBounds.Height,
        180d => ContentBounds.Width,
        _ => 0d
    };

    public double RotationBoundsTranslateY => NormalizeRotation(RotationAngle) switch
    {
        180d => ContentBounds.Height,
        270d => ContentBounds.Width,
        _ => 0d
    };

    private Brush OriginalBackgroundBrush { get; }

    public DiagramBackgroundMode BackgroundMode
    {
        get => _backgroundMode;
        private set => SetProperty(ref _backgroundMode, value);
    }

    public Brush BackgroundBrush
    {
        get => _backgroundBrush;
        private set => SetProperty(ref _backgroundBrush, value);
    }

    public Brush FrameBackgroundBrush
    {
        get => _frameBackgroundBrush;
        private set => SetProperty(ref _frameBackgroundBrush, value);
    }

    public Brush FrameBorderBrush
    {
        get => _frameBorderBrush;
        private set => SetProperty(ref _frameBorderBrush, value);
    }

    public IReadOnlyList<DiagramEdgeViewModel> Edges { get; }

    public IReadOnlyList<DiagramNodeViewModel> Nodes { get; }

    public IReadOnlyList<DiagramPanelViewModel> Panels { get; }

    public IReadOnlyList<DiagramAnnotationViewModel> Annotations { get; }

    public ICommand ResetToFitCommand { get; }

    public ICommand ZoomInCommand { get; }

    public ICommand ZoomOutCommand { get; }

    public string DiagnosticsSummary => BuildDiagnosticsSummary();

    public void SetBackgroundMode(DiagramBackgroundMode backgroundMode)
    {
        if (BackgroundMode == backgroundMode)
        {
            return;
        }

        BackgroundMode = backgroundMode;
        BackgroundBrush = ResolveBackgroundBrush(backgroundMode);
        FrameBackgroundBrush = ResolveFrameBackgroundBrush(backgroundMode);
        FrameBorderBrush = ResolveFrameBorderBrush(backgroundMode);

        foreach (DiagramNodeViewModel node in Nodes)
        {
            node.SetBackgroundMode(backgroundMode);
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            edge.SetBackgroundMode(backgroundMode);
        }

        foreach (DiagramAnnotationViewModel annotation in Annotations)
        {
            annotation.SetBackgroundMode(backgroundMode);
        }

        ApplyAdaptiveRenderingState();
    }

    public double Zoom
    {
        get => _zoom;
        private set
        {
            if (SetProperty(ref _zoom, ClampZoom(value)))
            {
                ApplyAdaptiveRenderingState();
                OnPropertyChanged(nameof(ZoomLabel));
                OnPropertyChanged(nameof(LabelDetailLevel));
                OnPropertyChanged(nameof(IsZoomedOut));
                OnPropertyChanged(nameof(IsNormalZoom));
                OnPropertyChanged(nameof(IsZoomedIn));
                OnPropertyChanged(nameof(ShouldShowNodeLabel));
                OnPropertyChanged(nameof(ShouldShowMinorLabel));
                OnPropertyChanged(nameof(ShouldShowAnnotation));
                OnPropertyChanged(nameof(SymbolDisplayScale));
                OnPropertyChanged(nameof(DiagnosticsSummary));
            }
        }
    }

    public string ZoomLabel => ((int)Math.Round(Zoom * 100d)).ToString(CultureInfo.InvariantCulture) + "%";

    public double RotationAngle
    {
        get => _rotationAngle;
        private set
        {
            double normalized = NormalizeRotation(value);
            if (SetProperty(ref _rotationAngle, normalized))
            {
                OnPropertyChanged(nameof(RotationLabel));
                OnPropertyChanged(nameof(RotationBoundsTranslateX));
                OnPropertyChanged(nameof(RotationBoundsTranslateY));
                OnPropertyChanged(nameof(ContentAspectRatio));
                OnPropertyChanged(nameof(SceneAspectRatio));
                OnPropertyChanged(nameof(DiagnosticsSummary));
            }
        }
    }

    public string RotationLabel => ((int)Math.Round(RotationAngle)).ToString(CultureInfo.InvariantCulture) + "°";

    public DiagramLabelDetailLevel LabelDetailLevel => ResolveLabelDetailLevel(Zoom);

    public bool IsZoomedOut => LabelDetailLevel == DiagramLabelDetailLevel.Overview;

    public bool IsNormalZoom => LabelDetailLevel == DiagramLabelDetailLevel.Normal;

    public bool IsZoomedIn => LabelDetailLevel == DiagramLabelDetailLevel.Detail;

    public bool ShouldShowNodeLabel => Nodes.Any(node => node.LabelVisibility == Visibility.Visible);

    public bool ShouldShowMinorLabel => Nodes.Any(node => node.MinorLabelVisibility == Visibility.Visible);

    public bool ShouldShowAnnotation => Annotations.Any(annotation => annotation.DisplayVisibility == Visibility.Visible);

    public double SymbolDisplayScale => Nodes.Count == 0
        ? 1d
        : Nodes.Average(node => node.SymbolDisplayScale);

    public string HoveredEdgeId
    {
        get => _hoveredEdgeId;
        private set
        {
            if (SetProperty(ref _hoveredEdgeId, value))
            {
                OnPropertyChanged(nameof(DiagnosticsSummary));
            }
        }
    }

    public string HoveredNodeId
    {
        get => _hoveredNodeId;
        private set
        {
            if (SetProperty(ref _hoveredNodeId, value))
            {
                OnPropertyChanged(nameof(DiagnosticsSummary));
            }
        }
    }

    public string SelectedEdgeId
    {
        get => _selectedEdgeId;
        private set
        {
            if (SetProperty(ref _selectedEdgeId, value))
            {
                NotifySelectionInfoChanged();
                OnPropertyChanged(nameof(DiagnosticsSummary));
            }
        }
    }

    public string SelectedNodeId
    {
        get => _selectedNodeId;
        private set
        {
            if (SetProperty(ref _selectedNodeId, value))
            {
                NotifySelectionInfoChanged();
                OnPropertyChanged(nameof(DiagnosticsSummary));
            }
        }
    }

    public Visibility SelectionInfoVisibility => string.IsNullOrWhiteSpace(SelectedEdgeId)
        && string.IsNullOrWhiteSpace(SelectedNodeId)
            ? Visibility.Collapsed
            : Visibility.Visible;

    public string SelectionInfoTitle
    {
        get
        {
            if (TryGetSelectedEdge(out _))
            {
                return "선택한 연결";
            }

            return TryGetSelectedNode(out _) ? "선택한 심볼" : string.Empty;
        }
    }

    public string SelectionInfoPrimary
    {
        get
        {
            if (TryGetSelectedEdge(out DiagramEdgeViewModel? edge) && edge is not null)
            {
                return $"{ResolveNodeDisplayName(edge.From)} -> {ResolveNodeDisplayName(edge.To)}";
            }

            if (TryGetSelectedNode(out DiagramNodeViewModel? node) && node is not null)
            {
                return FirstNotEmpty(node.Label, node.Id, "이름 없는 심볼");
            }

            return string.Empty;
        }
    }

    public string SelectionInfoSecondary
    {
        get
        {
            if (TryGetSelectedEdge(out DiagramEdgeViewModel? edge) && edge is not null)
            {
                string routeType = FirstNotEmpty(edge.RouteType, "연결 라인");
                return string.IsNullOrWhiteSpace(edge.Id)
                    ? routeType
                    : $"{routeType} · 태그 {edge.Id}";
            }

            if (TryGetSelectedNode(out DiagramNodeViewModel? node) && node is not null)
            {
                string nodeType = FirstNotEmpty(node.NodeType, "유형 정보 없음");
                return string.IsNullOrWhiteSpace(node.Id)
                    ? nodeType
                    : $"{nodeType} · 태그 {node.Id}";
            }

            return string.Empty;
        }
    }

    public string SelectionInfoTertiary
    {
        get
        {
            if (TryGetSelectedEdge(out DiagramEdgeViewModel? edge) && edge is not null)
            {
                bool hasSource = !string.IsNullOrWhiteSpace(edge.From) && _nodesById.ContainsKey(edge.From);
                bool hasTarget = !string.IsNullOrWhiteSpace(edge.To) && _nodesById.ContainsKey(edge.To);
                return hasSource && hasTarget
                    ? "양 끝 심볼을 함께 강조 중"
                    : "연결 심볼 정보가 부족해 확인 가능한 항목만 표시 중";
            }

            if (TryGetSelectedNode(out DiagramNodeViewModel? node) && node is not null)
            {
                int connectedEdgeCount = Edges.Count(edge => IsEdgeConnectedToNode(edge, node.Id));
                return connectedEdgeCount > 0
                    ? $"연결 라인 {connectedEdgeCount.ToString(CultureInfo.InvariantCulture)}개 강조 중"
                    : "연결 라인 정보 없음";
            }

            return string.Empty;
        }
    }

    public double OffsetX
    {
        get => _offsetX;
        private set => SetProperty(ref _offsetX, value);
    }

    public double OffsetY
    {
        get => _offsetY;
        private set => SetProperty(ref _offsetY, value);
    }

    public DiagramFitMode FitMode
    {
        get => _fitMode;
        private set => SetProperty(ref _fitMode, value);
    }

    public bool IsInitialFitReady
    {
        get => _isInitialFitReady;
        private set => SetProperty(ref _isInitialFitReady, value);
    }

    public void UpdateViewportSize(double viewportWidth, double viewportHeight, string trigger = "viewport")
    {
        if (viewportWidth <= MinimumUsableViewportDimension
            || viewportHeight <= MinimumUsableViewportDimension)
        {
            return;
        }

        _viewportWidth = viewportWidth;
        _viewportHeight = viewportHeight;

        if (!HasSettledViewportSize(viewportWidth, viewportHeight))
        {
            LogViewport(viewportWidth, viewportHeight);
            return;
        }

        if (FitMode == DiagramFitMode.Fit || !IsInitialFitReady)
        {
            string fitTrigger = _hasAppliedViewportFit
                ? "size-changed:" + trigger
                : "initial-fit:" + trigger;
            ApplyFitToViewport(fitTrigger);
            _hasAppliedViewportFit = true;
            IsInitialFitReady = true;
            LogViewport(viewportWidth, viewportHeight);
            return;
        }

        SetCamera(Zoom, OffsetX, OffsetY);
        IsInitialFitReady = true;
        LogViewport(viewportWidth, viewportHeight);
    }

    public void RequestViewportSettledFit(string trigger = "viewport-settled")
    {
        if (!HasSettledViewportSize(_viewportWidth, _viewportHeight))
        {
            return;
        }

        if (FitMode != DiagramFitMode.Fit && IsInitialFitReady)
        {
            return;
        }

        string fitTrigger = _hasAppliedViewportFit
            ? "settled-fit:" + trigger
            : "initial-fit:" + trigger;
        ApplyFitToViewport(fitTrigger);
        _hasAppliedViewportFit = true;
        IsInitialFitReady = true;
        LogViewport(_viewportWidth, _viewportHeight);
    }

    public void ResetToFit()
    {
        // Reset Fit: 사용자가 줌/팬을 어떻게 변경했더라도 fit 모드로 되돌리고
        // 컨테이너 크기를 100% 기준으로 콘텐츠를 다시 계산해 중앙 정렬한다.
        FitMode = DiagramFitMode.Fit;

        if (!HasSettledViewportSize(_viewportWidth, _viewportHeight))
        {
            // 뷰포트 크기가 아직 측정되지 않은 경우, 다음 SizeChanged에서 자동으로 fit이 적용된다.
            return;
        }

        ApplyFitToViewport("reset");
        _hasAppliedViewportFit = true;
        IsInitialFitReady = true;
    }

    public void SetRotationAngle(double angle)
    {
        double zoom = Zoom;
        double offsetX = OffsetX;
        double offsetY = OffsetY;
        double oldRotation = RotationAngle;
        bool canPreserveViewportCenter = HasSettledViewportSize(_viewportWidth, _viewportHeight)
            && zoom > 0d;

        Point localAnchor = default;
        if (canPreserveViewportCenter)
        {
            double viewportCenterX = _viewportWidth / 2d;
            double viewportCenterY = _viewportHeight / 2d;
            Point oldViewAnchor = new(
                (viewportCenterX - offsetX) / zoom,
                (viewportCenterY - offsetY) / zoom);
            localAnchor = InverseTransformViewPoint(oldViewAnchor, oldRotation);
        }

        RotationAngle = angle;
        FitMode = DiagramFitMode.Manual;

        if (!canPreserveViewportCenter)
        {
            SetCamera(zoom, offsetX, offsetY);
            return;
        }

        Point newViewAnchor = TransformLocalPoint(localAnchor.X, localAnchor.Y);
        double newOffsetX = (_viewportWidth / 2d) - (newViewAnchor.X * zoom);
        double newOffsetY = (_viewportHeight / 2d) - (newViewAnchor.Y * zoom);
        SetCamera(zoom, newOffsetX, newOffsetY);
    }

    public void ResetRotation()
    {
        SetRotationAngle(0d);
    }

    public void ZoomIn()
    {
        ZoomByStep(1);
    }

    public void ZoomOut()
    {
        ZoomByStep(-1);
    }

    public void ZoomAt(double viewportX, double viewportY, int wheelDelta)
    {
        if (wheelDelta == 0 || _viewportWidth <= 0d || _viewportHeight <= 0d || Zoom <= 0d)
        {
            return;
        }

        double oldZoom = Zoom;
        double wheelSteps = wheelDelta / (double)Mouse.MouseWheelDeltaForOneLine;
        double requestedZoom = oldZoom * Math.Pow(ZoomStepFactor, wheelSteps);
        double newZoom = ClampZoom(requestedZoom);

        FitMode = DiagramFitMode.Manual;

        if (Math.Abs(newZoom - oldZoom) < ZoomChangeEpsilon)
        {
            return;
        }

        double worldX = (viewportX - OffsetX) / oldZoom;
        double worldY = (viewportY - OffsetY) / oldZoom;
        double newOffsetX = viewportX - (worldX * newZoom);
        double newOffsetY = viewportY - (worldY * newZoom);

        SetCamera(newZoom, newOffsetX, newOffsetY);
    }

    public void BeginPan(double viewportX, double viewportY)
    {
        if (_viewportWidth <= MinimumUsableViewportDimension
            || _viewportHeight <= MinimumUsableViewportDimension)
        {
            return;
        }

        FitMode = DiagramFitMode.Manual;
        _isPanning = true;
        _panStartViewportX = viewportX;
        _panStartViewportY = viewportY;
        _panStartOffsetX = OffsetX;
        _panStartOffsetY = OffsetY;
    }

    public void UpdatePan(double viewportX, double viewportY)
    {
        if (!_isPanning)
        {
            return;
        }

        double offsetX = _panStartOffsetX + (viewportX - _panStartViewportX);
        double offsetY = _panStartOffsetY + (viewportY - _panStartViewportY);
        SetCamera(Zoom, offsetX, offsetY);
    }

    public void EndPan()
    {
        _isPanning = false;
    }

    public void SetHoveredEdge(string? edgeId)
    {
        string normalizedEdgeId = NormalizeSelectionId(edgeId);
        if (!string.IsNullOrWhiteSpace(normalizedEdgeId) && !_edgesById.ContainsKey(normalizedEdgeId))
        {
            normalizedEdgeId = string.Empty;
        }

        if (HoveredEdgeId == normalizedEdgeId)
        {
            return;
        }

        HoveredEdgeId = normalizedEdgeId;
        RefreshInteractionState();
    }

    public void SetHoveredNode(string? nodeId)
    {
        string normalizedNodeId = NormalizeSelectionId(nodeId);
        if (!string.IsNullOrWhiteSpace(normalizedNodeId) && !_nodesById.ContainsKey(normalizedNodeId))
        {
            normalizedNodeId = string.Empty;
        }

        if (HoveredNodeId == normalizedNodeId)
        {
            return;
        }

        HoveredNodeId = normalizedNodeId;
        RefreshInteractionState();
    }

    public void SelectEdge(string? edgeId)
    {
        string normalizedEdgeId = NormalizeSelectionId(edgeId);
        if (!string.IsNullOrWhiteSpace(normalizedEdgeId) && !_edgesById.ContainsKey(normalizedEdgeId))
        {
            normalizedEdgeId = string.Empty;
        }

        CancelFlowHighlight();
        SelectedNodeId = string.Empty;
        SelectedEdgeId = normalizedEdgeId;
        RefreshInteractionState();
    }

    public void SelectNode(string? nodeId)
    {
        string normalizedNodeId = NormalizeSelectionId(nodeId);
        if (!string.IsNullOrWhiteSpace(normalizedNodeId) && !_nodesById.ContainsKey(normalizedNodeId))
        {
            normalizedNodeId = string.Empty;
        }

        CancelFlowHighlight();
        SelectedEdgeId = string.Empty;
        SelectedNodeId = normalizedNodeId;
        RefreshInteractionState();
        StartFlowHighlight(normalizedNodeId);
    }

    public void ClearSelection()
    {
        CancelFlowHighlight();
        HoveredEdgeId = string.Empty;
        HoveredNodeId = string.Empty;
        SelectedEdgeId = string.Empty;
        SelectedNodeId = string.Empty;
        RefreshInteractionState();
    }

    public void SetManualCamera(double zoom, double offsetX, double offsetY)
    {
        FitMode = DiagramFitMode.Manual;
        SetCamera(zoom, offsetX, offsetY);
    }

    private void ApplyFitToViewport(string trigger)
    {
        if (!HasSettledViewportSize(_viewportWidth, _viewportHeight))
        {
            return;
        }

        _lastFitTrigger = trigger;
        Rect bounds = ViewContentBounds;

        if (!HasUsableBounds(bounds))
        {
            // 콘텐츠 정보가 없으면 기본 줌 1.0으로 두고 뷰포트 중앙에 위치시킨다.
            _lastFitScale = 1d;
            SetFitCamera(1d, _viewportWidth / 2d, _viewportHeight / 2d);
            return;
        }

        // 1) 컨테이너의 너비/높이 100%를 기준으로, 비율형 패딩(약 4%, [12,56]px)을 좌우/상하 양쪽에서 제거한다.
        (double horizontalPadding, double verticalPadding) = ResolveFitPadding(bounds, _viewportWidth, _viewportHeight);

        double availableWidth = Math.Max(1d, _viewportWidth - (horizontalPadding * 2d));
        double availableHeight = Math.Max(1d, _viewportHeight - (verticalPadding * 2d));

        // 2) 종횡비(Aspect Ratio)를 유지하면서 컨테이너에 contain되도록 두 비율 중 더 작은 쪽을 채택.
        //    fitZoom * bounds.Width  <= availableWidth
        //    fitZoom * bounds.Height <= availableHeight
        double fitZoom = ClampFitZoom(ResolveInitialFitZoom(bounds, availableWidth, availableHeight));
        _lastFitScale = fitZoom;

        // 3) 콘텐츠 바운딩 박스 중심점(월드 좌표)을 뷰포트 정중앙으로 이동시키는 오프셋을 산출.
        //    viewportPos = worldPos * zoom + offset
        //    => offset = viewportCenter - worldCenter * zoom
        double worldCenterX = bounds.X + (bounds.Width / 2d);
        double worldCenterY = bounds.Y + (bounds.Height / 2d);
        double viewportCenterX = _viewportWidth / 2d;
        double viewportCenterY = _viewportHeight / 2d;

        double centeredOffsetX = viewportCenterX - (worldCenterX * fitZoom);
        double centeredOffsetY = viewportCenterY - (worldCenterY * fitZoom);

        // 4) 서브픽셀 진동 방지를 위해 0.5px 단위로 반올림.
        centeredOffsetX = Math.Round(centeredOffsetX * 2d) / 2d;
        centeredOffsetY = Math.Round(centeredOffsetY * 2d) / 2d;

        SetFitCamera(fitZoom, centeredOffsetX, centeredOffsetY);

        Rect actualLocalBounds = UnionBounds(FitContentBounds, ComputeActualFitVisualLocalBounds());
        Rect actualViewBounds = BuildRotatedViewportBounds(actualLocalBounds);
        if (HasUsableBounds(actualViewBounds) && !AreClose(bounds, actualViewBounds))
        {
            (double actualHorizontalPadding, double actualVerticalPadding) = ResolveFitPadding(actualViewBounds, _viewportWidth, _viewportHeight);
            double actualAvailableWidth = Math.Max(1d, _viewportWidth - (actualHorizontalPadding * 2d));
            double actualAvailableHeight = Math.Max(1d, _viewportHeight - (actualVerticalPadding * 2d));

            fitZoom = ClampFitZoom(ResolveInitialFitZoom(actualViewBounds, actualAvailableWidth, actualAvailableHeight));
            _lastFitScale = fitZoom;

            double actualCenterX = actualViewBounds.X + (actualViewBounds.Width / 2d);
            double actualCenterY = actualViewBounds.Y + (actualViewBounds.Height / 2d);
            centeredOffsetX = (_viewportWidth / 2d) - (actualCenterX * fitZoom);
            centeredOffsetY = (_viewportHeight / 2d) - (actualCenterY * fitZoom);
            centeredOffsetX = Math.Round(centeredOffsetX * 2d) / 2d;
            centeredOffsetY = Math.Round(centeredOffsetY * 2d) / 2d;
            bounds = actualViewBounds;

            SetFitCamera(fitZoom, centeredOffsetX, centeredOffsetY);
        }

        LogFitComputation(bounds, fitZoom, centeredOffsetX, centeredOffsetY);
    }

    private Rect ViewContentBounds => BuildRotatedViewportBounds(FitContentBounds);

    private Rect ViewRenderBounds => BuildRotatedViewportBounds(ContentBounds);

    private Rect BuildRotatedViewportBounds(Rect localBounds)
    {
        if (!HasUsableBounds(localBounds))
        {
            return localBounds;
        }

        Point[] corners =
        [
            TransformLocalPoint(localBounds.Left, localBounds.Top),
            TransformLocalPoint(localBounds.Right, localBounds.Top),
            TransformLocalPoint(localBounds.Right, localBounds.Bottom),
            TransformLocalPoint(localBounds.Left, localBounds.Bottom)
        ];

        double minX = corners.Min(point => point.X);
        double minY = corners.Min(point => point.Y);
        double maxX = corners.Max(point => point.X);
        double maxY = corners.Max(point => point.Y);

        return new Rect(minX, minY, Math.Max(1d, maxX - minX), Math.Max(1d, maxY - minY));
    }

    private Point TransformLocalPoint(double x, double y)
    {
        return TransformLocalPoint(x, y, RotationAngle);
    }

    private Point TransformLocalPoint(double x, double y, double rotationAngle)
    {
        return NormalizeRotation(rotationAngle) switch
        {
            90d => new Point(ContentBounds.Height - y, x),
            180d => new Point(ContentBounds.Width - x, ContentBounds.Height - y),
            270d => new Point(y, ContentBounds.Width - x),
            _ => new Point(x, y)
        };
    }

    private Point InverseTransformViewPoint(Point point, double rotationAngle)
    {
        return NormalizeRotation(rotationAngle) switch
        {
            90d => new Point(point.Y, ContentBounds.Height - point.X),
            180d => new Point(ContentBounds.Width - point.X, ContentBounds.Height - point.Y),
            270d => new Point(ContentBounds.Width - point.Y, point.X),
            _ => point
        };
    }

    private Rect ComputeActualVisualLocalBounds()
    {
        Rect bounds = Rect.Empty;

        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = Math.Max(node.DisplayStrokeThickness, node.DisplayBorderThickness)
                + SymbolVisualMargin
                + SelectionOutlineVisualMargin;
            bounds.Union(BuildRotatedRectBounds(
                node.DisplayX + ContentTranslateX,
                node.DisplayY + ContentTranslateY,
                Math.Max(1d, node.DisplayWidth),
                Math.Max(1d, node.DisplayHeight),
                node.Rotation,
                padding));

            if (node.LabelVisibility == Visibility.Visible && !string.IsNullOrWhiteSpace(node.DisplayLabel))
            {
                double labelWidth = Math.Max(node.LabelMaxWidth, EstimateAnnotationWidth(node.DisplayLabel, node.DisplayLabelFontSize));
                double labelHeight = Math.Max(node.DisplayLabelFontSize * 2.4d, 1d);
                double centerX = node.DisplayX + (node.DisplayWidth / 2d) + ContentTranslateX;
                bounds.Union(new Rect(
                    centerX - (labelWidth / 2d) - LabelVisualMargin,
                    node.DisplayY + node.DisplayHeight + 8d + ContentTranslateY - LabelVisualMargin,
                    labelWidth + (LabelVisualMargin * 2d),
                    labelHeight + 36d + (LabelVisualMargin * 2d)));
            }
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = Math.Max(0d, edge.DisplayStrokeThickness / 2d)
                + LineStrokeVisualMargin
                + SelectionOutlineVisualMargin;
            foreach (DiagramSegment segment in edge.Segments)
            {
                bounds.Union(BuildSegmentBounds(
                    segment.X1 + ContentTranslateX,
                    segment.Y1 + ContentTranslateY,
                    segment.X2 + ContentTranslateX,
                    segment.Y2 + ContentTranslateY,
                    padding));
            }
        }

        foreach (DiagramPanelViewModel panel in Panels)
        {
            if (panel.Visibility == Visibility.Visible)
            {
                bounds.Union(new Rect(
                    panel.X + ContentTranslateX - SymbolVisualMargin,
                    panel.Y + ContentTranslateY - SymbolVisualMargin,
                    Math.Max(1d, panel.Width) + (SymbolVisualMargin * 2d),
                    Math.Max(1d, panel.Height) + (SymbolVisualMargin * 2d)));
            }
        }

        foreach (DiagramAnnotationViewModel annotation in Annotations)
        {
            if (annotation.Visibility != Visibility.Visible || annotation.DisplayVisibility != Visibility.Visible)
            {
                continue;
            }

            double width = annotation.Width > 0d
                ? annotation.Width
                : EstimateAnnotationWidth(annotation.DisplayText, annotation.DisplayFontSize);
            double height = annotation.Height > 0d
                ? annotation.Height
                : Math.Max(annotation.DisplayFontSize * 1.4d, 1d);
            bounds.Union(new Rect(
                annotation.X + ContentTranslateX - AnnotationVisualMargin,
                annotation.Y + ContentTranslateY - AnnotationVisualMargin,
                width + (AnnotationVisualMargin * 2d),
                height + (AnnotationVisualMargin * 2d)));
        }

        return bounds.IsEmpty ? ContentBounds : bounds;
    }

    private Rect ComputeActualFitVisualLocalBounds()
    {
        Rect bounds = Rect.Empty;

        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = Math.Max(node.DisplayStrokeThickness, node.DisplayBorderThickness)
                + SymbolVisualMargin
                + SelectionOutlineVisualMargin;
            bounds.Union(BuildRotatedRectBounds(
                node.DisplayX + ContentTranslateX,
                node.DisplayY + ContentTranslateY,
                Math.Max(1d, node.DisplayWidth),
                Math.Max(1d, node.DisplayHeight),
                node.Rotation,
                padding));

            if (node.LabelVisibility == Visibility.Visible && !string.IsNullOrWhiteSpace(node.DisplayLabel))
            {
                double labelWidth = Math.Max(node.LabelMaxWidth, EstimateAnnotationWidth(node.DisplayLabel, node.DisplayLabelFontSize));
                double labelHeight = Math.Max(node.DisplayLabelFontSize * 2.4d, 1d);
                double centerX = node.DisplayX + (node.DisplayWidth / 2d) + ContentTranslateX;
                bounds.Union(new Rect(
                    centerX - (labelWidth / 2d) - LabelVisualMargin,
                    node.DisplayY + node.DisplayHeight + 8d + ContentTranslateY - LabelVisualMargin,
                    labelWidth + (LabelVisualMargin * 2d),
                    labelHeight + 36d + (LabelVisualMargin * 2d)));
            }
        }

        foreach (DiagramEdgeViewModel edge in _fitIncludedEdges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = Math.Max(0d, edge.DisplayStrokeThickness / 2d)
                + LineStrokeVisualMargin
                + SelectionOutlineVisualMargin;
            foreach (DiagramSegment segment in edge.Segments)
            {
                if (IsZeroLengthSegment(segment))
                {
                    continue;
                }

                bounds.Union(BuildSegmentBounds(
                    segment.X1 + ContentTranslateX,
                    segment.Y1 + ContentTranslateY,
                    segment.X2 + ContentTranslateX,
                    segment.Y2 + ContentTranslateY,
                    padding));
            }
        }

        return bounds.IsEmpty ? FitContentBounds : bounds;
    }

    private static Rect BuildRotatedRectBounds(double x, double y, double width, double height, double rotation, double padding)
    {
        double normalizedPadding = Math.Max(0d, padding);
        if (Math.Abs(rotation % 360d) < ZoomChangeEpsilon)
        {
            return new Rect(
                x - normalizedPadding,
                y - normalizedPadding,
                Math.Max(1d, width + (normalizedPadding * 2d)),
                Math.Max(1d, height + (normalizedPadding * 2d)));
        }

        double radians = rotation * Math.PI / 180d;
        double cos = Math.Cos(radians);
        double sin = Math.Sin(radians);
        double centerX = x + (width / 2d);
        double centerY = y + (height / 2d);
        Point[] corners =
        [
            Rotate(x, y),
            Rotate(x + width, y),
            Rotate(x + width, y + height),
            Rotate(x, y + height)
        ];

        double minX = corners.Min(point => point.X) - normalizedPadding;
        double minY = corners.Min(point => point.Y) - normalizedPadding;
        double maxX = corners.Max(point => point.X) + normalizedPadding;
        double maxY = corners.Max(point => point.Y) + normalizedPadding;

        return new Rect(minX, minY, Math.Max(1d, maxX - minX), Math.Max(1d, maxY - minY));

        Point Rotate(double px, double py)
        {
            double dx = px - centerX;
            double dy = py - centerY;
            return new Point(
                centerX + (dx * cos) - (dy * sin),
                centerY + (dx * sin) + (dy * cos));
        }
    }

    private static Rect BuildSegmentBounds(double x1, double y1, double x2, double y2, double padding)
    {
        double normalizedPadding = Math.Max(0d, padding);
        double minX = Math.Min(x1, x2) - normalizedPadding;
        double minY = Math.Min(y1, y2) - normalizedPadding;
        double maxX = Math.Max(x1, x2) + normalizedPadding;
        double maxY = Math.Max(y1, y2) + normalizedPadding;

        return new Rect(minX, minY, Math.Max(1d, maxX - minX), Math.Max(1d, maxY - minY));
    }

    private static Rect UnionBounds(Rect first, Rect second)
    {
        if (!HasUsableBounds(first))
        {
            return second;
        }

        if (!HasUsableBounds(second))
        {
            return first;
        }

        first.Union(second);
        return first;
    }

    private static bool AreClose(Rect first, Rect second)
    {
        const double epsilon = 0.5d;
        return Math.Abs(first.X - second.X) <= epsilon
            && Math.Abs(first.Y - second.Y) <= epsilon
            && Math.Abs(first.Width - second.Width) <= epsilon
            && Math.Abs(first.Height - second.Height) <= epsilon;
    }

    private void LogFitComputation(Rect bounds, double zoom, double offsetX, double offsetY)
    {
        double finalWidth = bounds.Width * zoom;
        double finalHeight = bounds.Height * zoom;
        double finalLeft = offsetX + (bounds.X * zoom);
        double finalTop = offsetY + (bounds.Y * zoom);
        Rect actualLocalBounds = ComputeActualVisualLocalBounds();
        Rect actualViewBounds = BuildRotatedViewportBounds(actualLocalBounds);
        double actualDeltaX = Math.Max(0d, Math.Abs(actualViewBounds.X - bounds.X));
        double actualDeltaY = Math.Max(0d, Math.Abs(actualViewBounds.Y - bounds.Y));
        double actualDeltaWidth = Math.Max(0d, Math.Abs(actualViewBounds.Width - bounds.Width));
        double actualDeltaHeight = Math.Max(0d, Math.Abs(actualViewBounds.Height - bounds.Height));
        bool contains = finalLeft >= -0.5d
            && finalTop >= -0.5d
            && finalLeft + finalWidth <= _viewportWidth + 0.5d
            && finalTop + finalHeight <= _viewportHeight + 0.5d;

        Debug.WriteLine(
            string.Create(
                CultureInfo.InvariantCulture,
                $"[DiagramFit] trigger={_lastFitTrigger}, viewportActual={_viewportWidth:0.##}x{_viewportHeight:0.##}, sceneBounds={FormatRect(_fitBoundsSnapshot.SceneBounds)}, nodeBounds={FormatRect(_fitBoundsSnapshot.NodeBounds)}, allEdgeBounds={FormatRect(_fitBoundsSnapshot.AllEdgeBounds)}, connectedEdgeBounds={FormatRect(_fitBoundsSnapshot.ConnectedEdgeBounds)}, fitCandidateBounds={FormatRect(_fitBoundsSnapshot.FitCandidateBounds)}, finalFitUsedBounds={FormatRect(_fitBoundsSnapshot.FinalFitBounds)}, fitFallback={_fitBoundsSnapshot.Fallback}, excludedEdges={_fitBoundsSnapshot.ExcludedEdgeCount}, excludedSegments={_fitBoundsSnapshot.ExcludedSegmentCount}, exclusionReasons=[{FormatReasonCounts(_fitBoundsSnapshot.ExclusionReasonCounts)}], rawGeometryBounds={RawGeometryBounds.X:0.##},{RawGeometryBounds.Y:0.##},{RawGeometryBounds.Right:0.##},{RawGeometryBounds.Bottom:0.##}, visualInflatedBounds={VisualInflatedBounds.X:0.##},{VisualInflatedBounds.Y:0.##},{VisualInflatedBounds.Width:0.##}x{VisualInflatedBounds.Height:0.##}, rawMinMax={RawContentBounds.X:0.##},{RawContentBounds.Y:0.##},{RawContentBounds.Right:0.##},{RawContentBounds.Bottom:0.##}, normalized={ContentBounds.Width:0.##}x{ContentBounds.Height:0.##}, rotation={RotationAngle:0}, rotated={bounds.X:0.##},{bounds.Y:0.##},{bounds.Width:0.##}x{bounds.Height:0.##}, zoom={zoom:0.####}, offset={offsetX:0.##},{offsetY:0.##}, finalRect={finalLeft:0.##},{finalTop:0.##},{finalWidth:0.##}x{finalHeight:0.##}, insideViewport={contains}, actualVisualBounds={actualViewBounds.X:0.##},{actualViewBounds.Y:0.##},{actualViewBounds.Width:0.##}x{actualViewBounds.Height:0.##}, actualVsFitDelta={actualDeltaX:0.##},{actualDeltaY:0.##},{actualDeltaWidth:0.##},{actualDeltaHeight:0.##}"));
    }

    private Rect ComputeSourceContentBounds(bool includeVisualInflation)
    {
        double minX = double.PositiveInfinity;
        double minY = double.PositiveInfinity;
        double maxX = double.NegativeInfinity;
        double maxY = double.NegativeInfinity;
        bool hasAnyContent = false;

        void Include(double x, double y)
        {
            if (double.IsNaN(x) || double.IsNaN(y) || double.IsInfinity(x) || double.IsInfinity(y))
            {
                return;
            }

            if (x < minX) { minX = x; }
            if (y < minY) { minY = y; }
            if (x > maxX) { maxX = x; }
            if (y > maxY) { maxY = y; }
            hasAnyContent = true;
        }

        void IncludeRect(double x, double y, double width, double height, double padding = 0d)
        {
            double normalizedWidth = Math.Max(0d, width);
            double normalizedHeight = Math.Max(0d, height);
            double normalizedPadding = Math.Max(0d, padding);

            Include(x - normalizedPadding, y - normalizedPadding);
            Include(x + normalizedWidth + normalizedPadding, y + normalizedHeight + normalizedPadding);
        }

        void IncludeRotatedRect(double x, double y, double width, double height, double rotation, double padding)
        {
            if (Math.Abs(rotation % 360d) < 0.0001d)
            {
                IncludeRect(x, y, width, height, padding);
                return;
            }

            double radians = rotation * Math.PI / 180d;
            double cos = Math.Cos(radians);
            double sin = Math.Sin(radians);
            double centerX = x + (width / 2d);
            double centerY = y + (height / 2d);
            double localMinX = double.PositiveInfinity;
            double localMinY = double.PositiveInfinity;
            double localMaxX = double.NegativeInfinity;
            double localMaxY = double.NegativeInfinity;

            foreach ((double cornerX, double cornerY) in new[]
            {
                (x, y),
                (x + width, y),
                (x + width, y + height),
                (x, y + height),
            })
            {
                double dx = cornerX - centerX;
                double dy = cornerY - centerY;
                double rotatedX = centerX + (dx * cos) - (dy * sin);
                double rotatedY = centerY + (dx * sin) + (dy * cos);
                if (double.IsNaN(rotatedX) || double.IsNaN(rotatedY) || double.IsInfinity(rotatedX) || double.IsInfinity(rotatedY))
                {
                    continue;
                }

                if (rotatedX < localMinX) { localMinX = rotatedX; }
                if (rotatedY < localMinY) { localMinY = rotatedY; }
                if (rotatedX > localMaxX) { localMaxX = rotatedX; }
                if (rotatedY > localMaxY) { localMaxY = rotatedY; }
            }

            if (localMinX <= localMaxX && localMinY <= localMaxY)
            {
                IncludeRect(localMinX, localMinY, localMaxX - localMinX, localMaxY - localMinY, padding);
            }
        }

        void IncludeNodeLabel(DiagramNodeViewModel node)
        {
            if (string.IsNullOrWhiteSpace(node.Label))
            {
                return;
            }

            double labelWidth = EstimateAnnotationWidth(node.Label, node.LabelFontSize);
            double labelHeight = Math.Max(node.LabelFontSize * 2.4d, 1d);
            double labelPadding = includeVisualInflation ? LabelVisualMargin : 0d;
            double centerX = node.X + (node.Width / 2d);
            IncludeRect(
                centerX - (labelWidth / 2d),
                node.Y + node.Height + 8d,
                labelWidth,
                labelHeight + 36d,
                labelPadding);
        }

        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible)
            {
                continue;
            }

            double width = Math.Max(0d, node.Width);
            double height = Math.Max(0d, node.Height);
            double padding = includeVisualInflation
                ? Math.Max(node.StrokeThickness, node.BorderThickness) + SymbolVisualMargin + SelectionOutlineVisualMargin
                : 0d;
            IncludeRotatedRect(node.X, node.Y, width, height, node.Rotation, padding);
            IncludeNodeLabel(node);
        }

        foreach (DiagramPanelViewModel panel in Panels)
        {
            if (panel.Visibility != Visibility.Visible)
            {
                continue;
            }

            double width = Math.Max(0d, panel.Width);
            double height = Math.Max(0d, panel.Height);
            double padding = includeVisualInflation
                ? panel.BorderThickness + SymbolVisualMargin
                : 0d;
            IncludeRect(panel.X, panel.Y, width, height, padding);
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = includeVisualInflation
                ? Math.Max(0d, edge.StrokeThickness / 2d) + LineStrokeVisualMargin + SelectionOutlineVisualMargin
                : 0d;

            foreach (DiagramSegment segment in edge.Segments)
            {
                Include(segment.X1 - padding, segment.Y1 - padding);
                Include(segment.X1 + padding, segment.Y1 + padding);
                Include(segment.X2 - padding, segment.Y2 - padding);
                Include(segment.X2 + padding, segment.Y2 + padding);
            }
        }

        foreach (DiagramAnnotationViewModel annotation in Annotations)
        {
            if (annotation.Visibility != Visibility.Visible)
            {
                continue;
            }

            double width = annotation.Width > 0d
                ? annotation.Width
                : EstimateAnnotationWidth(annotation.Text, annotation.FontSize);
            double height = annotation.Height > 0d
                ? annotation.Height
                : Math.Max(annotation.FontSize * 1.4d, 1d);

            IncludeRect(annotation.X, annotation.Y, width, height, includeVisualInflation ? AnnotationVisualMargin : 0d);
        }

        // 콘텐츠가 비어 있으면 scene이 선언한 (0,0)-(SceneWidth, SceneHeight)로 폴백.
        if (!hasAnyContent)
        {
            double fallbackWidth = SceneWidth > 0d ? SceneWidth : 0d;
            double fallbackHeight = SceneHeight > 0d ? SceneHeight : 0d;
            return new Rect(0d, 0d, fallbackWidth, fallbackHeight);
        }

        // 단일 점만 들어 있어 width/height가 0인 경우를 위해 최소 크기를 부여.
        double width0 = Math.Max(0d, maxX - minX);
        double height0 = Math.Max(0d, maxY - minY);
        if (width0 <= 0d) { width0 = 1d; }
        if (height0 <= 0d) { height0 = 1d; }

        return new Rect(minX, minY, width0, height0);
    }

    private DiagramFitBoundsSnapshot ComputeFitBoundsSnapshot(bool includeVisualInflation)
    {
        // Backend-provided process/visual bounds can be prioritized here when the DTO contract is added.
        Rect sceneBounds = BuildSceneBounds();
        Rect nodeBounds = ComputeNodeFitBounds(includeVisualInflation);
        Rect labelBounds = ComputeNodeLabelFitBounds(includeVisualInflation, textLikeOnly: false);
        Rect textNodeLabelBounds = ComputeNodeLabelFitBounds(includeVisualInflation, textLikeOnly: true);
        Rect annotationBounds = ComputeAnnotationFitBounds(includeVisualInflation);
        Rect panelBounds = ComputePanelFitBounds(includeVisualInflation);
        Rect allEdgeBounds = Rect.Empty;
        Rect connectedEdgeBounds = Rect.Empty;
        Rect frameEdgeBounds = Rect.Empty;
        Rect filteredEdgeBounds = Rect.Empty;
        List<DiagramEdgeViewModel> includedEdges = [];
        Dictionary<string, int> reasonCounts = new(StringComparer.Ordinal);
        int excludedEdgeCount = 0;
        int excludedSegmentCount = 0;
        double sceneLongSide = Math.Max(Math.Max(sceneBounds.Width, sceneBounds.Height), Math.Max(RenderWidth, RenderHeight));
        double shortEdgeLength = Math.Max(8d, sceneLongSide * FitDisconnectedShortEdgeRatio);
        Rect expandedNodeBounds = InflateBounds(
            nodeBounds,
            Math.Max(FitDisconnectedNodeInflateMin, sceneLongSide * FitDisconnectedNodeInflateRatio));
        Rect fitCandidateBounds = Rect.Empty;

        if (HasUsableBounds(nodeBounds))
        {
            fitCandidateBounds.Union(nodeBounds);
        }

        if (HasUsableBounds(textNodeLabelBounds))
        {
            fitCandidateBounds.Union(textNodeLabelBounds);
        }

        if (HasUsableBounds(annotationBounds))
        {
            fitCandidateBounds.Union(annotationBounds);
        }

        if (HasUsableBounds(panelBounds))
        {
            fitCandidateBounds.Union(panelBounds);
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            EdgeFitGeometry geometry = BuildEdgeFitGeometry(edge, includeVisualInflation);
            if (HasUsableBounds(geometry.AllBounds))
            {
                allEdgeBounds.Union(geometry.AllBounds);
            }

            excludedSegmentCount += geometry.ZeroLengthSegmentCount;

            if (edge.Segments.Count == 0)
            {
                excludedEdgeCount++;
                AddReason(reasonCounts, "empty-segments");
                continue;
            }

            if (!HasUsableBounds(geometry.NonZeroBounds))
            {
                excludedEdgeCount++;
                AddReason(reasonCounts, "zero-length-only");
                continue;
            }

            bool hasSourceEndpoint = !string.IsNullOrWhiteSpace(edge.From);
            bool hasTargetEndpoint = !string.IsNullOrWhiteSpace(edge.To);
            bool hasEmptyEndpoints = !hasSourceEndpoint && !hasTargetEndpoint;
            bool hasResolvedSourceEndpoint = hasSourceEndpoint
                && _nodesById.TryGetValue(edge.From, out DiagramNodeViewModel? sourceNode)
                && sourceNode.Visibility == Visibility.Visible;
            bool hasResolvedTargetEndpoint = hasTargetEndpoint
                && _nodesById.TryGetValue(edge.To, out DiagramNodeViewModel? targetNode)
                && targetNode.Visibility == Visibility.Visible;
            bool hasUnresolvedEndpoint = (hasSourceEndpoint || hasTargetEndpoint)
                && (!hasResolvedSourceEndpoint || !hasResolvedTargetEndpoint);
            bool isConnected = hasResolvedSourceEndpoint && hasResolvedTargetEndpoint;
            if (isConnected)
            {
                connectedEdgeBounds.Union(geometry.NonZeroBounds);
                fitCandidateBounds.Union(geometry.NonZeroBounds);
                includedEdges.Add(edge);
                continue;
            }

            if (IsFrameAroundNodeBounds(geometry.NonZeroBounds, nodeBounds, sceneLongSide))
            {
                frameEdgeBounds.Union(geometry.NonZeroBounds);
                excludedEdgeCount++;
                AddReason(reasonCounts, hasUnresolvedEndpoint
                    ? "unresolved-endpoints-frame-around-content"
                    : "frame-around-content");
                continue;
            }

            bool hasNodes = HasUsableBounds(nodeBounds);
            bool nearProcessNodes = hasNodes && geometry.NonZeroBounds.IntersectsWith(expandedNodeBounds);
            bool exteriorSmall = IsExteriorSmallDisconnectedEdge(geometry.NonZeroBounds, sceneBounds, sceneLongSide);
            bool shortDisconnected = geometry.TotalNonZeroLength <= shortEdgeLength;

            if (hasNodes && !nearProcessNodes)
            {
                excludedEdgeCount++;
                AddReason(reasonCounts, ResolveDisconnectedEdgeFitReason(
                    hasEmptyEndpoints,
                    hasUnresolvedEndpoint,
                    exteriorSmall,
                    "outside-node-area"));
                continue;
            }

            if (shortDisconnected)
            {
                excludedEdgeCount++;
                AddReason(reasonCounts, ResolveDisconnectedEdgeFitReason(
                    hasEmptyEndpoints,
                    hasUnresolvedEndpoint,
                    false,
                    "short"));
                continue;
            }

            if (exteriorSmall)
            {
                excludedEdgeCount++;
                AddReason(reasonCounts, ResolveDisconnectedEdgeFitReason(
                    hasEmptyEndpoints,
                    hasUnresolvedEndpoint,
                    exteriorSmall,
                    "outer-decoration"));
                continue;
            }

            filteredEdgeBounds.Union(geometry.NonZeroBounds);
            fitCandidateBounds.Union(geometry.NonZeroBounds);
            includedEdges.Add(edge);
        }

        Rect finalFitBounds = fitCandidateBounds;
        string fallback = "primary-content";

        if (!HasUsableBounds(finalFitBounds))
        {
            finalFitBounds = filteredEdgeBounds;
            fallback = "filtered-edge";
        }

        if (!HasUsableBounds(finalFitBounds))
        {
            finalFitBounds = allEdgeBounds;
            fallback = "all-edge";
        }

        if (!HasUsableBounds(finalFitBounds))
        {
            finalFitBounds = RawContentBounds;
            fallback = "render-bounds";
        }

        if (!HasUsableBounds(finalFitBounds))
        {
            finalFitBounds = sceneBounds;
            fallback = "scene";
        }

        if (HasUsableBounds(nodeBounds))
        {
            finalFitBounds.Union(nodeBounds);
        }

        Rect combinedVisualBounds = ComputeCombinedVisualBounds(
            nodeBounds,
            allEdgeBounds,
            annotationBounds,
            panelBounds,
            labelBounds);

        return new DiagramFitBoundsSnapshot(
            sceneBounds,
            nodeBounds,
            allEdgeBounds,
            annotationBounds,
            panelBounds,
            labelBounds,
            combinedVisualBounds,
            connectedEdgeBounds,
            fitCandidateBounds,
            finalFitBounds,
            excludedEdgeCount,
            excludedSegmentCount,
            reasonCounts,
            includedEdges,
            fallback);
    }

    private Rect ComputeNodeFitBounds(bool includeVisualInflation)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = includeVisualInflation
                ? Math.Max(node.StrokeThickness, node.BorderThickness) + SymbolVisualMargin + SelectionOutlineVisualMargin
                : 0d;
            bounds.Union(BuildRotatedRectBounds(
                node.X,
                node.Y,
                Math.Max(1d, node.Width),
                Math.Max(1d, node.Height),
                node.Rotation,
                padding));
        }

        return bounds;
    }

    private Rect ComputeNodeLabelFitBounds(bool includeVisualInflation, bool textLikeOnly)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible
                || string.IsNullOrWhiteSpace(node.Label)
                || (textLikeOnly && !node.IsTextLikeNode))
            {
                continue;
            }

            double labelWidth = EstimateAnnotationWidth(node.Label, node.LabelFontSize);
            double labelHeight = Math.Max(node.LabelFontSize * 2.4d, 1d);
            double labelPadding = includeVisualInflation ? LabelVisualMargin : 0d;
            double centerX = node.X + (node.Width / 2d);
            bounds.Union(new Rect(
                centerX - (labelWidth / 2d) - labelPadding,
                node.Y + node.Height + 8d - labelPadding,
                labelWidth + (labelPadding * 2d),
                labelHeight + 36d + (labelPadding * 2d)));
        }

        return bounds;
    }

    private Rect ComputePanelFitBounds(bool includeVisualInflation)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramPanelViewModel panel in Panels)
        {
            if (panel.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = includeVisualInflation
                ? panel.BorderThickness + SymbolVisualMargin
                : 0d;
            bounds.Union(new Rect(
                panel.X - padding,
                panel.Y - padding,
                Math.Max(1d, panel.Width) + (padding * 2d),
                Math.Max(1d, panel.Height) + (padding * 2d)));
        }

        return bounds;
    }

    private Rect ComputeAnnotationFitBounds(bool includeVisualInflation)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramAnnotationViewModel annotation in Annotations)
        {
            if (annotation.Visibility != Visibility.Visible)
            {
                continue;
            }

            double width = annotation.Width > 0d
                ? annotation.Width
                : EstimateAnnotationWidth(annotation.Text, annotation.FontSize);
            double height = annotation.Height > 0d
                ? annotation.Height
                : Math.Max(annotation.FontSize * 1.4d, 1d);
            double padding = includeVisualInflation ? AnnotationVisualMargin : 0d;
            bounds.Union(new Rect(
                annotation.X - padding,
                annotation.Y - padding,
                width + (padding * 2d),
                height + (padding * 2d)));
        }

        return bounds;
    }

    private static Rect ComputeCombinedVisualBounds(params Rect[] bounds)
    {
        Rect combinedBounds = Rect.Empty;
        foreach (Rect candidate in bounds)
        {
            if (HasUsableBounds(candidate))
            {
                combinedBounds.Union(candidate);
            }
        }

        return combinedBounds;
    }

    private EdgeFitGeometry BuildEdgeFitGeometry(DiagramEdgeViewModel edge, bool includeVisualInflation)
    {
        Rect allBounds = Rect.Empty;
        Rect nonZeroBounds = Rect.Empty;
        double padding = includeVisualInflation
            ? Math.Max(0d, edge.StrokeThickness / 2d) + LineStrokeVisualMargin + SelectionOutlineVisualMargin
            : 0d;
        int zeroLengthSegmentCount = 0;
        double totalNonZeroLength = 0d;

        foreach (DiagramSegment segment in edge.Segments)
        {
            Rect segmentBounds = BuildSegmentBounds(segment.X1, segment.Y1, segment.X2, segment.Y2, padding);
            if (HasUsableBounds(segmentBounds))
            {
                allBounds.Union(segmentBounds);
            }

            double length = GetSegmentLength(segment);
            if (length <= FitZeroLengthSegmentTolerance)
            {
                zeroLengthSegmentCount++;
                continue;
            }

            totalNonZeroLength += length;
            nonZeroBounds.Union(segmentBounds);
        }

        return new EdgeFitGeometry(allBounds, nonZeroBounds, zeroLengthSegmentCount, totalNonZeroLength);
    }

    private Rect TranslateBoundsToContent(Rect bounds)
    {
        if (!HasUsableBounds(bounds))
        {
            return ContentBounds;
        }

        return new Rect(
            bounds.X + ContentTranslateX,
            bounds.Y + ContentTranslateY,
            Math.Max(1d, bounds.Width),
            Math.Max(1d, bounds.Height));
    }

    private Rect BuildSceneBounds()
    {
        double width = SceneWidth > 0d && double.IsFinite(SceneWidth) ? SceneWidth : RawContentBounds.Width;
        double height = SceneHeight > 0d && double.IsFinite(SceneHeight) ? SceneHeight : RawContentBounds.Height;
        return new Rect(0d, 0d, Math.Max(1d, width), Math.Max(1d, height));
    }

    private static Rect InflateBounds(Rect bounds, double amount)
    {
        if (!HasUsableBounds(bounds))
        {
            return Rect.Empty;
        }

        double padding = Math.Max(0d, amount);
        return new Rect(
            bounds.X - padding,
            bounds.Y - padding,
            bounds.Width + (padding * 2d),
            bounds.Height + (padding * 2d));
    }

    private static bool IsFrameAroundNodeBounds(Rect edgeBounds, Rect nodeBounds, double sceneLongSide)
    {
        if (!HasUsableBounds(edgeBounds) || !HasUsableBounds(nodeBounds))
        {
            return false;
        }

        double tolerance = Math.Max(16d, sceneLongSide * FitFrameToleranceRatio);
        bool wrapsNodes = edgeBounds.Left <= nodeBounds.Left + tolerance
            && edgeBounds.Top <= nodeBounds.Top + tolerance
            && edgeBounds.Right >= nodeBounds.Right - tolerance
            && edgeBounds.Bottom >= nodeBounds.Bottom - tolerance;
        bool meaningfullyLarger = edgeBounds.Width >= nodeBounds.Width * 1.08d
            || edgeBounds.Height >= nodeBounds.Height * 1.08d;

        return wrapsNodes && meaningfullyLarger;
    }

    private static bool IsExteriorSmallDisconnectedEdge(Rect edgeBounds, Rect sceneBounds, double sceneLongSide)
    {
        if (!HasUsableBounds(edgeBounds) || !HasUsableBounds(sceneBounds))
        {
            return false;
        }

        double horizontalBand = Math.Max(24d, sceneBounds.Width * FitDisconnectedOuterBandRatio);
        double verticalBand = Math.Max(24d, sceneBounds.Height * FitDisconnectedOuterBandRatio);
        bool nearExterior = edgeBounds.Left <= sceneBounds.Left + horizontalBand
            || edgeBounds.Right >= sceneBounds.Right - horizontalBand
            || edgeBounds.Top <= sceneBounds.Top + verticalBand
            || edgeBounds.Bottom >= sceneBounds.Bottom - verticalBand;
        double longSide = Math.Max(edgeBounds.Width, edgeBounds.Height);
        double areaRatio = (edgeBounds.Width * edgeBounds.Height)
            / Math.Max(1d, sceneBounds.Width * sceneBounds.Height);

        return nearExterior
            && longSide <= Math.Max(48d, sceneLongSide * 0.12d)
            && areaRatio <= 0.025d;
    }

    private static string ResolveDisconnectedEdgeFitReason(
        bool hasEmptyEndpoints,
        bool hasUnresolvedEndpoint,
        bool exteriorSmall,
        string reason)
    {
        if (hasEmptyEndpoints)
        {
            return exteriorSmall
                ? "empty-endpoints-outer-decoration"
                : "empty-endpoints-" + reason;
        }

        if (hasUnresolvedEndpoint)
        {
            return exteriorSmall
                ? "unresolved-endpoints-outer-decoration"
                : "unresolved-endpoints-" + reason;
        }

        return exteriorSmall
            ? "outer-disconnected-decoration"
            : "disconnected-" + reason;
    }

    private static bool IsZeroLengthSegment(DiagramSegment segment)
    {
        return GetSegmentLength(segment) <= FitZeroLengthSegmentTolerance;
    }

    private static double GetSegmentLength(DiagramSegment segment)
    {
        double dx = segment.X2 - segment.X1;
        double dy = segment.Y2 - segment.Y1;
        return Math.Sqrt((dx * dx) + (dy * dy));
    }

    private static void AddReason(IDictionary<string, int> reasonCounts, string reason)
    {
        reasonCounts.TryGetValue(reason, out int count);
        reasonCounts[reason] = count + 1;
    }

    private void LogBoundsOutlierDiagnostics()
    {
        IReadOnlyList<BoundsContributor> contributors = BuildBoundsContributors();
        if (contributors.Count == 0 || !HasUsableBounds(VisualInflatedBounds))
        {
            Debug.WriteLine("[DiagramOutlier] no displayable contributors");
            return;
        }

        double centerX = VisualInflatedBounds.X + (VisualInflatedBounds.Width / 2d);
        double centerY = VisualInflatedBounds.Y + (VisualInflatedBounds.Height / 2d);
        IEnumerable<BoundsContributor> ranked = contributors
            .OrderByDescending(item =>
            {
                double itemCenterX = item.Bounds.X + (item.Bounds.Width / 2d);
                double itemCenterY = item.Bounds.Y + (item.Bounds.Height / 2d);
                double distanceX = Math.Abs(itemCenterX - centerX) / Math.Max(1d, VisualInflatedBounds.Width);
                double distanceY = Math.Abs(itemCenterY - centerY) / Math.Max(1d, VisualInflatedBounds.Height);
                double sideImpact = ResolveSideImpactScore(item.Bounds, VisualInflatedBounds);
                return distanceX + distanceY + sideImpact;
            })
            .Take(10);

        Debug.WriteLine(
            string.Create(
                CultureInfo.InvariantCulture,
                $"[DiagramOutlier] rawBounds={RawGeometryBounds.X:0.##},{RawGeometryBounds.Y:0.##},{RawGeometryBounds.Width:0.##}x{RawGeometryBounds.Height:0.##}, visualInflatedBounds={VisualInflatedBounds.X:0.##},{VisualInflatedBounds.Y:0.##},{VisualInflatedBounds.Width:0.##}x{VisualInflatedBounds.Height:0.##}, contributors={contributors.Count}"));

        int index = 1;
        foreach (BoundsContributor contributor in ranked)
        {
            Debug.WriteLine(
                string.Create(
                    CultureInfo.InvariantCulture,
                    $"[DiagramOutlier] #{index} id={contributor.Id}, type={contributor.Type}, category={contributor.Category}, bbox={contributor.Bounds.X:0.##},{contributor.Bounds.Y:0.##},{contributor.Bounds.Width:0.##}x{contributor.Bounds.Height:0.##}, label={contributor.IsLabel}, edge={contributor.IsEdge}, direction={ResolveBoundsDirection(contributor.Bounds, VisualInflatedBounds)}"));
            index++;
        }
    }

    private IReadOnlyList<BoundsContributor> BuildBoundsContributors()
    {
        List<BoundsContributor> contributors = [];

        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = Math.Max(node.StrokeThickness, node.BorderThickness)
                + SymbolVisualMargin
                + SelectionOutlineVisualMargin;
            contributors.Add(new BoundsContributor(
                node.Id,
                "node",
                node.TemplateKind,
                BuildRotatedRectBounds(node.X, node.Y, Math.Max(1d, node.Width), Math.Max(1d, node.Height), node.Rotation, padding),
                false,
                false));

            if (!string.IsNullOrWhiteSpace(node.Label))
            {
                double labelWidth = EstimateAnnotationWidth(node.Label, node.LabelFontSize);
                double labelHeight = Math.Max(node.LabelFontSize * 2.4d, 1d);
                double centerX = node.X + (node.Width / 2d);
                contributors.Add(new BoundsContributor(
                    node.Id + ":label",
                    "label",
                    node.TemplateKind,
                    new Rect(
                        centerX - (labelWidth / 2d) - LabelVisualMargin,
                        node.Y + node.Height + 8d - LabelVisualMargin,
                        labelWidth + (LabelVisualMargin * 2d),
                        labelHeight + 36d + (LabelVisualMargin * 2d)),
                    true,
                    false));
            }
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            Rect edgeBounds = Rect.Empty;
            double padding = Math.Max(0d, edge.StrokeThickness / 2d) + LineStrokeVisualMargin + SelectionOutlineVisualMargin;
            foreach (DiagramSegment segment in edge.Segments)
            {
                edgeBounds.Union(BuildSegmentBounds(segment.X1, segment.Y1, segment.X2, segment.Y2, padding));
            }

            if (!edgeBounds.IsEmpty)
            {
                contributors.Add(new BoundsContributor(edge.Id, "edge", edge.RouteType, edgeBounds, false, true));
            }
        }

        foreach (DiagramPanelViewModel panel in Panels)
        {
            if (panel.Visibility == Visibility.Visible)
            {
                contributors.Add(new BoundsContributor(
                    panel.Id,
                    "panel",
                    panel.Title,
                    new Rect(
                        panel.X - SymbolVisualMargin,
                        panel.Y - SymbolVisualMargin,
                        Math.Max(1d, panel.Width) + (SymbolVisualMargin * 2d),
                        Math.Max(1d, panel.Height) + (SymbolVisualMargin * 2d)),
                    false,
                    false));
            }
        }

        foreach (DiagramAnnotationViewModel annotation in Annotations)
        {
            if (annotation.Visibility != Visibility.Visible)
            {
                continue;
            }

            double width = annotation.Width > 0d
                ? annotation.Width
                : EstimateAnnotationWidth(annotation.Text, annotation.FontSize);
            double height = annotation.Height > 0d
                ? annotation.Height
                : Math.Max(annotation.FontSize * 1.4d, 1d);
            contributors.Add(new BoundsContributor(
                annotation.Id,
                "annotation",
                "text",
                new Rect(
                    annotation.X - AnnotationVisualMargin,
                    annotation.Y - AnnotationVisualMargin,
                    width + (AnnotationVisualMargin * 2d),
                    height + (AnnotationVisualMargin * 2d)),
                true,
                false));
        }

        return contributors;
    }

    private static double ResolveSideImpactScore(Rect itemBounds, Rect fullBounds)
    {
        const double epsilon = 0.5d;
        double score = 0d;
        if (Math.Abs(itemBounds.Left - fullBounds.Left) <= epsilon) { score += 1d; }
        if (Math.Abs(itemBounds.Top - fullBounds.Top) <= epsilon) { score += 1d; }
        if (Math.Abs(itemBounds.Right - fullBounds.Right) <= epsilon) { score += 1d; }
        if (Math.Abs(itemBounds.Bottom - fullBounds.Bottom) <= epsilon) { score += 1d; }
        return score;
    }

    private static string ResolveBoundsDirection(Rect itemBounds, Rect fullBounds)
    {
        const double epsilon = 0.5d;
        List<string> directions = [];
        if (Math.Abs(itemBounds.Left - fullBounds.Left) <= epsilon) { directions.Add("left"); }
        if (Math.Abs(itemBounds.Top - fullBounds.Top) <= epsilon) { directions.Add("top"); }
        if (Math.Abs(itemBounds.Right - fullBounds.Right) <= epsilon) { directions.Add("right"); }
        if (Math.Abs(itemBounds.Bottom - fullBounds.Bottom) <= epsilon) { directions.Add("bottom"); }
        return directions.Count == 0 ? "none" : string.Join("/", directions);
    }

    private static double EstimateAnnotationWidth(string text, double fontSize)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return Math.Max(fontSize, 1d);
        }

        return Math.Max(fontSize, text.Trim().Length * fontSize * 0.62d);
    }

    private void ZoomByStep(int direction)
    {
        if (direction == 0 || _viewportWidth <= 0d || _viewportHeight <= 0d || Zoom <= 0d)
        {
            return;
        }

        double oldZoom = Zoom;
        double requestedZoom = oldZoom * Math.Pow(ZoomStepFactor, direction);
        double newZoom = ClampZoom(requestedZoom);

        FitMode = DiagramFitMode.Manual;

        if (Math.Abs(newZoom - oldZoom) < ZoomChangeEpsilon)
        {
            return;
        }

        double viewportX = _viewportWidth / 2d;
        double viewportY = _viewportHeight / 2d;
        double worldX = (viewportX - OffsetX) / oldZoom;
        double worldY = (viewportY - OffsetY) / oldZoom;
        double newOffsetX = viewportX - (worldX * newZoom);
        double newOffsetY = viewportY - (worldY * newZoom);

        SetCamera(newZoom, newOffsetX, newOffsetY);
    }

    private void SetCamera(double zoom, double offsetX, double offsetY)
    {
        double clampedZoom = ClampZoom(zoom);

        Zoom = clampedZoom;
        OffsetX = offsetX;
        OffsetY = offsetY;
    }

    private void SetFitCamera(double zoom, double offsetX, double offsetY)
    {
        Zoom = ClampFitZoom(zoom);
        OffsetX = offsetX;
        OffsetY = offsetY;
    }

    private static double ClampZoom(double value)
    {
        return Math.Clamp(value, MinZoom, MaxZoom);
    }

    private static double ClampFitZoom(double value)
    {
        return Math.Clamp(value, MinFitZoom, MaxZoom);
    }

    private static double ResolveAspectRatio(double width, double height, double fallback)
    {
        double aspectRatio = width / height;
        if (IsReasonableAspectRatio(aspectRatio))
        {
            return aspectRatio;
        }

        return IsReasonableAspectRatio(fallback) ? fallback : DefaultAspectRatio;
    }

    private double ResolveSceneAspectRatio()
    {
        double contentAspectRatio = ContentAspectRatio;
        if (SceneWidth > MinimumMeaningfulSceneDimension
            && SceneHeight > MinimumMeaningfulSceneDimension)
        {
            double sceneWidth = IsQuarterTurnRotation(RotationAngle) ? SceneHeight : SceneWidth;
            double sceneHeight = IsQuarterTurnRotation(RotationAngle) ? SceneWidth : SceneHeight;
            double sceneAspectRatio = ResolveAspectRatio(sceneWidth, sceneHeight, contentAspectRatio);
            double divergence = Math.Max(sceneAspectRatio, contentAspectRatio)
                / Math.Max(Math.Min(sceneAspectRatio, contentAspectRatio), 0.0001d);

            return divergence > SceneContentAspectDivergenceRatio
                ? contentAspectRatio
                : sceneAspectRatio;
        }

        return contentAspectRatio;
    }

    private static bool IsReasonableAspectRatio(double aspectRatio)
    {
        return !double.IsNaN(aspectRatio)
            && !double.IsInfinity(aspectRatio)
            && aspectRatio >= MinimumReasonableAspectRatio
            && aspectRatio <= MaximumReasonableAspectRatio;
    }

    private static bool HasUsableBounds(Rect bounds)
    {
        return double.IsFinite(bounds.X)
            && double.IsFinite(bounds.Y)
            && double.IsFinite(bounds.Width)
            && double.IsFinite(bounds.Height)
            && bounds.Width > 0d
            && bounds.Height > 0d;
    }

    private static bool HasSettledViewportSize(double viewportWidth, double viewportHeight)
    {
        return double.IsFinite(viewportWidth)
            && double.IsFinite(viewportHeight)
            && viewportWidth >= MinimumSettledViewportDimension
            && viewportHeight >= MinimumSettledViewportDimension;
    }

    private static (double Horizontal, double Vertical) ResolveFitPadding(
        Rect bounds,
        double viewportWidth,
        double viewportHeight)
    {
        double horizontalPadding = ClampRange(
            viewportWidth * FitViewportPaddingRatio,
            FitViewportPaddingMin,
            FitViewportPaddingMax);
        double verticalPadding = ClampRange(
            viewportHeight * FitViewportPaddingRatio,
            FitViewportPaddingMin,
            FitViewportPaddingMax);

        double contentAspectRatio = ResolveAspectRatio(bounds.Width, bounds.Height, DefaultAspectRatio);
        double viewportAspectRatio = ResolveAspectRatio(viewportWidth, viewportHeight, DefaultAspectRatio);

        if (contentAspectRatio >= viewportAspectRatio * FitAspectPriorityTolerance)
        {
            horizontalPadding = FitViewportPaddingMin;
        }
        else if (contentAspectRatio <= viewportAspectRatio / FitAspectPriorityTolerance)
        {
            verticalPadding = FitViewportPaddingMin;
        }

        return (horizontalPadding, verticalPadding);
    }

    private static double ResolveInitialFitZoom(Rect bounds, double availableWidth, double availableHeight)
    {
        double zoomByWidth = availableWidth / bounds.Width;
        double zoomByHeight = availableHeight / bounds.Height;
        double containZoom = Math.Min(zoomByWidth, zoomByHeight);

        if (!double.IsFinite(containZoom) || containZoom <= 0d)
        {
            return 1d;
        }

        double contentAspectRatio = ResolveAspectRatio(bounds.Width, bounds.Height, DefaultAspectRatio);
        double viewportAspectRatio = ResolveAspectRatio(availableWidth, availableHeight, DefaultAspectRatio);

        if (contentAspectRatio >= viewportAspectRatio * FitAspectPriorityTolerance
            && IsFitCandidateContained(zoomByWidth, bounds, availableWidth, availableHeight))
        {
            return zoomByWidth;
        }

        if (contentAspectRatio <= viewportAspectRatio / FitAspectPriorityTolerance
            && IsFitCandidateContained(zoomByHeight, bounds, availableWidth, availableHeight))
        {
            return zoomByHeight;
        }

        return containZoom;
    }

    private static bool IsFitCandidateContained(
        double zoom,
        Rect bounds,
        double availableWidth,
        double availableHeight)
    {
        return double.IsFinite(zoom)
            && zoom > 0d
            && (bounds.Width * zoom) <= availableWidth + 0.5d
            && (bounds.Height * zoom) <= availableHeight + 0.5d;
    }

    private static double ClampRange(double value, double min, double max)
    {
        return Math.Clamp(value, min, max);
    }

    private static double NormalizeRotation(double angle)
    {
        if (!double.IsFinite(angle))
        {
            return 0d;
        }

        double normalized = angle % 360d;
        if (normalized < 0d)
        {
            normalized += 360d;
        }

        double rightAngle = Math.Round(normalized / 90d) * 90d;
        return rightAngle >= 360d ? 0d : rightAngle;
    }

    private static bool IsQuarterTurnRotation(double angle)
    {
        double normalized = NormalizeRotation(angle);
        return Math.Abs(normalized - 90d) < ZoomChangeEpsilon
            || Math.Abs(normalized - 270d) < ZoomChangeEpsilon;
    }

    public void CancelFlowHighlight()
    {
        CancellationTokenSource? cancellationTokenSource = _flowHighlightCancellationTokenSource;
        if (cancellationTokenSource is null)
        {
            return;
        }

        _flowHighlightCancellationTokenSource = null;
        cancellationTokenSource.Cancel();
        ClearFlowHighlight();
    }

    private void StartFlowHighlight(string nodeId)
    {
        if (string.IsNullOrWhiteSpace(nodeId) || !_nodesById.ContainsKey(nodeId))
        {
            return;
        }

        IReadOnlyList<FlowHighlightStep> steps = BuildFlowHighlightSteps(nodeId);
        if (steps.Count == 0)
        {
            return;
        }

        CancellationTokenSource cancellationTokenSource = new();
        _flowHighlightCancellationTokenSource = cancellationTokenSource;
        _ = RunFlowHighlightAsync(steps, cancellationTokenSource);
    }

    private async Task RunFlowHighlightAsync(
        IReadOnlyList<FlowHighlightStep> steps,
        CancellationTokenSource cancellationTokenSource)
    {
        CancellationToken cancellationToken = cancellationTokenSource.Token;
        int delayMilliseconds = Math.Max(1, FlowHighlightDurationMilliseconds / Math.Max(1, steps.Count));

        try
        {
            foreach (FlowHighlightStep step in steps)
            {
                cancellationToken.ThrowIfCancellationRequested();
                ApplyFlowHighlightStep(step);
                await Task.Delay(delayMilliseconds, cancellationToken);
            }
        }
        catch (OperationCanceledException)
        {
        }
        finally
        {
            if (ReferenceEquals(_flowHighlightCancellationTokenSource, cancellationTokenSource))
            {
                _flowHighlightCancellationTokenSource = null;
                ClearFlowHighlight();
            }

            cancellationTokenSource.Dispose();
        }
    }

    private IReadOnlyList<FlowHighlightStep> BuildFlowHighlightSteps(string startNodeId)
    {
        Dictionary<string, List<DiagramEdgeViewModel>> outgoingEdgesByNodeId = BuildOutgoingEdgesByNodeId();
        if (!outgoingEdgesByNodeId.ContainsKey(startNodeId))
        {
            return Array.Empty<FlowHighlightStep>();
        }

        Dictionary<int, FlowHighlightStepBuilder> stepsByDistance = new();
        Queue<(string NodeId, int Distance)> queue = new();
        HashSet<string> visitedNodeIds = new(StringComparer.Ordinal) { startNodeId };
        HashSet<DiagramEdgeViewModel> visitedEdges = new();
        int reachableEdgeCount = 0;

        AddNodeToFlowStep(stepsByDistance, 0, _nodesById[startNodeId]);
        queue.Enqueue((startNodeId, 0));

        while (queue.Count > 0)
        {
            (string currentNodeId, int currentDistance) = queue.Dequeue();
            if (!outgoingEdgesByNodeId.TryGetValue(currentNodeId, out List<DiagramEdgeViewModel>? outgoingEdges))
            {
                continue;
            }

            foreach (DiagramEdgeViewModel edge in outgoingEdges)
            {
                if (!visitedEdges.Add(edge))
                {
                    continue;
                }

                reachableEdgeCount++;
                int nextDistance = currentDistance + 1;
                AddEdgeToFlowStep(stepsByDistance, nextDistance, edge);

                string nextNodeId = NormalizeSelectionId(edge.To);
                if (string.IsNullOrWhiteSpace(nextNodeId)
                    || !_nodesById.TryGetValue(nextNodeId, out DiagramNodeViewModel? nextNode)
                    || !visitedNodeIds.Add(nextNodeId))
                {
                    continue;
                }

                AddNodeToFlowStep(stepsByDistance, nextDistance, nextNode);
                queue.Enqueue((nextNodeId, nextDistance));
            }
        }

        if (reachableEdgeCount == 0)
        {
            return Array.Empty<FlowHighlightStep>();
        }

        return stepsByDistance
            .OrderBy(pair => pair.Key)
            .Select(pair => pair.Value.ToStep())
            .Where(step => step.Nodes.Count > 0 || step.Edges.Count > 0)
            .ToArray();
    }

    private Dictionary<string, List<DiagramEdgeViewModel>> BuildOutgoingEdgesByNodeId()
    {
        Dictionary<string, List<DiagramEdgeViewModel>> outgoingEdgesByNodeId = new(StringComparer.Ordinal);

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            string fromNodeId = NormalizeSelectionId(edge.From);
            string toNodeId = NormalizeSelectionId(edge.To);
            if (string.IsNullOrWhiteSpace(fromNodeId)
                || string.IsNullOrWhiteSpace(toNodeId)
                || !_nodesById.TryGetValue(fromNodeId, out DiagramNodeViewModel? fromNode)
                || !_nodesById.TryGetValue(toNodeId, out DiagramNodeViewModel? toNode)
                || fromNode.Visibility != Visibility.Visible
                || toNode.Visibility != Visibility.Visible)
            {
                continue;
            }

            if (!outgoingEdgesByNodeId.TryGetValue(fromNodeId, out List<DiagramEdgeViewModel>? outgoingEdges))
            {
                outgoingEdges = [];
                outgoingEdgesByNodeId[fromNodeId] = outgoingEdges;
            }

            outgoingEdges.Add(edge);
        }

        return outgoingEdgesByNodeId;
    }

    private void ApplyFlowHighlightStep(FlowHighlightStep step)
    {
        foreach (DiagramEdgeViewModel edge in step.Edges)
        {
            edge.SetFlowHighlight(true);
            edge.ApplyAdaptiveRendering(Zoom);
        }

        foreach (DiagramNodeViewModel node in step.Nodes)
        {
            node.SetFlowHighlight(true);
            node.ApplyAdaptiveRendering(Zoom, LabelDetailLevel);
        }
    }

    private void ClearFlowHighlight()
    {
        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.IsFlowHighlight)
            {
                edge.SetFlowHighlight(false);
                edge.ApplyAdaptiveRendering(Zoom);
            }
        }

        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.IsFlowHighlight)
            {
                node.SetFlowHighlight(false);
                node.ApplyAdaptiveRendering(Zoom, LabelDetailLevel);
            }
        }

        OnPropertyChanged(nameof(ShouldShowNodeLabel));
        OnPropertyChanged(nameof(ShouldShowMinorLabel));
        OnPropertyChanged(nameof(SymbolDisplayScale));
    }

    private static void AddEdgeToFlowStep(
        Dictionary<int, FlowHighlightStepBuilder> stepsByDistance,
        int distance,
        DiagramEdgeViewModel edge)
    {
        if (!stepsByDistance.TryGetValue(distance, out FlowHighlightStepBuilder? step))
        {
            step = new FlowHighlightStepBuilder();
            stepsByDistance[distance] = step;
        }

        step.Edges.Add(edge);
    }

    private static void AddNodeToFlowStep(
        Dictionary<int, FlowHighlightStepBuilder> stepsByDistance,
        int distance,
        DiagramNodeViewModel node)
    {
        if (!stepsByDistance.TryGetValue(distance, out FlowHighlightStepBuilder? step))
        {
            step = new FlowHighlightStepBuilder();
            stepsByDistance[distance] = step;
        }

        step.Nodes.Add(node);
    }

    private void RefreshInteractionState()
    {
        DiagramEdgeViewModel? selectedEdge = null;
        if (!string.IsNullOrWhiteSpace(SelectedEdgeId))
        {
            _edgesById.TryGetValue(SelectedEdgeId, out selectedEdge);
        }
        string selectedFrom = selectedEdge?.From ?? string.Empty;
        string selectedTo = selectedEdge?.To ?? string.Empty;

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            bool isConnectedToSelectedNode = !string.IsNullOrWhiteSpace(SelectedNodeId)
                && IsEdgeConnectedToNode(edge, SelectedNodeId);

            edge.SetInteractionState(
                string.Equals(edge.Id, HoveredEdgeId, StringComparison.Ordinal),
                string.Equals(edge.Id, SelectedEdgeId, StringComparison.Ordinal),
                isConnectedToSelectedNode);
            edge.ApplyAdaptiveRendering(Zoom);
        }

        foreach (DiagramNodeViewModel node in Nodes)
        {
            bool isSelected = string.Equals(node.Id, SelectedNodeId, StringComparison.Ordinal);
            bool isHovered = string.Equals(node.Id, HoveredNodeId, StringComparison.Ordinal);
            bool isConnected = !string.IsNullOrWhiteSpace(SelectedEdgeId)
                && (string.Equals(node.Id, selectedFrom, StringComparison.Ordinal)
                    || string.Equals(node.Id, selectedTo, StringComparison.Ordinal));

            node.SetInteractionState(isSelected, isConnected, isHovered);
            node.ApplyAdaptiveRendering(Zoom, LabelDetailLevel);
        }

        HideCollidingLabels();

        OnPropertyChanged(nameof(ShouldShowNodeLabel));
        OnPropertyChanged(nameof(ShouldShowMinorLabel));
        OnPropertyChanged(nameof(SymbolDisplayScale));
        NotifySelectionInfoChanged();
        OnPropertyChanged(nameof(DiagnosticsSummary));
    }

    // 라벨 충돌 회피 — 추정 텍스트 bbox 가 겹치면 면적 작은 쪽(=덜 중요한 심볼) 의
    // 라벨 숨김. 매 ApplyAdaptiveRendering 사이클 끝에 1회. O(n²) 이지만 노드 ~수백 단위라
    // 무시 가능.
    private void HideCollidingLabels()
    {
        var items = new List<(DiagramNodeViewModel Node, double X, double Y, double W, double H, double Priority)>();
        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.LabelVisibility != Visibility.Visible) continue;
            if (string.IsNullOrWhiteSpace(node.DisplayLabel)) continue;

            // 추정 텍스트 폭 — 슬롯(LabelMaxWidth) 가 아니라 실제 문자 길이 기반.
            // 비례 폰트 평균 0.55 char-width × FontSize. 약간 마진(+6) 추가.
            double estTextW = Math.Min(
                node.LabelMaxWidth,
                node.DisplayLabel.Length * node.DisplayLabelFontSize * 0.55 + 6d);
            double estTextH = node.DisplayLabelFontSize * 1.3d;
            double textX = node.DisplayX + (node.DisplayWidth - estTextW) / 2d;
            double textY = node.DisplayY + node.LabelOffsetY;
            double priority = node.DisplayWidth * node.DisplayHeight; // 큰 심볼 우선
            items.Add((node, textX, textY, estTextW, estTextH, priority));
        }

        items.Sort((a, b) => b.Priority.CompareTo(a.Priority));

        var kept = new List<(double X, double Y, double W, double H)>(items.Count);
        foreach (var item in items)
        {
            bool collides = false;
            for (int i = 0; i < kept.Count; i++)
            {
                var k = kept[i];
                if (item.X < k.X + k.W && item.X + item.W > k.X
                    && item.Y < k.Y + k.H && item.Y + item.H > k.Y)
                {
                    collides = true;
                    break;
                }
            }
            if (collides) item.Node.HideLabelForCollision();
            else kept.Add((item.X, item.Y, item.W, item.H));
        }
    }

    private bool TryGetSelectedEdge(out DiagramEdgeViewModel? selectedEdge)
    {
        selectedEdge = null;
        return !string.IsNullOrWhiteSpace(SelectedEdgeId)
            && _edgesById.TryGetValue(SelectedEdgeId, out selectedEdge);
    }

    private bool TryGetSelectedNode(out DiagramNodeViewModel? selectedNode)
    {
        selectedNode = null;
        return !string.IsNullOrWhiteSpace(SelectedNodeId)
            && _nodesById.TryGetValue(SelectedNodeId, out selectedNode);
    }

    private static bool IsEdgeConnectedToNode(DiagramEdgeViewModel edge, string nodeId)
    {
        return !string.IsNullOrWhiteSpace(nodeId)
            && (string.Equals(edge.From, nodeId, StringComparison.Ordinal)
                || string.Equals(edge.To, nodeId, StringComparison.Ordinal));
    }

    private string ResolveNodeDisplayName(string nodeId)
    {
        if (string.IsNullOrWhiteSpace(nodeId))
        {
            return "연결 심볼 정보 없음";
        }

        return _nodesById.TryGetValue(nodeId, out DiagramNodeViewModel? node)
            ? FirstNotEmpty(node.Label, node.Id, "이름 없는 심볼")
            : $"화면에 없는 심볼 {nodeId}";
    }

    private void NotifySelectionInfoChanged()
    {
        OnPropertyChanged(nameof(SelectionInfoVisibility));
        OnPropertyChanged(nameof(SelectionInfoTitle));
        OnPropertyChanged(nameof(SelectionInfoPrimary));
        OnPropertyChanged(nameof(SelectionInfoSecondary));
        OnPropertyChanged(nameof(SelectionInfoTertiary));
    }

    private static string FirstNotEmpty(params string[] values)
    {
        foreach (string value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value.Trim();
            }
        }

        return string.Empty;
    }

    private static string NormalizeSelectionId(string? value)
    {
        return string.IsNullOrWhiteSpace(value) ? string.Empty : value.Trim();
    }

    private void ApplyAdaptiveRenderingState()
    {
        DiagramLabelDetailLevel labelDetailLevel = LabelDetailLevel;

        foreach (DiagramNodeViewModel node in Nodes)
        {
            node.ApplyAdaptiveRendering(Zoom, labelDetailLevel);
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            edge.ApplyAdaptiveRendering(Zoom);
        }

        foreach (DiagramAnnotationViewModel annotation in Annotations)
        {
            annotation.ApplyAdaptiveRendering(Zoom, labelDetailLevel);
        }
    }

    private Brush ResolveBackgroundBrush(DiagramBackgroundMode backgroundMode)
    {
        return backgroundMode switch
        {
            DiagramBackgroundMode.Light => DiagramVisualHelper.ToBrush("#F8FBFF", "#F8FBFF"),
            DiagramBackgroundMode.PresentationDark => DiagramVisualHelper.ToBrush("#020817", "#020817"),
            _ => OriginalBackgroundBrush
        };
    }

    private static Brush ResolveFrameBackgroundBrush(DiagramBackgroundMode backgroundMode)
    {
        return backgroundMode switch
        {
            DiagramBackgroundMode.Light => DiagramVisualHelper.ToBrush("#E6EEF7", "#E6EEF7"),
            DiagramBackgroundMode.PresentationDark => DiagramVisualHelper.ToBrush("#020817", "#020817"),
            _ => DiagramVisualHelper.ToBrush("#091B2A", "#091B2A")
        };
    }

    private static Brush ResolveFrameBorderBrush(DiagramBackgroundMode backgroundMode)
    {
        return backgroundMode switch
        {
            DiagramBackgroundMode.Light => DiagramVisualHelper.ToBrush("#A7B8C8", "#A7B8C8"),
            DiagramBackgroundMode.PresentationDark => DiagramVisualHelper.ToBrush("#7DD3FC", "#7DD3FC"),
            _ => DiagramVisualHelper.ToBrush("#24425C", "#24425C")
        };
    }

    private static DiagramLabelDetailLevel ResolveLabelDetailLevel(double zoom)
    {
        if (zoom < ZoomedOutThreshold)
        {
            return DiagramLabelDetailLevel.Overview;
        }

        return zoom < NodeLabelVisibleZoomThreshold
            ? DiagramLabelDetailLevel.Normal
            : DiagramLabelDetailLevel.Detail;
    }

    private string BuildDiagnosticsSummary()
    {
        int segmentCount = Edges.Sum(edge => edge.Segments.Count);
        int danglingEdgeCount = Edges.Count(edge =>
            string.IsNullOrWhiteSpace(edge.From) || string.IsNullOrWhiteSpace(edge.To));
        int defaultNodeCount = Nodes.Count(node => node.UsesDefaultNodeTemplate);
        int hiddenLabelCount = Nodes.Count(node => !string.IsNullOrWhiteSpace(node.Label) && node.LabelVisibility != Visibility.Visible);
        int minimizedLabelCount = Nodes.Count(node => node.IsLabelMinimized);
        int hiddenAnnotationCount = Annotations.Count(annotation =>
            annotation.Visibility == Visibility.Visible && annotation.DisplayVisibility != Visibility.Visible);
        string templateCounts = FormatCounts(Nodes
            .GroupBy(node => node.TemplateKind, StringComparer.OrdinalIgnoreCase)
            .Select(group => (Name: group.Key, Count: group.Count())));
        string labelPrefixCounts = FormatCounts(Nodes
            .Select(node => node.LabelPrefix)
            .Where(prefix => !string.IsNullOrWhiteSpace(prefix))
            .GroupBy(prefix => prefix, StringComparer.OrdinalIgnoreCase)
            .Select(group => (Name: group.Key, Count: group.Count()))
            .OrderByDescending(item => item.Count)
            .Take(12));

        return string.Format(
            CultureInfo.InvariantCulture,
            "zoom={0:0.####}, labelDetail={1}, nodeLabelPolicy={2}, symbolDisplayScale={3:0.####}, nodes={4}, defaultNodes={5}, hiddenLabels={6}, minimizedLabels={7}, annotations={8}, hiddenAnnotations={9}, edges={10}, segments={11}, danglingEdges={12}, fitBounds={13}, excludedFitEdges={14}, excludedFitSegments={15}, fitReasons=[{16}], templates=[{17}], labelPrefixes=[{18}]",
            Zoom,
            LabelDetailLevel,
            ResolveLabelPolicyDescription(LabelDetailLevel),
            SymbolDisplayScale,
            Nodes.Count,
            defaultNodeCount,
            hiddenLabelCount,
            minimizedLabelCount,
            Annotations.Count,
            hiddenAnnotationCount,
            Edges.Count,
            segmentCount,
            danglingEdgeCount,
            FormatRect(_fitBoundsSnapshot.FinalFitBounds),
            _fitBoundsSnapshot.ExcludedEdgeCount,
            _fitBoundsSnapshot.ExcludedSegmentCount,
            FormatReasonCounts(_fitBoundsSnapshot.ExclusionReasonCounts),
            templateCounts,
            labelPrefixCounts);
    }

    private static string ResolveLabelPolicyDescription(DiagramLabelDetailLevel labelDetailLevel)
    {
        return labelDetailLevel switch
        {
            DiagramLabelDetailLevel.Detail => "zoom-threshold-labels-and-annotations",
            _ => "interactive-labels-only"
        };
    }

    private static string FormatCounts(IEnumerable<(string Name, int Count)> counts)
    {
        return string.Join(
            ", ",
            counts
                .OrderByDescending(item => item.Count)
                .ThenBy(item => item.Name, StringComparer.OrdinalIgnoreCase)
                .Select(item => $"{item.Name}:{item.Count.ToString(CultureInfo.InvariantCulture)}"));
    }

    private static string FormatReasonCounts(IReadOnlyDictionary<string, int> counts)
    {
        return string.Join(
            ", ",
            counts
                .OrderByDescending(item => item.Value)
                .ThenBy(item => item.Key, StringComparer.Ordinal)
                .Select(item => $"{item.Key}:{item.Value.ToString(CultureInfo.InvariantCulture)}"));
    }

    private static string FormatRect(Rect rect)
    {
        return rect.IsEmpty
            ? "empty"
            : string.Create(
                CultureInfo.InvariantCulture,
                $"{rect.X:0.##},{rect.Y:0.##},{rect.Width:0.##}x{rect.Height:0.##}");
    }

    private void LogViewport(double viewportWidth, double viewportHeight)
    {
        RenderDiagnosticsLogger.LogRendererViewport(
            nameof(DiagramRendererViewModel),
            viewportWidth,
            viewportHeight,
            SceneWidth,
            SceneHeight,
            RenderWidth,
            RenderHeight,
            RawContentBounds,
            EffectiveContentBounds,
            _fitBoundsSnapshot.SceneBounds,
            _fitBoundsSnapshot.NodeBounds,
            _fitBoundsSnapshot.AllEdgeBounds,
            _fitBoundsSnapshot.ConnectedEdgeBounds,
            _fitBoundsSnapshot.AnnotationBounds,
            _fitBoundsSnapshot.PanelBounds,
            _fitBoundsSnapshot.LabelBounds,
            _fitBoundsSnapshot.CombinedVisualBounds,
            _fitBoundsSnapshot.FitCandidateBounds,
            _fitBoundsSnapshot.FinalFitBounds,
            _fitBoundsSnapshot.ExcludedEdgeCount,
            _fitBoundsSnapshot.ExcludedSegmentCount,
            FormatReasonCounts(_fitBoundsSnapshot.ExclusionReasonCounts),
            _fitBoundsSnapshot.Fallback,
            _lastFitTrigger,
            _lastFitScale,
            IsInitialFitReady,
            Nodes.Count,
            Edges.Count,
            Annotations.Count,
            Panels.Count,
            Zoom,
            OffsetX,
            OffsetY,
            RotationAngle,
            BuildTopBoundsContributorSummary(5),
            CountInvalidPolylinePoints());
    }

    private string BuildTopBoundsContributorSummary(int maxCount)
    {
        IReadOnlyList<BoundsContributor> contributors = BuildBoundsContributors();
        Rect referenceBounds = HasUsableBounds(_fitBoundsSnapshot.CombinedVisualBounds)
            ? _fitBoundsSnapshot.CombinedVisualBounds
            : VisualInflatedBounds;
        if (contributors.Count == 0 || !HasUsableBounds(referenceBounds))
        {
            return "none";
        }

        return string.Join(
            " | ",
            contributors
                .OrderByDescending(item => ResolveBoundsContributionScore(item.Bounds, referenceBounds))
                .ThenBy(item => item.Type, StringComparer.Ordinal)
                .ThenBy(item => item.Id, StringComparer.Ordinal)
                .Take(Math.Max(1, maxCount))
                .Select((item, index) => string.Create(
                    CultureInfo.InvariantCulture,
                    $"#{index + 1}:{item.Type}:{item.Id}:bounds={FormatRect(item.Bounds)}:direction={ResolveBoundsDirection(item.Bounds, referenceBounds)}")));
    }

    private static double ResolveBoundsContributionScore(Rect itemBounds, Rect fullBounds)
    {
        if (!HasUsableBounds(itemBounds) || !HasUsableBounds(fullBounds))
        {
            return 0d;
        }

        double itemCenterX = itemBounds.X + (itemBounds.Width / 2d);
        double itemCenterY = itemBounds.Y + (itemBounds.Height / 2d);
        double fullCenterX = fullBounds.X + (fullBounds.Width / 2d);
        double fullCenterY = fullBounds.Y + (fullBounds.Height / 2d);
        double distanceX = Math.Abs(itemCenterX - fullCenterX) / Math.Max(1d, fullBounds.Width);
        double distanceY = Math.Abs(itemCenterY - fullCenterY) / Math.Max(1d, fullBounds.Height);

        return distanceX + distanceY + ResolveSideImpactScore(itemBounds, fullBounds);
    }

    private int CountInvalidPolylinePoints()
    {
        int count = 0;
        foreach (DiagramEdgeViewModel edge in Edges)
        {
            foreach (DiagramSegment segment in edge.Segments)
            {
                if (!double.IsFinite(segment.X1) || !double.IsFinite(segment.Y1))
                {
                    count++;
                }

                if (!double.IsFinite(segment.X2) || !double.IsFinite(segment.Y2))
                {
                    count++;
                }
            }
        }

        return count;
    }

    private sealed record BoundsContributor(
        string Id,
        string Type,
        string Category,
        Rect Bounds,
        bool IsLabel,
        bool IsEdge);

    private sealed record DiagramFitBoundsSnapshot(
        Rect SceneBounds,
        Rect NodeBounds,
        Rect AllEdgeBounds,
        Rect AnnotationBounds,
        Rect PanelBounds,
        Rect LabelBounds,
        Rect CombinedVisualBounds,
        Rect ConnectedEdgeBounds,
        Rect FitCandidateBounds,
        Rect FinalFitBounds,
        int ExcludedEdgeCount,
        int ExcludedSegmentCount,
        IReadOnlyDictionary<string, int> ExclusionReasonCounts,
        IReadOnlyList<DiagramEdgeViewModel> IncludedEdges,
        string Fallback);

    private readonly record struct EdgeFitGeometry(
        Rect AllBounds,
        Rect NonZeroBounds,
        int ZeroLengthSegmentCount,
        double TotalNonZeroLength);
}

public enum DiagramFitMode
{
    Fit,
    Manual,
}

public enum DiagramLabelDetailLevel
{
    Overview,
    Normal,
    Detail,
}

internal sealed class FlowHighlightStep
{
    public FlowHighlightStep(
        IReadOnlyList<DiagramNodeViewModel> nodes,
        IReadOnlyList<DiagramEdgeViewModel> edges)
    {
        Nodes = nodes;
        Edges = edges;
    }

    public IReadOnlyList<DiagramNodeViewModel> Nodes { get; }

    public IReadOnlyList<DiagramEdgeViewModel> Edges { get; }
}

internal sealed class FlowHighlightStepBuilder
{
    public List<DiagramNodeViewModel> Nodes { get; } = [];

    public List<DiagramEdgeViewModel> Edges { get; } = [];

    public FlowHighlightStep ToStep()
    {
        return new FlowHighlightStep(Nodes.ToArray(), Edges.ToArray());
    }
}

public sealed class DiagramNodeViewModel : ObservableObject
{
    private const double AdaptiveZoomFloor = 0.0001d;
    private const double MinimumScreenStrokeThickness = 0.75d;
    private const double MaximumScreenStrokeThickness = 2.4d;
    private const double OverviewLabelScreenMin = 5.5d;
    private const double OverviewLabelScreenMax = 8d;
    private const double NormalLabelScreenMin = 6.5d;
    private const double NormalLabelScreenMax = 9d;
    private const double DetailLabelScreenMin = 7d;
    private const double DetailLabelScreenMax = 10.5d;
    private const double DefaultTemplateLabelScreenMax = 9.5d;
    private const double DefaultSymbolVisualScale = 0.8d;
    private const double TextLikeNodeVisualScale = 1d;
    private const double MinimumSymbolDisplayScale = 0.001d;
    private const double MaximumSymbolDisplayScale = 60d;

    private string _displayLabel = string.Empty;
    private double _displayX;
    private double _displayY;
    private double _displayWidth;
    private double _displayHeight;
    private double _displayFillHeight;
    private double _displayStrokeThickness;
    private double _displayBorderThickness;
    private double _displayLabelFontSize;
    private double _innerLabelMaxWidth;
    private double _labelMaxWidth;
    private double _labelOffsetX;
    private double _labelOffsetY;
    private double _defaultLabelFontSize;
    private double _nodeOpacity = 1d;
    private double _symbolDisplayScale = 1d;
    private Brush _displayStrokeBrush = Brushes.Transparent;
    private Brush _displayLabelBrush = Brushes.Transparent;
    private Visibility _highlightVisibility = Visibility.Collapsed;
    private Visibility _labelVisibility = Visibility.Visible;
    private Visibility _minorLabelVisibility = Visibility.Visible;
    private bool _isLabelMinimized;
    private bool _isSelected;
    private bool _isHovered;
    private bool _isConnectedHighlight;
    private bool _isFlowHighlight;
    private DiagramBackgroundMode _backgroundMode = DiagramBackgroundMode.Default;
    // 노드 수 많은 도면(>100)에서 아이콘 max 크기를 축소해 viewport 가독성 + 렌더 부담 동시 완화.
    private double _sceneDensityScale = 1d;
    private bool _suppressMinorLabel;

    public DiagramNodeViewModel(DiagramNode node)
    {
        Source = node ?? throw new ArgumentNullException(nameof(node));

        Id = Source.Id;
        NodeType = Source.Type;
        TemplateKey = string.IsNullOrWhiteSpace(Source.TemplateKey) ? Source.Type : Source.TemplateKey;
        SymbolAssetKey = Source.SymbolAssetKey;
        X = Source.X;
        Y = Source.Y;
        Width = Source.Width;
        Height = Source.Height;
        Rotation = Source.Rotation;
        ZIndex = Source.ZIndex;
        Label = Source.Label;
        Value = Source.Value;
        Unit = Source.Unit;
        State = Source.State;
        Visibility = Source.IsVisible ? Visibility.Visible : Visibility.Collapsed;

        StrokeThickness = Source.Style.StrokeWidth > 0 ? Source.Style.StrokeWidth : 2d;
        BorderThickness = Source.Style.BorderThickness > 0 ? Source.Style.BorderThickness : 1d;
        StrokeBrush = DiagramVisualHelper.ToBrush(Source.Style.Stroke, "#8FD8F5");
        BodyBrush = DiagramVisualHelper.ToBrush(Source.Style.Fill, "#17324D");
        LabelBrush = DiagramVisualHelper.ToBrush(Source.LabelStyle.Color, "#E8F6FF");
        FillBrush = DiagramVisualHelper.ToBrush(Source.StateColor, "#21C17A");
        AccentBrush = DiagramVisualHelper.ToBrush(Source.StateColor, "#21C17A");
        AlarmBrush = DiagramVisualHelper.ToAlarmBrush(Source.AlarmState);
        LabelFontFamily = DiagramVisualHelper.ToFontFamily(Source.LabelStyle.FontFamily, "Segoe UI");
        LabelFontWeight = DiagramVisualHelper.ToFontWeight(Source.LabelStyle.FontWeight, FontWeights.SemiBold);
        LabelFontSize = Source.LabelStyle.FontSize > 0 ? Source.LabelStyle.FontSize : 14d;
        FillHeight = Height * Source.FillLevel;
        IsAlarmVisible = !string.IsNullOrWhiteSpace(Source.AlarmState) && !Source.AlarmState.Equals("normal", StringComparison.OrdinalIgnoreCase);
        AssetImageSource = DiagramSymbolAssetResolver.ResolveNodeImage(Source);
        HasAssetImage = AssetImageSource is not null;
        TemplateKind = ResolveTemplateKind(TemplateKey, NodeType, SymbolAssetKey, HasAssetImage);
        UsesDefaultNodeTemplate = TemplateKind == "default";
        LabelPrefix = ExtractLabelPrefix(Label);
        IsMajorSymbol = ResolveIsMajorSymbol(TemplateKind);
        IsTextLikeNode = ResolveIsTextLikeNode(TemplateKind, TemplateKey, NodeType, Label, SymbolAssetKey, HasAssetImage);
        NodeToolTip = BuildNodeToolTip();
        ApplyAdaptiveRendering(1d, DiagramLabelDetailLevel.Normal);
    }

    public DiagramNode Source { get; }

    public string Id { get; }

    public string NodeType { get; }

    public string TemplateKey { get; }

    public string SymbolAssetKey { get; }

    public double X { get; }

    public double Y { get; }

    public double Width { get; }

    public double Height { get; }

    public double Rotation { get; }

    public int ZIndex { get; }

    public string Label { get; }

    public string Value { get; }

    public string Unit { get; }

    public string State { get; }

    public Visibility Visibility { get; }

    public Brush StrokeBrush { get; }

    public Brush BodyBrush { get; }

    public Brush FillBrush { get; }

    public Brush LabelBrush { get; }

    public Brush AccentBrush { get; }

    public Brush AlarmBrush { get; }

    public ImageSource? AssetImageSource { get; }

    public FontFamily LabelFontFamily { get; }

    public FontWeight LabelFontWeight { get; }

    public double LabelFontSize { get; }

    public double StrokeThickness { get; }

    public double BorderThickness { get; }

    public double FillHeight { get; }

    public bool IsAlarmVisible { get; }

    public bool HasAssetImage { get; }

    public string DisplayLabel
    {
        get => _displayLabel;
        private set => SetProperty(ref _displayLabel, value);
    }

    public double DisplayX
    {
        get => _displayX;
        private set => SetProperty(ref _displayX, value);
    }

    public double DisplayY
    {
        get => _displayY;
        private set => SetProperty(ref _displayY, value);
    }

    public double DisplayWidth
    {
        get => _displayWidth;
        private set => SetProperty(ref _displayWidth, value);
    }

    public double DisplayHeight
    {
        get => _displayHeight;
        private set => SetProperty(ref _displayHeight, value);
    }

    public double DisplayFillHeight
    {
        get => _displayFillHeight;
        private set => SetProperty(ref _displayFillHeight, value);
    }

    public double DisplayStrokeThickness
    {
        get => _displayStrokeThickness;
        private set => SetProperty(ref _displayStrokeThickness, value);
    }

    public double DisplayBorderThickness
    {
        get => _displayBorderThickness;
        private set => SetProperty(ref _displayBorderThickness, value);
    }

    public Brush DisplayStrokeBrush
    {
        get => _displayStrokeBrush;
        private set => SetProperty(ref _displayStrokeBrush, value);
    }

    public Brush DisplayLabelBrush
    {
        get => _displayLabelBrush;
        private set => SetProperty(ref _displayLabelBrush, value);
    }

    public Visibility HighlightVisibility
    {
        get => _highlightVisibility;
        private set => SetProperty(ref _highlightVisibility, value);
    }

    public double DisplayLabelFontSize
    {
        get => _displayLabelFontSize;
        private set => SetProperty(ref _displayLabelFontSize, value);
    }

    public double InnerLabelMaxWidth
    {
        get => _innerLabelMaxWidth;
        private set => SetProperty(ref _innerLabelMaxWidth, value);
    }

    public double LabelMaxWidth
    {
        get => _labelMaxWidth;
        private set => SetProperty(ref _labelMaxWidth, value);
    }

    // 라벨 Canvas 오버레이의 절대 좌표 — 부모 Grid Width=DisplayWidth 제약 우회용.
    // TextBlock 을 Canvas 안에 두면 measure 가 infinity 라 LabelMaxWidth 까지 자랄 수 있다.
    public double LabelOffsetX
    {
        get => _labelOffsetX;
        private set => SetProperty(ref _labelOffsetX, value);
    }

    public double LabelOffsetY
    {
        get => _labelOffsetY;
        private set => SetProperty(ref _labelOffsetY, value);
    }

    public double DefaultLabelFontSize
    {
        get => _defaultLabelFontSize;
        private set => SetProperty(ref _defaultLabelFontSize, value);
    }

    public double NodeOpacity
    {
        get => _nodeOpacity;
        private set => SetProperty(ref _nodeOpacity, value);
    }

    public double SymbolDisplayScale
    {
        get => _symbolDisplayScale;
        private set => SetProperty(ref _symbolDisplayScale, value);
    }

    public Visibility LabelVisibility
    {
        get => _labelVisibility;
        private set => SetProperty(ref _labelVisibility, value);
    }

    // collision-hide post-pass 가 호출. 다음 ApplyAdaptiveRendering 사이클에서 다시
    // ResolveLabelVisibility 로 원복되므로 매 zoom/pan 마다 재계산 OK.
    internal void HideLabelForCollision()
    {
        if (_labelVisibility == Visibility.Visible)
        {
            _labelVisibility = Visibility.Collapsed;
            OnPropertyChanged(nameof(LabelVisibility));
        }
    }

    public Visibility MinorLabelVisibility
    {
        get => _minorLabelVisibility;
        private set => SetProperty(ref _minorLabelVisibility, value);
    }

    public bool IsLabelMinimized
    {
        get => _isLabelMinimized;
        private set => SetProperty(ref _isLabelMinimized, value);
    }

    public bool IsSelected
    {
        get => _isSelected;
        private set => SetProperty(ref _isSelected, value);
    }

    public bool IsHovered
    {
        get => _isHovered;
        private set => SetProperty(ref _isHovered, value);
    }

    public bool IsConnectedHighlight
    {
        get => _isConnectedHighlight;
        private set => SetProperty(ref _isConnectedHighlight, value);
    }

    public bool IsFlowHighlight
    {
        get => _isFlowHighlight;
        private set => SetProperty(ref _isFlowHighlight, value);
    }

    public string TemplateKind { get; }

    public bool UsesDefaultNodeTemplate { get; }

    public string LabelPrefix { get; }

    public bool IsMajorSymbol { get; }

    public bool IsTextLikeNode { get; }

    public string NodeToolTip { get; }

    internal void SetInteractionState(bool isSelected, bool isConnectedHighlight, bool isHovered)
    {
        IsSelected = isSelected;
        IsConnectedHighlight = isConnectedHighlight;
        IsHovered = isHovered;
    }

    internal void SetFlowHighlight(bool isFlowHighlight)
    {
        IsFlowHighlight = isFlowHighlight;
    }

    internal void SetBackgroundMode(DiagramBackgroundMode backgroundMode)
    {
        _backgroundMode = backgroundMode;
    }

    internal void ApplyAdaptiveRendering(double zoom, DiagramLabelDetailLevel labelDetailLevel)
    {
        double safeZoom = Math.Max(zoom, AdaptiveZoomFloor);
        bool isEmphasized = IsSelected || IsConnectedHighlight || IsHovered || IsFlowHighlight;
        (double minScreenShortSide, double maxScreenLongSide) = ResolveSymbolDisplayBounds();
        double preferredDisplayScale = ResolvePreferredSymbolDisplayScale();
        double displayScale = ComputeSymbolDisplayScale(
            Width,
            Height,
            safeZoom,
            minScreenShortSide,
            maxScreenLongSide,
            preferredDisplayScale);
        double displayWidth = Math.Max(1d, Width * displayScale);
        double displayHeight = Math.Max(1d, Height * displayScale);

        DisplayWidth = displayWidth;
        DisplayHeight = displayHeight;
        DisplayX = X + ((Width - displayWidth) / 2d);
        DisplayY = Y + ((Height - displayHeight) / 2d);
        DisplayFillHeight = Math.Max(0d, displayHeight * Source.FillLevel);
        DisplayStrokeThickness = ResolveDisplayStrokeThickness(StrokeThickness, safeZoom, isEmphasized);
        DisplayBorderThickness = ResolveDisplayStrokeThickness(BorderThickness, safeZoom, isEmphasized);
        DisplayStrokeBrush = ResolveDisplayStrokeBrush(isEmphasized);
        DisplayLabelBrush = ResolveDisplayLabelBrush(isEmphasized);
        HighlightVisibility = isEmphasized ? Visibility.Visible : Visibility.Collapsed;
        SymbolDisplayScale = displayScale;

        string displayLabel = BuildDisplayLabel(Label, labelDetailLevel, isEmphasized);
        DisplayLabel = displayLabel;
        IsLabelMinimized = IsMinimizedLabel(Label, displayLabel, labelDetailLevel);
        LabelVisibility = ResolveLabelVisibility(displayLabel, labelDetailLevel, isEmphasized);
        MinorLabelVisibility = ResolveMinorLabelVisibility(labelDetailLevel);
        NodeOpacity = ResolveNodeOpacity(labelDetailLevel, isEmphasized);
        DisplayLabelFontSize = ResolveDisplayFontSize(LabelFontSize, safeZoom, labelDetailLevel, false);
        DefaultLabelFontSize = ResolveDisplayFontSize(LabelFontSize, safeZoom, labelDetailLevel, true);
        LabelMaxWidth = Math.Max(90d, displayWidth + 18d);
        InnerLabelMaxWidth = Math.Max(60d, displayWidth - 12d);
        // 라벨이 심볼 중심 기준 정렬되도록 음수 X offset 허용 — Canvas 가 부모 폭 제약 무시.
        LabelOffsetX = (displayWidth - LabelMaxWidth) / 2d;
        LabelOffsetY = displayHeight + 4d;
    }

    private static string BuildDisplayLabel(
        string label,
        DiagramLabelDetailLevel labelDetailLevel,
        bool isEmphasized)
    {
        if (string.IsNullOrWhiteSpace(label))
        {
            return string.Empty;
        }

        string trimmed = label.Trim();

        if (isEmphasized || labelDetailLevel == DiagramLabelDetailLevel.Detail)
        {
            return trimmed;
        }

        return string.Empty;
    }

    private Visibility ResolveLabelVisibility(string displayLabel, DiagramLabelDetailLevel labelDetailLevel, bool isEmphasized)
    {
        if (string.IsNullOrWhiteSpace(displayLabel))
        {
            return Visibility.Collapsed;
        }

        if (Visibility != Visibility.Visible)
        {
            return Visibility.Collapsed;
        }

        if (!isEmphasized && labelDetailLevel != DiagramLabelDetailLevel.Detail)
        {
            return Visibility.Collapsed;
        }

        return Visibility.Visible;
    }

    private Visibility ResolveMinorLabelVisibility(DiagramLabelDetailLevel labelDetailLevel)
    {
        // 밀집 도면 강제 hide — 텍스트 layout 비용 + 시각 노이즈 동시 컷.
        if (_suppressMinorLabel)
        {
            return Visibility.Collapsed;
        }
        return Visibility == Visibility.Visible
            && labelDetailLevel == DiagramLabelDetailLevel.Detail
            && !string.IsNullOrWhiteSpace(NodeType)
            && !IsTextLikeNode
            ? Visibility.Visible
            : Visibility.Collapsed;
    }

    internal void SetSceneDensity(double densityScale, bool suppressMinorLabel)
    {
        _sceneDensityScale = Math.Clamp(densityScale, 0.3d, 1d);
        _suppressMinorLabel = suppressMinorLabel;
    }

    private double ResolveNodeOpacity(DiagramLabelDetailLevel labelDetailLevel, bool isEmphasized)
    {
        if (Visibility != Visibility.Visible)
        {
            return 0d;
        }

        if (isEmphasized)
        {
            return 1d;
        }

        if (labelDetailLevel != DiagramLabelDetailLevel.Overview)
        {
            return 1d;
        }

        if (IsTextLikeNode)
        {
            return 0.22d;
        }

        return IsMajorSymbol ? 1d : 0.68d;
    }

    private (double MinScreenShortSide, double MaxScreenLongSide) ResolveSymbolDisplayBounds()
    {
        (double minS, double maxL) = TemplateKind switch
        {
            "valve" or "instrument" or "alarm" => (14d, 36d),
            "tank" or "pump" or "equipment" or "asset" => (24d, 80d),
            _ => (18d, 48d)
        };
        // 밀집 도면에서는 최대 크기를 축소 — 아이콘이 viewport 를 덮어 가독성 떨어지는 것 방지.
        return (minS, maxL * _sceneDensityScale);
    }

    private double ResolvePreferredSymbolDisplayScale()
    {
        return IsTextLikeNode
            ? TextLikeNodeVisualScale
            : DefaultSymbolVisualScale;
    }

    private static double ComputeSymbolDisplayScale(
        double width,
        double height,
        double zoom,
        double minScreenShortSide,
        double maxScreenLongSide,
        double preferredDisplayScale)
    {
        double shortSide = Math.Min(Math.Max(1d, width), Math.Max(1d, height));
        double longSide = Math.Max(Math.Max(1d, width), Math.Max(1d, height));
        double screenShortSide = shortSide * zoom;
        double screenLongSide = longSide * zoom;
        double displayScale = double.IsFinite(preferredDisplayScale) && preferredDisplayScale > 0d
            ? preferredDisplayScale
            : 1d;

        double scaledScreenShortSide = screenShortSide * displayScale;
        if (scaledScreenShortSide > 0d && scaledScreenShortSide < minScreenShortSide)
        {
            displayScale *= minScreenShortSide / scaledScreenShortSide;
        }

        double scaledScreenLongSide = screenLongSide * displayScale;
        if (scaledScreenLongSide > maxScreenLongSide)
        {
            displayScale *= maxScreenLongSide / scaledScreenLongSide;
        }

        return Math.Clamp(displayScale, MinimumSymbolDisplayScale, MaximumSymbolDisplayScale);
    }

    private Brush ResolveDisplayStrokeBrush(bool isEmphasized)
    {
        if (IsSelected)
        {
            return _backgroundMode == DiagramBackgroundMode.Light
                ? DiagramVisualHelper.ToBrush("#0F172A", "#0F172A")
                : Brushes.White;
        }

        if (IsFlowHighlight)
        {
            return Brushes.DeepSkyBlue;
        }

        if (isEmphasized)
        {
            return _backgroundMode == DiagramBackgroundMode.Light
                ? DiagramVisualHelper.ToBrush("#B45309", "#B45309")
                : Brushes.Gold;
        }

        return _backgroundMode == DiagramBackgroundMode.Light
            ? DiagramVisualHelper.EnsureContrastBrush(StrokeBrush, "#1D4ED8")
            : StrokeBrush;
    }

    private Brush ResolveDisplayLabelBrush(bool isEmphasized)
    {
        if (_backgroundMode == DiagramBackgroundMode.Light)
        {
            return isEmphasized
                ? DiagramVisualHelper.ToBrush("#0F172A", "#0F172A")
                : DiagramVisualHelper.EnsureContrastBrush(LabelBrush, "#111827");
        }

        return LabelBrush;
    }

    private static double ResolveDisplayStrokeThickness(double sourceThickness, double zoom, bool isEmphasized)
    {
        double baseThickness = sourceThickness > 0d ? sourceThickness : 1d;
        if (isEmphasized)
        {
            baseThickness += 1.3d;
        }

        double screenThickness = Math.Clamp(
            baseThickness * zoom,
            MinimumScreenStrokeThickness,
            isEmphasized ? MaximumScreenStrokeThickness + 1.4d : MaximumScreenStrokeThickness);

        return screenThickness / zoom;
    }

    private static double ResolveDisplayFontSize(
        double sourceFontSize,
        double zoom,
        DiagramLabelDetailLevel labelDetailLevel,
        bool isDefaultTemplateText)
    {
        double baseFontSize = sourceFontSize > 0d ? sourceFontSize : 12d;
        double minScreenSize = labelDetailLevel switch
        {
            DiagramLabelDetailLevel.Detail => DetailLabelScreenMin,
            DiagramLabelDetailLevel.Overview => OverviewLabelScreenMin,
            _ => NormalLabelScreenMin
        };
        double maxScreenSize = labelDetailLevel switch
        {
            DiagramLabelDetailLevel.Detail => DetailLabelScreenMax,
            DiagramLabelDetailLevel.Overview => OverviewLabelScreenMax,
            _ => NormalLabelScreenMax
        };

        if (isDefaultTemplateText)
        {
            maxScreenSize = Math.Min(maxScreenSize, DefaultTemplateLabelScreenMax);
        }

        double screenSize = Math.Clamp(baseFontSize * zoom, minScreenSize, maxScreenSize);
        return screenSize / zoom;
    }

    private static bool IsMinimizedLabel(
        string originalLabel,
        string displayLabel,
        DiagramLabelDetailLevel labelDetailLevel)
    {
        return !string.IsNullOrWhiteSpace(originalLabel)
            && labelDetailLevel != DiagramLabelDetailLevel.Detail
            && !string.Equals(originalLabel.Trim(), displayLabel, StringComparison.Ordinal);
    }

    private string BuildNodeToolTip()
    {
        List<string> lines =
        [
            $"심볼: {FirstNotEmpty(Label, Id, "이름 없는 심볼")}",
            $"유형: {FirstNotEmpty(NodeType, "유형 정보 없음")}"
        ];

        if (!string.IsNullOrWhiteSpace(Id))
        {
            lines.Add($"태그: {Id}");
        }

        string valueText = FirstNotEmpty(
            string.IsNullOrWhiteSpace(Unit) ? Value : $"{Value} {Unit}",
            State);
        if (!string.IsNullOrWhiteSpace(valueText))
        {
            lines.Add($"상태: {valueText}");
        }

        return string.Join(Environment.NewLine, lines);
    }

    private static string FirstNotEmpty(params string[] values)
    {
        foreach (string value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value.Trim();
            }
        }

        return string.Empty;
    }

    private static bool ResolveIsMajorSymbol(string templateKind)
    {
        return templateKind is "tank" or "valve" or "pump";
    }

    private static bool ResolveIsTextLikeNode(
        string templateKind,
        string templateKey,
        string nodeType,
        string label,
        string symbolAssetKey,
        bool hasAssetImage)
    {
        if (hasAssetImage || ResolveIsMajorSymbol(templateKind))
        {
            return false;
        }

        string key = $"{templateKind} {templateKey} {nodeType} {symbolAssetKey}".Trim().ToLowerInvariant();
        if (key.Contains("text", StringComparison.Ordinal)
            || key.Contains("label", StringComparison.Ordinal)
            || key.Contains("annotation", StringComparison.Ordinal)
            || key.Contains("unknown", StringComparison.Ordinal)
            || key.Contains("default", StringComparison.Ordinal))
        {
            return true;
        }

        string trimmed = label.Trim();
        if (trimmed.Length == 0)
        {
            return false;
        }

        if (trimmed.Length <= 6)
        {
            return true;
        }

        return trimmed.StartsWith("%%", StringComparison.Ordinal)
            || trimmed.All(ch => char.IsLetterOrDigit(ch) || ch is '%' or '-' or '_' or '.');
    }

    private static string ResolveTemplateKind(string templateKey, string nodeType, string symbolAssetKey, bool hasAssetImage)
    {
        string key = $"{symbolAssetKey} {templateKey} {nodeType}"
            .Trim()
            .ToLowerInvariant()
            .Replace("value", "valve", StringComparison.Ordinal);

        if (key.Contains("tank", StringComparison.Ordinal))
        {
            return "tank";
        }

        if (key.Contains("valve", StringComparison.Ordinal))
        {
            return "valve";
        }

        if (key.Contains("pump", StringComparison.Ordinal))
        {
            return "pump";
        }

        if (key.Contains("instrument", StringComparison.Ordinal))
        {
            return "instrument";
        }

        if (key.Contains("equipment", StringComparison.Ordinal))
        {
            return "equipment";
        }

        if (key.Contains("alarm", StringComparison.Ordinal))
        {
            return "alarm";
        }

        if (key.Contains("fitting", StringComparison.Ordinal))
        {
            return "fitting";
        }

        return hasAssetImage ? "asset" : "default";
    }

    private static string ExtractLabelPrefix(string label)
    {
        if (string.IsNullOrWhiteSpace(label))
        {
            return string.Empty;
        }

        string normalized = new(label
            .Trim()
            .Where(char.IsLetterOrDigit)
            .Select(char.ToUpperInvariant)
            .ToArray());

        return new string(normalized.TakeWhile(char.IsLetter).ToArray());
    }
}

public sealed class DiagramEdgeViewModel : ObservableObject
{
    private const double AdaptiveZoomFloor = 0.0001d;
    private const double MinimumScreenStrokeThickness = 0.85d;
    private const double MaximumScreenStrokeThickness = 2.6d;
    private const double MaximumHighlightedScreenStrokeThickness = 5.6d;
    private const double NormalScreenHitThickness = 14d;
    private const double HighlightedScreenHitThickness = 18d;

    private double _displayStrokeThickness;
    private double _displayHitStrokeThickness;
    private double _displayOpacity = 1d;
    private Brush _displayStrokeBrush = Brushes.Transparent;
    private int _displayZIndex;
    private bool _isHovered;
    private bool _isSelected;
    private bool _isConnectedHighlight;
    private bool _isFlowHighlight;
    private DiagramBackgroundMode _backgroundMode = DiagramBackgroundMode.Default;

    public DiagramEdgeViewModel(DiagramEdge edge)
    {
        Source = edge ?? throw new ArgumentNullException(nameof(edge));
        Id = Source.Id;
        From = Source.From;
        To = Source.To;
        RouteType = Source.RouteType;
        Segments = Source.Segments;
        StrokeThickness = Source.StrokeWidth > 0 ? Source.StrokeWidth : 2d;
        StrokeBrush = DiagramVisualHelper.ToBrush(Source.Color, "#36D6FF");
        ZIndex = Source.ZIndex;
        DisplayZIndex = Source.ZIndex;
        Visibility = Source.IsVisible ? Visibility.Visible : Visibility.Collapsed;
        EdgeToolTip = BuildEdgeToolTip();
        ApplyAdaptiveRendering(1d);
    }

    public DiagramEdge Source { get; }

    public string Id { get; }

    public string From { get; }

    public string To { get; }

    public string RouteType { get; }

    public IReadOnlyList<DiagramSegment> Segments { get; }

    public double StrokeThickness { get; }

    public double DisplayStrokeThickness
    {
        get => _displayStrokeThickness;
        private set => SetProperty(ref _displayStrokeThickness, value);
    }

    public double DisplayHitStrokeThickness
    {
        get => _displayHitStrokeThickness;
        private set => SetProperty(ref _displayHitStrokeThickness, value);
    }

    public Brush StrokeBrush { get; }

    public Brush DisplayStrokeBrush
    {
        get => _displayStrokeBrush;
        private set => SetProperty(ref _displayStrokeBrush, value);
    }

    public double DisplayOpacity
    {
        get => _displayOpacity;
        private set => SetProperty(ref _displayOpacity, value);
    }

    public int ZIndex { get; }

    public int DisplayZIndex
    {
        get => _displayZIndex;
        private set => SetProperty(ref _displayZIndex, value);
    }

    public Visibility Visibility { get; }

    public bool IsHovered
    {
        get => _isHovered;
        private set => SetProperty(ref _isHovered, value);
    }

    public bool IsSelected
    {
        get => _isSelected;
        private set => SetProperty(ref _isSelected, value);
    }

    public bool IsConnectedHighlight
    {
        get => _isConnectedHighlight;
        private set => SetProperty(ref _isConnectedHighlight, value);
    }

    public bool IsFlowHighlight
    {
        get => _isFlowHighlight;
        private set => SetProperty(ref _isFlowHighlight, value);
    }

    public string EdgeToolTip { get; }

    internal void SetInteractionState(bool isHovered, bool isSelected, bool isConnectedHighlight)
    {
        IsHovered = isHovered;
        IsSelected = isSelected;
        IsConnectedHighlight = isConnectedHighlight;
    }

    internal void SetFlowHighlight(bool isFlowHighlight)
    {
        IsFlowHighlight = isFlowHighlight;
    }

    internal void SetBackgroundMode(DiagramBackgroundMode backgroundMode)
    {
        _backgroundMode = backgroundMode;
    }

    internal void ApplyAdaptiveRendering(double zoom)
    {
        double safeZoom = Math.Max(zoom, AdaptiveZoomFloor);
        bool isSelectionRelated = IsSelected || IsConnectedHighlight;
        bool isEmphasized = isSelectionRelated || IsHovered || IsFlowHighlight;
        double emphasisThickness = IsSelected
            ? StrokeThickness + 2d
            : IsFlowHighlight
                ? StrokeThickness + 2.6d
                : IsConnectedHighlight
                ? StrokeThickness + 1.4d
                : IsHovered ? StrokeThickness + 1.2d : StrokeThickness;
        double screenThickness = Math.Clamp(
            emphasisThickness * safeZoom,
            MinimumScreenStrokeThickness,
            isEmphasized ? MaximumHighlightedScreenStrokeThickness : MaximumScreenStrokeThickness);

        double displayStrokeThickness = screenThickness / safeZoom;
        DisplayStrokeThickness = displayStrokeThickness;
        DisplayHitStrokeThickness = ResolveDisplayHitStrokeThickness(displayStrokeThickness, safeZoom, isEmphasized);
        DisplayStrokeBrush = ResolveDisplayStrokeBrush();
        DisplayOpacity = IsFlowHighlight || isSelectionRelated ? 1d : IsHovered ? 0.92d : 0.72d;
        DisplayZIndex = IsSelected ? ZIndex + 100 : IsFlowHighlight ? ZIndex + 95 : IsConnectedHighlight ? ZIndex + 90 : IsHovered ? ZIndex + 80 : ZIndex;
    }

    private static double ResolveDisplayHitStrokeThickness(
        double displayStrokeThickness,
        double zoom,
        bool isEmphasized)
    {
        double desiredScreenThickness = isEmphasized
            ? HighlightedScreenHitThickness
            : NormalScreenHitThickness;
        double screenPadding = isEmphasized ? 8d : 6d;

        return Math.Max(
            displayStrokeThickness + (screenPadding / zoom),
            desiredScreenThickness / zoom);
    }

    private Brush ResolveDisplayStrokeBrush()
    {
        if (IsSelected)
        {
            return _backgroundMode == DiagramBackgroundMode.Light
                ? DiagramVisualHelper.ToBrush("#B45309", "#B45309")
                : Brushes.Gold;
        }

        if (IsFlowHighlight)
        {
            return Brushes.DeepSkyBlue;
        }

        if (IsConnectedHighlight)
        {
            return _backgroundMode == DiagramBackgroundMode.Light
                ? DiagramVisualHelper.ToBrush("#B45309", "#B45309")
                : Brushes.Gold;
        }

        if (IsHovered)
        {
            return _backgroundMode == DiagramBackgroundMode.Light
                ? DiagramVisualHelper.ToBrush("#0F172A", "#0F172A")
                : Brushes.White;
        }

        return _backgroundMode == DiagramBackgroundMode.Light
            ? DiagramVisualHelper.EnsureContrastBrush(StrokeBrush, "#1D4ED8")
            : StrokeBrush;
    }

    private string BuildEdgeToolTip()
    {
        List<string> lines =
        [
            $"연결: {FirstNotEmpty(From, "시작 심볼 정보 없음")} -> {FirstNotEmpty(To, "끝 심볼 정보 없음")}",
            $"종류: {FirstNotEmpty(RouteType, "연결 라인")}"
        ];

        if (!string.IsNullOrWhiteSpace(Id))
        {
            lines.Add($"태그: {Id}");
        }

        return string.Join(Environment.NewLine, lines);
    }

    private static string FirstNotEmpty(params string[] values)
    {
        foreach (string value in values)
        {
            if (!string.IsNullOrWhiteSpace(value))
            {
                return value.Trim();
            }
        }

        return string.Empty;
    }
}

public sealed class DiagramPanelViewModel
{
    public DiagramPanelViewModel(DiagramPanel panel)
    {
        Source = panel ?? throw new ArgumentNullException(nameof(panel));

        Id = Source.Id;
        Title = Source.Title;
        ValueText = string.IsNullOrWhiteSpace(Source.Unit) ? Source.Value : $"{Source.Value} {Source.Unit}";
        X = Source.X;
        Y = Source.Y;
        Width = Source.Width;
        Height = Source.Height;
        ZIndex = Source.ZIndex;
        Visibility = Source.IsVisible ? Visibility.Visible : Visibility.Collapsed;

        BackgroundBrush = DiagramVisualHelper.ToBrush(Source.Style.Background, "#0F2D45");
        BorderBrush = DiagramVisualHelper.ToBrush(Source.StateColor, "#2D536E");
        TextBrush = DiagramVisualHelper.ToBrush(Source.LabelStyle.Color, "#F4FBFF");
        AlarmBrush = DiagramVisualHelper.ToAlarmBrush(Source.AlarmState);
        FontFamily = DiagramVisualHelper.ToFontFamily(Source.LabelStyle.FontFamily, "Segoe UI");
        FontWeight = DiagramVisualHelper.ToFontWeight(Source.LabelStyle.FontWeight, FontWeights.SemiBold);
        TitleFontSize = Source.LabelStyle.FontSize > 0 ? Source.LabelStyle.FontSize : 13d;
        ValueFontSize = Math.Max(TitleFontSize + 8d, 22d);
        BorderThickness = Source.Style.BorderThickness > 0 ? Source.Style.BorderThickness : 1d;
        IsAlarmVisible = !string.IsNullOrWhiteSpace(Source.AlarmState) && !Source.AlarmState.Equals("normal", StringComparison.OrdinalIgnoreCase);
    }

    public DiagramPanel Source { get; }

    public string Id { get; }

    public string Title { get; }

    public string ValueText { get; }

    public double X { get; }

    public double Y { get; }

    public double Width { get; }

    public double Height { get; }

    public int ZIndex { get; }

    public Visibility Visibility { get; }

    public Brush BackgroundBrush { get; }

    public Brush BorderBrush { get; }

    public Brush TextBrush { get; }

    public Brush AlarmBrush { get; }

    public FontFamily FontFamily { get; }

    public FontWeight FontWeight { get; }

    public double TitleFontSize { get; }

    public double ValueFontSize { get; }

    public double BorderThickness { get; }

    public bool IsAlarmVisible { get; }
}

public sealed class DiagramAnnotationViewModel : ObservableObject
{
    private const double AdaptiveZoomFloor = 0.0001d;
    private const double NormalAnnotationScreenMin = 6.5d;
    private const double NormalAnnotationScreenMax = 9d;
    private const double DetailAnnotationScreenMin = 7d;
    private const double DetailAnnotationScreenMax = 10d;

    private string _displayText = string.Empty;
    private double _displayFontSize;
    private double _displayOpacity = 1d;
    private Visibility _displayVisibility = Visibility.Visible;
    private Brush _displayForeground = Brushes.Transparent;
    private DiagramBackgroundMode _backgroundMode = DiagramBackgroundMode.Default;

    public DiagramAnnotationViewModel(DiagramAnnotation annotation)
    {
        Source = annotation ?? throw new ArgumentNullException(nameof(annotation));
        Id = Source.Id;
        Text = Source.Text;
        X = Source.X;
        Y = Source.Y;
        Width = Math.Max(0d, Source.Width);
        Height = Math.Max(0d, Source.Height);
        ZIndex = Source.ZIndex;
        Visibility = Source.IsVisible ? Visibility.Visible : Visibility.Collapsed;
        Foreground = DiagramVisualHelper.ToBrush(Source.Style.Color, "#EAF7FF");
        FontFamily = DiagramVisualHelper.ToFontFamily(Source.Style.FontFamily, "Segoe UI");
        FontWeight = DiagramVisualHelper.ToFontWeight(Source.Style.FontWeight, FontWeights.Normal);
        FontSize = Source.Style.FontSize > 0 ? Source.Style.FontSize : 12d;
        ApplyAdaptiveRendering(1d, DiagramLabelDetailLevel.Normal);
    }

    public DiagramAnnotation Source { get; }

    public string Id { get; }

    public string Text { get; }

    public string DisplayText
    {
        get => _displayText;
        private set => SetProperty(ref _displayText, value);
    }

    public double X { get; }

    public double Y { get; }

    public double Width { get; }

    public double Height { get; }

    public int ZIndex { get; }

    public Visibility Visibility { get; }

    public Brush Foreground { get; }

    public Brush DisplayForeground
    {
        get => _displayForeground;
        private set => SetProperty(ref _displayForeground, value);
    }

    public FontFamily FontFamily { get; }

    public FontWeight FontWeight { get; }

    public double FontSize { get; }

    public double DisplayFontSize
    {
        get => _displayFontSize;
        private set => SetProperty(ref _displayFontSize, value);
    }

    public double DisplayOpacity
    {
        get => _displayOpacity;
        private set => SetProperty(ref _displayOpacity, value);
    }

    public Visibility DisplayVisibility
    {
        get => _displayVisibility;
        private set => SetProperty(ref _displayVisibility, value);
    }

    internal void SetBackgroundMode(DiagramBackgroundMode backgroundMode)
    {
        _backgroundMode = backgroundMode;
    }

    internal void ApplyAdaptiveRendering(double zoom, DiagramLabelDetailLevel labelDetailLevel)
    {
        if (Visibility != Visibility.Visible || labelDetailLevel == DiagramLabelDetailLevel.Overview)
        {
            DisplayVisibility = Visibility.Collapsed;
            DisplayText = Text;
            DisplayOpacity = 0d;
            DisplayFontSize = FontSize;
            DisplayForeground = ResolveDisplayForeground();
            return;
        }

        double safeZoom = Math.Max(zoom, AdaptiveZoomFloor);
        double maxScreenSize = labelDetailLevel == DiagramLabelDetailLevel.Detail
            ? DetailAnnotationScreenMax
            : NormalAnnotationScreenMax;
        double minScreenSize = labelDetailLevel == DiagramLabelDetailLevel.Detail
            ? DetailAnnotationScreenMin
            : NormalAnnotationScreenMin;
        double screenSize = Math.Clamp(FontSize * safeZoom, minScreenSize, maxScreenSize);

        DisplayVisibility = Visibility.Visible;
        DisplayText = labelDetailLevel == DiagramLabelDetailLevel.Detail ? Text : BuildDisplayText(Text);
        DisplayOpacity = labelDetailLevel == DiagramLabelDetailLevel.Detail ? 1d : 0.78d;
        DisplayFontSize = screenSize / safeZoom;
        DisplayForeground = ResolveDisplayForeground();
    }

    private Brush ResolveDisplayForeground()
    {
        return _backgroundMode == DiagramBackgroundMode.Light
            ? DiagramVisualHelper.EnsureContrastBrush(Foreground, "#111827")
            : Foreground;
    }

    private static string BuildDisplayText(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return string.Empty;
        }

        string trimmed = text.Trim();
        return trimmed.Length <= 18 ? trimmed : trimmed[..18] + "...";
    }
}

internal static class DiagramVisualHelper
{
    // 같은 색 brush 가 노드/엣지 수백 개에 매번 새로 생성되던 것을 frozen 한 개 공유로.
    // GC + WPF dependency tracker 부담 컷.
    private static readonly System.Collections.Concurrent.ConcurrentDictionary<string, Brush> s_brushCache = new(StringComparer.Ordinal);

    public static Brush ToBrush(string? value, string fallback)
    {
        string candidate = string.IsNullOrWhiteSpace(value) ? fallback : value;
        string cacheKey = candidate + "|" + fallback;
        return s_brushCache.GetOrAdd(cacheKey, _ => BuildFrozenBrush(candidate, fallback));
    }

    private static Brush BuildFrozenBrush(string candidate, string fallback)
    {
        Brush brush;
        try
        {
            brush = (new BrushConverter().ConvertFromString(candidate) as Brush)
                ?? new SolidColorBrush((Color)ColorConverter.ConvertFromString(fallback)!);
        }
        catch (FormatException)
        {
            brush = new SolidColorBrush((Color)ColorConverter.ConvertFromString(fallback)!);
        }
        if (brush.CanFreeze)
        {
            brush.Freeze();
        }
        return brush;
    }

    public static Brush EnsureContrastBrush(Brush brush, string fallback)
    {
        if (brush is SolidColorBrush solidColorBrush && GetRelativeLuminance(solidColorBrush.Color) <= 0.32d)
        {
            return brush;
        }

        return ToBrush(fallback, fallback);
    }

    public static Brush ToAlarmBrush(string? alarmState)
    {
        if (string.Equals(alarmState, "critical", StringComparison.OrdinalIgnoreCase)
            || string.Equals(alarmState, "alarm", StringComparison.OrdinalIgnoreCase))
        {
            return ToBrush("#FF5252", "#FF5252");
        }

        if (string.Equals(alarmState, "warning", StringComparison.OrdinalIgnoreCase))
        {
            return ToBrush("#FFC857", "#FFC857");
        }

        return ToBrush("#3F7D63", "#3F7D63");
    }

    public static FontFamily ToFontFamily(string? value, string fallback)
    {
        return new FontFamily(string.IsNullOrWhiteSpace(value) ? fallback : value);
    }

    public static FontWeight ToFontWeight(string? value, FontWeight fallback)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return fallback;
        }

        try
        {
            FontWeightConverter converter = new();
            object? converted = converter.ConvertFrom(null, CultureInfo.InvariantCulture, value);
            return converted is FontWeight weight ? weight : fallback;
        }
        catch (FormatException)
        {
            return fallback;
        }
        catch (NotSupportedException)
        {
            return fallback;
        }
    }

    private static double GetRelativeLuminance(Color color)
    {
        double red = NormalizeColorChannel(color.R);
        double green = NormalizeColorChannel(color.G);
        double blue = NormalizeColorChannel(color.B);

        return (0.2126d * red) + (0.7152d * green) + (0.0722d * blue);
    }

    private static double NormalizeColorChannel(byte value)
    {
        double normalized = value / 255d;
        return normalized <= 0.03928d
            ? normalized / 12.92d
            : Math.Pow((normalized + 0.055d) / 1.055d, 2.4d);
    }
}
