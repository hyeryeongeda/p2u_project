using System;
using System.Collections.Generic;

namespace frontend.Models.Diagram;

public sealed class DiagramScene
{
    public double Width { get; init; }

    public double Height { get; init; }

    public DiagramStyle BackgroundStyle { get; init; } = DiagramStyle.Empty;

    public IReadOnlyList<DiagramNode> Nodes { get; init; } = Array.Empty<DiagramNode>();

    public IReadOnlyList<DiagramEdge> Edges { get; init; } = Array.Empty<DiagramEdge>();

    public IReadOnlyList<DiagramPanel> Panels { get; init; } = Array.Empty<DiagramPanel>();

    public IReadOnlyList<DiagramAnnotation> Annotations { get; init; } = Array.Empty<DiagramAnnotation>();
}

public sealed class DiagramNode
{
    public string Id { get; init; } = string.Empty;

    public string Type { get; init; } = string.Empty;

    public string TemplateKey { get; init; } = string.Empty;

    public string SymbolAssetKey { get; init; } = string.Empty;

    public double X { get; init; }

    public double Y { get; init; }

    public double Width { get; init; }

    public double Height { get; init; }

    public double Rotation { get; init; }

    public int ZIndex { get; init; }

    public string Label { get; init; } = string.Empty;

    public string Value { get; init; } = string.Empty;

    public string Unit { get; init; } = string.Empty;

    public string State { get; init; } = string.Empty;

    public string StateColor { get; init; } = string.Empty;

    public string AlarmState { get; init; } = string.Empty;

    public double FillLevel { get; init; }

    public bool IsVisible { get; init; } = true;

    public DiagramStyle Style { get; init; } = DiagramStyle.Empty;

    public DiagramTextStyle LabelStyle { get; init; } = DiagramTextStyle.Empty;
}

public sealed class DiagramEdge
{
    public string Id { get; init; } = string.Empty;

    public string From { get; init; } = string.Empty;

    public string To { get; init; } = string.Empty;

    public IReadOnlyList<DiagramSegment> Segments { get; init; } = Array.Empty<DiagramSegment>();

    public double StrokeWidth { get; init; } = 2d;

    public string Color { get; init; } = string.Empty;

    public int ZIndex { get; init; }

    public string RouteType { get; init; } = string.Empty;

    public bool IsVisible { get; init; } = true;
}

public sealed class DiagramSegment
{
    public double X1 { get; init; }

    public double Y1 { get; init; }

    public double X2 { get; init; }

    public double Y2 { get; init; }
}

public sealed class DiagramPanel
{
    public string Id { get; init; } = string.Empty;

    public string Title { get; init; } = string.Empty;

    public string Value { get; init; } = string.Empty;

    public string Unit { get; init; } = string.Empty;

    public string PanelStyle { get; init; } = string.Empty;

    public string State { get; init; } = string.Empty;

    public string StateColor { get; init; } = string.Empty;

    public string AlarmState { get; init; } = string.Empty;

    public double X { get; init; }

    public double Y { get; init; }

    public double Width { get; init; }

    public double Height { get; init; }

    public int ZIndex { get; init; }

    public bool IsVisible { get; init; } = true;

    public DiagramStyle Style { get; init; } = DiagramStyle.Empty;

    public DiagramTextStyle LabelStyle { get; init; } = DiagramTextStyle.Empty;
}

public sealed class DiagramAnnotation
{
    public string Id { get; init; } = string.Empty;

    public string Text { get; init; } = string.Empty;

    public double X { get; init; }

    public double Y { get; init; }

    public double Width { get; init; }

    public double Height { get; init; }

    public int ZIndex { get; init; }

    public bool IsVisible { get; init; } = true;

    public DiagramTextStyle Style { get; init; } = DiagramTextStyle.Empty;
}

public sealed class DiagramStyle
{
    public static DiagramStyle Empty { get; } = new();

    public string Fill { get; init; } = string.Empty;

    public string Background { get; init; } = string.Empty;

    public string Stroke { get; init; } = string.Empty;

    public string Foreground { get; init; } = string.Empty;

    public string BorderBrush { get; init; } = string.Empty;

    public double StrokeWidth { get; init; } = 1d;

    public double BorderThickness { get; init; } = 1d;

    public string FontFamily { get; init; } = string.Empty;

    public string FontWeight { get; init; } = string.Empty;

    public double FontSize { get; init; } = 12d;

    public double Padding { get; init; } = 8d;
}

public sealed class DiagramTextStyle
{
    public static DiagramTextStyle Empty { get; } = new();

    public string Color { get; init; } = string.Empty;

    public string FontFamily { get; init; } = string.Empty;

    public string FontWeight { get; init; } = string.Empty;

    public double FontSize { get; init; } = 12d;

    public string Alignment { get; init; } = string.Empty;
}
