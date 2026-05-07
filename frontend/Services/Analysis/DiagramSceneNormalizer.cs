using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using frontend.Models.Diagram;

namespace frontend.Services.Analysis;

internal static class DiagramSceneNormalizer
{
    private const double TargetVisibleLongSide = 1200d;
    private const double MinimumScale = 0.05d;
    private const double MaximumScale = 8d;
    private const double MinimumNodeShortSide = 28d;
    private const double MinimumPanelWidth = 120d;
    private const double MinimumPanelHeight = 64d;

    public static DiagramScene Normalize(DiagramScene scene, string source)
    {
        ArgumentNullException.ThrowIfNull(scene);

        Rect rawBounds = ComputeVisibleBounds(scene);
        if (rawBounds.IsEmpty || rawBounds.Width <= 0d || rawBounds.Height <= 0d)
        {
            RenderDiagnosticsLogger.LogSceneNormalization(
                source,
                rawBounds,
                rawBounds,
                1d,
                scene.Nodes.Count,
                scene.Edges.Count,
                scene.Annotations.Count,
                scene.Panels.Count);
            return scene;
        }

        double longSide = Math.Max(rawBounds.Width, rawBounds.Height);
        double scale = Math.Clamp(TargetVisibleLongSide / longSide, MinimumScale, MaximumScale);

        DiagramScene normalized = new()
        {
            Width = Math.Max(1d, scene.Width * scale),
            Height = Math.Max(1d, scene.Height * scale),
            BackgroundStyle = scene.BackgroundStyle,
            Nodes = scene.Nodes.Select(node => NormalizeNode(node, rawBounds, scale)).ToArray(),
            Edges = scene.Edges.Select(edge => NormalizeEdge(edge, rawBounds, scale)).ToArray(),
            Panels = scene.Panels.Select(panel => NormalizePanel(panel, rawBounds, scale)).ToArray(),
            Annotations = scene.Annotations.Select(annotation => NormalizeAnnotation(annotation, rawBounds, scale)).ToArray()
        };

        Rect effectiveBounds = ComputeVisibleBounds(normalized);
        RenderDiagnosticsLogger.LogSceneNormalization(
            source,
            rawBounds,
            effectiveBounds,
            scale,
            normalized.Nodes.Count,
            normalized.Edges.Count,
            normalized.Annotations.Count,
            normalized.Panels.Count);

        return normalized;
    }

    internal static Rect ComputeVisibleBounds(DiagramScene scene)
    {
        List<Rect> bounds = [];
        Rect? sceneLimit = BuildSceneLimit(scene);

        foreach (DiagramNode node in scene.Nodes.Where(node => node.IsVisible))
        {
            Rect nodeBounds = BuildRotatedRect(
                node.X,
                node.Y,
                Math.Max(0d, node.Width),
                Math.Max(0d, node.Height),
                node.Rotation,
                Math.Max(node.Style.StrokeWidth, node.Style.BorderThickness));

            IncludeIfValid(bounds, nodeBounds, sceneLimit);
            IncludeIfValid(bounds, BuildNodeLabelBounds(node), sceneLimit);
        }

        foreach (DiagramPanel panel in scene.Panels.Where(panel => panel.IsVisible))
        {
            IncludeIfValid(
                bounds,
                new Rect(
                    panel.X,
                    panel.Y,
                    Math.Max(0d, panel.Width),
                    Math.Max(0d, panel.Height)),
                sceneLimit);
        }

        foreach (DiagramEdge edge in scene.Edges.Where(edge => edge.IsVisible))
        {
            double padding = Math.Max(0d, edge.StrokeWidth / 2d) + 8d;
            foreach (DiagramSegment segment in edge.Segments)
            {
                IncludeIfValid(
                    bounds,
                    BuildSegmentBounds(segment.X1, segment.Y1, segment.X2, segment.Y2, padding),
                    sceneLimit);
            }
        }

        foreach (DiagramAnnotation annotation in scene.Annotations.Where(annotation => annotation.IsVisible))
        {
            double width = annotation.Width > 0d
                ? annotation.Width
                : EstimateTextWidth(annotation.Text, annotation.Style.FontSize);
            double height = annotation.Height > 0d
                ? annotation.Height
                : Math.Max(annotation.Style.FontSize * 1.4d, 1d);

            IncludeIfValid(bounds, new Rect(annotation.X, annotation.Y, width, height), sceneLimit);
        }

        return bounds.Count == 0
            ? Rect.Empty
            : bounds.Aggregate(Rect.Union);
    }

    private static DiagramNode NormalizeNode(DiagramNode node, Rect rawBounds, double scale)
    {
        double width = NormalizeLength(node.Width, scale);
        double height = NormalizeLength(node.Height, scale);

        if (width > 0d && height > 0d)
        {
            double shortSide = Math.Min(width, height);
            if (shortSide < MinimumNodeShortSide)
            {
                double sizeScale = MinimumNodeShortSide / shortSide;
                width *= sizeScale;
                height *= sizeScale;
            }
        }

        Point center = NormalizePoint(
            node.X + (node.Width / 2d),
            node.Y + (node.Height / 2d),
            rawBounds,
            scale);

        return new DiagramNode
        {
            Id = node.Id,
            Type = node.Type,
            TemplateKey = node.TemplateKey,
            SymbolAssetKey = node.SymbolAssetKey,
            X = center.X - (width / 2d),
            Y = center.Y - (height / 2d),
            Width = width,
            Height = height,
            Rotation = node.Rotation,
            ZIndex = node.ZIndex,
            Label = node.Label,
            Value = node.Value,
            Unit = node.Unit,
            State = node.State,
            StateColor = node.StateColor,
            AlarmState = node.AlarmState,
            FillLevel = node.FillLevel,
            IsVisible = node.IsVisible,
            Style = node.Style,
            LabelStyle = node.LabelStyle
        };
    }

    private static DiagramEdge NormalizeEdge(DiagramEdge edge, Rect rawBounds, double scale)
    {
        return new DiagramEdge
        {
            Id = edge.Id,
            From = edge.From,
            To = edge.To,
            Segments = edge.Segments
                .Select(segment => NormalizeSegment(segment, rawBounds, scale))
                .Where(IsValidSegment)
                .ToArray(),
            StrokeWidth = edge.StrokeWidth,
            Color = edge.Color,
            ZIndex = edge.ZIndex,
            RouteType = edge.RouteType,
            IsVisible = edge.IsVisible
        };
    }

    private static DiagramPanel NormalizePanel(DiagramPanel panel, Rect rawBounds, double scale)
    {
        Point topLeft = NormalizePoint(panel.X, panel.Y, rawBounds, scale);

        return new DiagramPanel
        {
            Id = panel.Id,
            Title = panel.Title,
            Value = panel.Value,
            Unit = panel.Unit,
            PanelStyle = panel.PanelStyle,
            State = panel.State,
            StateColor = panel.StateColor,
            AlarmState = panel.AlarmState,
            X = topLeft.X,
            Y = topLeft.Y,
            Width = Math.Max(NormalizeLength(panel.Width, scale), MinimumPanelWidth),
            Height = Math.Max(NormalizeLength(panel.Height, scale), MinimumPanelHeight),
            ZIndex = panel.ZIndex,
            IsVisible = panel.IsVisible,
            Style = panel.Style,
            LabelStyle = panel.LabelStyle
        };
    }

    private static DiagramAnnotation NormalizeAnnotation(DiagramAnnotation annotation, Rect rawBounds, double scale)
    {
        Point topLeft = NormalizePoint(annotation.X, annotation.Y, rawBounds, scale);

        return new DiagramAnnotation
        {
            Id = annotation.Id,
            Text = annotation.Text,
            X = topLeft.X,
            Y = topLeft.Y,
            Width = NormalizeLength(annotation.Width, scale),
            Height = NormalizeLength(annotation.Height, scale),
            ZIndex = annotation.ZIndex,
            IsVisible = annotation.IsVisible,
            Style = annotation.Style
        };
    }

    private static DiagramSegment NormalizeSegment(DiagramSegment segment, Rect rawBounds, double scale)
    {
        Point start = NormalizePoint(segment.X1, segment.Y1, rawBounds, scale);
        Point end = NormalizePoint(segment.X2, segment.Y2, rawBounds, scale);

        return new DiagramSegment
        {
            X1 = start.X,
            Y1 = start.Y,
            X2 = end.X,
            Y2 = end.Y
        };
    }

    private static Point NormalizePoint(double x, double y, Rect rawBounds, double scale)
    {
        if (!IsFinite(x) || !IsFinite(y))
        {
            return new Point();
        }

        return new Point((x - rawBounds.X) * scale, (y - rawBounds.Y) * scale);
    }

    private static double NormalizeLength(double value, double scale)
    {
        return IsFinite(value) && value > 0d ? value * scale : 0d;
    }

    private static Rect BuildRotatedRect(double x, double y, double width, double height, double rotation, double padding)
    {
        if (!IsFinite(x) || !IsFinite(y) || !IsFinite(width) || !IsFinite(height))
        {
            return Rect.Empty;
        }

        double normalizedPadding = Math.Max(0d, padding);
        if (width <= 0d && height <= 0d)
        {
            return new Rect(x - normalizedPadding, y - normalizedPadding, normalizedPadding * 2d, normalizedPadding * 2d);
        }

        double radians = rotation * Math.PI / 180d;
        double cos = Math.Cos(radians);
        double sin = Math.Sin(radians);
        double centerX = x + (width / 2d);
        double centerY = y + (height / 2d);
        Point[] corners =
        [
            new Point(x, y),
            new Point(x + width, y),
            new Point(x + width, y + height),
            new Point(x, y + height)
        ];

        List<Point> transformed = [];
        foreach (Point corner in corners)
        {
            double dx = corner.X - centerX;
            double dy = corner.Y - centerY;
            transformed.Add(new Point(
                centerX + (dx * cos) - (dy * sin),
                centerY + (dx * sin) + (dy * cos)));
        }

        double minX = transformed.Min(point => point.X) - normalizedPadding;
        double minY = transformed.Min(point => point.Y) - normalizedPadding;
        double maxX = transformed.Max(point => point.X) + normalizedPadding;
        double maxY = transformed.Max(point => point.Y) + normalizedPadding;

        return new Rect(minX, minY, Math.Max(1d, maxX - minX), Math.Max(1d, maxY - minY));
    }

    private static Rect BuildNodeLabelBounds(DiagramNode node)
    {
        if (string.IsNullOrWhiteSpace(node.Label))
        {
            return Rect.Empty;
        }

        double fontSize = node.LabelStyle.FontSize > 0d ? node.LabelStyle.FontSize : 12d;
        double labelWidth = EstimateTextWidth(node.Label, fontSize);
        double labelHeight = Math.Max(fontSize * 1.4d, 1d);
        double centerX = node.X + (node.Width / 2d);

        return new Rect(
            centerX - (labelWidth / 2d),
            node.Y + node.Height + 8d,
            labelWidth,
            labelHeight + 24d);
    }

    private static Rect BuildSegmentBounds(double x1, double y1, double x2, double y2, double padding)
    {
        if (!IsFinite(x1) || !IsFinite(y1) || !IsFinite(x2) || !IsFinite(y2))
        {
            return Rect.Empty;
        }

        double minX = Math.Min(x1, x2) - padding;
        double minY = Math.Min(y1, y2) - padding;
        double maxX = Math.Max(x1, x2) + padding;
        double maxY = Math.Max(y1, y2) + padding;

        return new Rect(minX, minY, Math.Max(1d, maxX - minX), Math.Max(1d, maxY - minY));
    }

    private static double EstimateTextWidth(string text, double fontSize)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            return Math.Max(fontSize, 1d);
        }

        return Math.Max(fontSize, text.Trim().Length * fontSize * 0.62d);
    }

    private static Rect? BuildSceneLimit(DiagramScene scene)
    {
        if (scene.Width <= 0d
            || scene.Height <= 0d
            || !IsFinite(scene.Width)
            || !IsFinite(scene.Height))
        {
            return null;
        }

        return new Rect(
            -scene.Width,
            -scene.Height,
            scene.Width * 3d,
            scene.Height * 3d);
    }

    private static void IncludeIfValid(List<Rect> bounds, Rect rect, Rect? sceneLimit)
    {
        if (rect.IsEmpty
            || !IsFinite(rect.X)
            || !IsFinite(rect.Y)
            || !IsFinite(rect.Width)
            || !IsFinite(rect.Height))
        {
            return;
        }

        if (sceneLimit.HasValue && !rect.IntersectsWith(sceneLimit.Value))
        {
            return;
        }

        bounds.Add(rect);
    }

    private static bool IsValidSegment(DiagramSegment segment)
    {
        return IsFinite(segment.X1)
            && IsFinite(segment.Y1)
            && IsFinite(segment.X2)
            && IsFinite(segment.Y2);
    }

    private static bool IsFinite(double value)
    {
        return !double.IsNaN(value) && !double.IsInfinity(value);
    }
}
