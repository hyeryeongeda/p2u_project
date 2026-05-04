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
    private const double FitViewportMargin = 24d;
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
    }

    public double SceneWidth { get; }

    public double SceneHeight { get; }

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
        FitMode = DiagramFitMode.Fit;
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

        if (SceneWidth <= 0d || SceneHeight <= 0d)
        {
            SetCamera(1d, 0d, 0d);
            return;
        }

        Rect cameraBounds = GetCameraBounds();
        double contentWidth = Math.Max(1d, cameraBounds.Width);
        double contentHeight = Math.Max(1d, cameraBounds.Height);
        double availableWidth = Math.Max(1d, _viewportWidth - (FitViewportMargin * 2d));
        double availableHeight = Math.Max(1d, _viewportHeight - (FitViewportMargin * 2d));
        double fitZoom = ClampZoom(Math.Min(availableWidth / contentWidth, availableHeight / contentHeight));
        double scaledWidth = contentWidth * fitZoom;
        double scaledHeight = contentHeight * fitZoom;
        double centeredOffsetX = ((_viewportWidth - scaledWidth) / 2d) - (cameraBounds.X * fitZoom);
        double centeredOffsetY = ((_viewportHeight - scaledHeight) / 2d) - (cameraBounds.Y * fitZoom);

        SetCamera(fitZoom, centeredOffsetX, centeredOffsetY);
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

        Rect cameraBounds = GetCameraBounds();
        double scaledWidth = Math.Max(0d, cameraBounds.Width * zoom);
        double scaledHeight = Math.Max(0d, cameraBounds.Height * zoom);

        double clampedOffsetX = ClampAxis(offsetX, cameraBounds.X * zoom, scaledWidth, _viewportWidth);
        double clampedOffsetY = ClampAxis(offsetY, cameraBounds.Y * zoom, scaledHeight, _viewportHeight);

        return new Point(clampedOffsetX, clampedOffsetY);
    }

    private static double ClampAxis(double offset, double scaledContentStart, double scaledContentSize, double viewportSize)
    {
        double softMargin = ClampRange(viewportSize * SoftClampRatio, SoftClampMinMargin, SoftClampMaxMargin);
        double contentStart = offset + scaledContentStart;

        if (scaledContentSize >= viewportSize)
        {
            double minContentStart = viewportSize - softMargin - scaledContentSize;
            double maxContentStart = softMargin;
            return Math.Clamp(contentStart, minContentStart, maxContentStart) - scaledContentStart;
        }

        double centeredOffset = (viewportSize - scaledContentSize) / 2d;
        double allowedDrift = ClampRange(viewportSize * SmallSceneDriftRatio, SmallSceneDriftMin, SmallSceneDriftMax);
        double minCenteredOffset = centeredOffset - allowedDrift;
        double maxCenteredOffset = centeredOffset + allowedDrift;

        return Math.Clamp(contentStart, minCenteredOffset, maxCenteredOffset) - scaledContentStart;
    }

    private Rect GetCameraBounds()
    {
        if (TryCalculateContentBounds(out Rect contentBounds))
        {
            return contentBounds;
        }

        return new Rect(0d, 0d, Math.Max(1d, SceneWidth), Math.Max(1d, SceneHeight));
    }

    private bool TryCalculateContentBounds(out Rect bounds)
    {
        bool hasBounds = false;
        double minX = 0d;
        double minY = 0d;
        double maxX = 0d;
        double maxY = 0d;

        foreach (DiagramNodeViewModel node in Nodes.Where(node => node.Visibility == Visibility.Visible))
        {
            AddBounds(node.X, node.Y, node.Width, node.Height);
        }

        foreach (DiagramEdgeViewModel edge in Edges.Where(edge => edge.Visibility == Visibility.Visible))
        {
            foreach (DiagramSegment segment in edge.Segments)
            {
                AddPoint(segment.X1, segment.Y1);
                AddPoint(segment.X2, segment.Y2);
            }
        }

        foreach (DiagramPanelViewModel panel in Panels.Where(panel => panel.Visibility == Visibility.Visible))
        {
            AddBounds(panel.X, panel.Y, panel.Width, panel.Height);
        }

        foreach (DiagramAnnotationViewModel annotation in Annotations.Where(annotation => annotation.Visibility == Visibility.Visible))
        {
            AddPoint(annotation.X, annotation.Y);
        }

        if (!hasBounds)
        {
            bounds = Rect.Empty;
            return false;
        }

        bounds = new Rect(new Point(minX, minY), new Point(maxX, maxY));
        return bounds.Width > 0d || bounds.Height > 0d;

        void AddBounds(double x, double y, double width, double height)
        {
            if (!IsFinite(x) || !IsFinite(y) || !IsFinite(width) || !IsFinite(height))
            {
                return;
            }

            AddPoint(x, y);
            AddPoint(x + width, y + height);
        }

        void AddPoint(double x, double y)
        {
            if (!IsFinite(x) || !IsFinite(y))
            {
                return;
            }

            if (!hasBounds)
            {
                minX = x;
                minY = y;
                maxX = x;
                maxY = y;
                hasBounds = true;
                return;
            }

            minX = Math.Min(minX, x);
            minY = Math.Min(minY, y);
            maxX = Math.Max(maxX, x);
            maxY = Math.Max(maxY, y);
        }
    }

    private static bool IsFinite(double value)
    {
        return !double.IsNaN(value) && !double.IsInfinity(value);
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
            Nodes.Count,
            Edges.Count,
            Annotations.Count,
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
