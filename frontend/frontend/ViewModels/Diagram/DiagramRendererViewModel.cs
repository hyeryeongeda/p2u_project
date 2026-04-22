using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows;
using System.Windows.Media;
using frontend.Controls.Diagram;
using frontend.Core;
using frontend.Models.Diagram;

namespace frontend.ViewModels.Diagram;

public sealed class DiagramRendererViewModel : ObservableObject
{
    private double _zoom = 1d;

    public DiagramRendererViewModel(DiagramScene scene)
    {
        ArgumentNullException.ThrowIfNull(scene);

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

    public double Zoom
    {
        get => _zoom;
        set => SetProperty(ref _zoom, Math.Clamp(value, 0.25d, 4d));
    }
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
