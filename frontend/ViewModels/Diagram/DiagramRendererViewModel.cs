using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using frontend.Controls.Diagram;
using frontend.Core;
using frontend.Models.Diagram;
using frontend.Services.Analysis;

namespace frontend.ViewModels.Diagram;

public sealed class DiagramRendererViewModel : ObservableObject
{
    private const double MinZoom = 0.02d;
    private const double MaxZoom = 6d;
    private const double ZoomStepFactor = 1.12d;
    private const double ZoomChangeEpsilon = 0.0001d;

    // Fit 시 컨테이너 100% 영역 대비 잘라낼 패딩 비율(약 2%).
    // 너무 작은 컨테이너에서는 최소 패딩으로, 너무 큰 컨테이너에서는 최대 패딩으로 클램프한다.
    // 도면이 컨테이너에 최대한 가깝게 채워지도록 패딩을 타이트하게 유지한다.
    private const double FitViewportPaddingRatio = 0.02d;
    private const double FitViewportPaddingMin = 8d;
    private const double FitViewportPaddingMax = 32d;
    private const double RenderSurfacePadding = 48d;
    private const double ContentBoundsExtraPadding = 8d;

    private const double SoftClampRatio = 0.18d;
    private const double SoftClampMinMargin = 80d;
    private const double SoftClampMaxMargin = 220d;
    private const double SmallSceneDriftRatio = 0.12d;
    private const double SmallSceneDriftMin = 36d;
    private const double SmallSceneDriftMax = 120d;

    private double _zoom = 1d;
    private double _offsetX;
    private double _offsetY;
    private DiagramFitMode _fitMode = DiagramFitMode.Fit;
    private double _viewportWidth;
    private double _viewportHeight;
    private bool _isPanning;
    private double _panStartViewportX;
    private double _panStartViewportY;
    private double _panStartOffsetX;
    private double _panStartOffsetY;
    private double _lastFitScale = 1d;

    public DiagramRendererViewModel(DiagramScene scene)
    {
        ArgumentNullException.ThrowIfNull(scene);

        ResetToFitCommand = new RelayCommand(ResetToFit);
        ZoomInCommand = new RelayCommand(ZoomIn);
        ZoomOutCommand = new RelayCommand(ZoomOut);

        SceneWidth = scene.Width;
        SceneHeight = scene.Height;
        BackgroundBrush = DiagramVisualHelper.ToBrush(scene.BackgroundStyle.Background, "#10263B");

        Edges = scene.Edges
            .OrderBy(edge => edge.ZIndex)
            .Select(edge => new DiagramEdgeViewModel(edge))
            .ToArray();

        Nodes = scene.Nodes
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

        RawContentBounds = ComputeSourceContentBounds();
        RenderWidth = Math.Max(1d, RawContentBounds.Width + (RenderSurfacePadding * 2d));
        RenderHeight = Math.Max(1d, RawContentBounds.Height + (RenderSurfacePadding * 2d));
        ContentTranslateX = -RawContentBounds.X + RenderSurfacePadding;
        ContentTranslateY = -RawContentBounds.Y + RenderSurfacePadding;
        EffectiveContentBounds = new Rect(RenderSurfacePadding, RenderSurfacePadding, RawContentBounds.Width, RawContentBounds.Height);
        ContentBounds = EffectiveContentBounds;
    }

    /// <summary>
    /// 실제 도면 콘텐츠(노드/엣지/패널/주석)를 모두 감싸는 월드 좌표계 바운딩 박스.
    /// 콘텐츠가 없을 경우 scene의 선언된 크기로 폴백한다.
    /// </summary>
    private Rect ContentBounds { get; }

    public Rect RawContentBounds { get; }

    public Rect EffectiveContentBounds { get; }

    /// <summary>
    /// 실제 도면 콘텐츠의 가로/세로 비율 (Width / Height).
    /// 호스트 컨테이너가 도면 비율에 맞춰 높이를 자동 조정할 때 사용한다.
    /// 콘텐츠가 비어있거나 비율이 비정상인 경우 16:9로 폴백한다.
    /// </summary>
    public double ContentAspectRatio
    {
        get
        {
            Rect bounds = ContentBounds;
            if (bounds.Width <= 0d || bounds.Height <= 0d)
            {
                return 16d / 9d;
            }

            return bounds.Width / bounds.Height;
        }
    }

    public double SceneWidth { get; }

    public double SceneHeight { get; }

    public double RenderWidth { get; }

    public double RenderHeight { get; }

    public double ContentTranslateX { get; }

    public double ContentTranslateY { get; }

    public Brush BackgroundBrush { get; }

    public IReadOnlyList<DiagramEdgeViewModel> Edges { get; }

    public IReadOnlyList<DiagramNodeViewModel> Nodes { get; }

    public IReadOnlyList<DiagramPanelViewModel> Panels { get; }

    public IReadOnlyList<DiagramAnnotationViewModel> Annotations { get; }

    public ICommand ResetToFitCommand { get; }

    public ICommand ZoomInCommand { get; }

    public ICommand ZoomOutCommand { get; }

    public double Zoom
    {
        get => _zoom;
        private set
        {
            if (SetProperty(ref _zoom, ClampZoom(value)))
            {
                OnPropertyChanged(nameof(ZoomLabel));
            }
        }
    }

    public string ZoomLabel => ((int)Math.Round(Zoom * 100d)).ToString(CultureInfo.InvariantCulture) + "%";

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

    public void UpdateViewportSize(double viewportWidth, double viewportHeight)
    {
        if (viewportWidth <= 0d || viewportHeight <= 0d)
        {
            return;
        }

        _viewportWidth = viewportWidth;
        _viewportHeight = viewportHeight;

        if (FitMode == DiagramFitMode.Fit)
        {
            ApplyFitToViewport();
            LogViewport(viewportWidth, viewportHeight);
            return;
        }

        SetCamera(Zoom, OffsetX, OffsetY);
        LogViewport(viewportWidth, viewportHeight);
    }

    public void ResetToFit()
    {
        // Reset Fit: 사용자가 줌/팬을 어떻게 변경했더라도 fit 모드로 되돌리고
        // 컨테이너 크기를 100% 기준으로 콘텐츠를 다시 계산해 중앙 정렬한다.
        FitMode = DiagramFitMode.Fit;

        if (_viewportWidth <= 0d || _viewportHeight <= 0d)
        {
            // 뷰포트 크기가 아직 측정되지 않은 경우, 다음 SizeChanged에서 자동으로 fit이 적용된다.
            return;
        }

        ApplyFitToViewport();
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
        if (_viewportWidth <= 0d || _viewportHeight <= 0d)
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

    public void SetManualCamera(double zoom, double offsetX, double offsetY)
    {
        FitMode = DiagramFitMode.Manual;
        SetCamera(zoom, offsetX, offsetY);
    }

    private void ApplyFitToViewport()
    {
        if (_viewportWidth <= 0d || _viewportHeight <= 0d)
        {
            return;
        }

        Rect bounds = ContentBounds;

        if (bounds.Width <= 0d || bounds.Height <= 0d)
        {
            // 콘텐츠 정보가 없으면 기본 줌 1.0으로 두고 뷰포트 중앙에 위치시킨다.
            _lastFitScale = 1d;
            SetCamera(1d, _viewportWidth / 2d, _viewportHeight / 2d);
            return;
        }

        // 1) 컨테이너의 너비/높이 100%를 기준으로, 비율형 패딩(약 4%, [12,56]px)을 좌우/상하 양쪽에서 제거한다.
        double horizontalPadding = ClampRange(
            _viewportWidth * FitViewportPaddingRatio,
            FitViewportPaddingMin,
            FitViewportPaddingMax);
        double verticalPadding = ClampRange(
            _viewportHeight * FitViewportPaddingRatio,
            FitViewportPaddingMin,
            FitViewportPaddingMax);

        double availableWidth = Math.Max(1d, _viewportWidth - (horizontalPadding * 2d));
        double availableHeight = Math.Max(1d, _viewportHeight - (verticalPadding * 2d));

        // 2) 종횡비(Aspect Ratio)를 유지하면서 컨테이너에 contain되도록 두 비율 중 더 작은 쪽을 채택.
        //    fitZoom * bounds.Width  <= availableWidth
        //    fitZoom * bounds.Height <= availableHeight
        double zoomByWidth = availableWidth / bounds.Width;
        double zoomByHeight = availableHeight / bounds.Height;
        double fitZoom = ClampZoom(Math.Min(zoomByWidth, zoomByHeight));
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

        SetCamera(fitZoom, centeredOffsetX, centeredOffsetY);
    }

    private Rect ComputeSourceContentBounds()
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
            double labelHeight = Math.Max(node.LabelFontSize * 1.4d, 1d);
            double centerX = node.X + (node.Width / 2d);
            IncludeRect(
                centerX - (labelWidth / 2d),
                node.Y + node.Height + 8d,
                labelWidth,
                labelHeight + 24d,
                ContentBoundsExtraPadding);
        }

        foreach (DiagramNodeViewModel node in Nodes)
        {
            if (node.Visibility != Visibility.Visible)
            {
                continue;
            }

            double width = Math.Max(0d, node.Width);
            double height = Math.Max(0d, node.Height);
            double padding = Math.Max(node.StrokeThickness, node.BorderThickness) + ContentBoundsExtraPadding;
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
            IncludeRect(panel.X, panel.Y, width, height, panel.BorderThickness + ContentBoundsExtraPadding);
        }

        foreach (DiagramEdgeViewModel edge in Edges)
        {
            if (edge.Visibility != Visibility.Visible)
            {
                continue;
            }

            double padding = Math.Max(0d, edge.StrokeThickness / 2d) + ContentBoundsExtraPadding;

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

            IncludeRect(annotation.X, annotation.Y, width, height, ContentBoundsExtraPadding);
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
        Point clampedOffset = ClampOffset(clampedZoom, offsetX, offsetY);

        Zoom = clampedZoom;
        OffsetX = clampedOffset.X;
        OffsetY = clampedOffset.Y;
    }

    private static double ClampZoom(double value)
    {
        return Math.Clamp(value, MinZoom, MaxZoom);
    }

    private Point ClampOffset(double zoom, double offsetX, double offsetY)
    {
        if (_viewportWidth <= 0d || _viewportHeight <= 0d)
        {
            return new Point(offsetX, offsetY);
        }

        Rect bounds = ContentBounds;

        double clampedOffsetX = ClampAxis(offsetX, bounds.X, bounds.Width, zoom, _viewportWidth);
        double clampedOffsetY = ClampAxis(offsetY, bounds.Y, bounds.Height, zoom, _viewportHeight);

        return new Point(clampedOffsetX, clampedOffsetY);
    }

    private static double ClampAxis(double offset, double worldMin, double worldSize, double zoom, double viewportSize)
    {
        double scaledSize = Math.Max(0d, worldSize * zoom);
        double softMargin = ClampRange(viewportSize * SoftClampRatio, SoftClampMinMargin, SoftClampMaxMargin);

        if (scaledSize >= viewportSize)
        {
            // 콘텐츠가 뷰포트보다 큼: 사용자가 자유롭게 팬 가능하되, 콘텐츠가 완전히 화면 밖으로 사라지지 않도록 soft margin을 둔다.
            // 콘텐츠의 viewport 좌측 가장자리: offset + worldMin * zoom  →  softMargin 이하 유지
            // 콘텐츠의 viewport 우측 가장자리: offset + (worldMin + worldSize) * zoom  →  viewportSize - softMargin 이상 유지
            double minOffset = viewportSize - softMargin - ((worldMin + worldSize) * zoom);
            double maxOffset = softMargin - (worldMin * zoom);
            return Math.Clamp(offset, minOffset, maxOffset);
        }

        // 콘텐츠가 뷰포트보다 작음: 콘텐츠 중심이 뷰포트 중앙에 오는 오프셋 ± 허용 드리프트로 제한.
        double worldCenter = worldMin + (worldSize / 2d);
        double centeredOffset = (viewportSize / 2d) - (worldCenter * zoom);
        double allowedDrift = ClampRange(viewportSize * SmallSceneDriftRatio, SmallSceneDriftMin, SmallSceneDriftMax);
        double minCenteredOffset = centeredOffset - allowedDrift;
        double maxCenteredOffset = centeredOffset + allowedDrift;

        return Math.Clamp(offset, minCenteredOffset, maxCenteredOffset);
    }

    private static double ClampRange(double value, double min, double max)
    {
        return Math.Clamp(value, min, max);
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
            _lastFitScale,
            Nodes.Count,
            Edges.Count,
            Annotations.Count,
            Panels.Count,
            Zoom,
            OffsetX,
            OffsetY);
    }
}

public enum DiagramFitMode
{
    Fit,
    Manual,
}

public sealed class DiagramNodeViewModel
{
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
}

public sealed class DiagramEdgeViewModel
{
    public DiagramEdgeViewModel(DiagramEdge edge)
    {
        Source = edge ?? throw new ArgumentNullException(nameof(edge));
        Id = Source.Id;
        From = Source.From;
        To = Source.To;
        Segments = Source.Segments;
        StrokeThickness = Source.StrokeWidth > 0 ? Source.StrokeWidth : 2d;
        StrokeBrush = DiagramVisualHelper.ToBrush(Source.Color, "#36D6FF");
        ZIndex = Source.ZIndex;
        Visibility = Source.IsVisible ? Visibility.Visible : Visibility.Collapsed;
    }

    public DiagramEdge Source { get; }

    public string Id { get; }

    public string From { get; }

    public string To { get; }

    public IReadOnlyList<DiagramSegment> Segments { get; }

    public double StrokeThickness { get; }

    public Brush StrokeBrush { get; }

    public int ZIndex { get; }

    public Visibility Visibility { get; }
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

public sealed class DiagramAnnotationViewModel
{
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
    }

    public DiagramAnnotation Source { get; }

    public string Id { get; }

    public string Text { get; }

    public double X { get; }

    public double Y { get; }

    public double Width { get; }

    public double Height { get; }

    public int ZIndex { get; }

    public Visibility Visibility { get; }

    public Brush Foreground { get; }

    public FontFamily FontFamily { get; }

    public FontWeight FontWeight { get; }

    public double FontSize { get; }
}

internal static class DiagramVisualHelper
{
    public static Brush ToBrush(string? value, string fallback)
    {
        string candidate = string.IsNullOrWhiteSpace(value) ? fallback : value;
        try
        {
            Brush? brush = new BrushConverter().ConvertFromString(candidate) as Brush;
            return brush ?? new SolidColorBrush((Color)ColorConverter.ConvertFromString(fallback)!);
        }
        catch (FormatException)
        {
            return new SolidColorBrush((Color)ColorConverter.ConvertFromString(fallback)!);
        }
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
}
