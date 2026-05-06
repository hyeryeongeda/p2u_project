using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Windows;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

internal static class RenderDiagnosticsLogger
{
    private static readonly object SyncRoot = new();
    private static readonly string LogFilePath = Path.Combine(
        Path.GetTempPath(),
        "PIDAutoUI",
        "render-diagnostics.log");

    public static void LogMockDocumentDto(string source, DrawingAnalysisDocumentDto dto)
    {
        DrawingAnalysisExtentsDto? extents = dto.Metadata?.DrawingExtents;
        Log(
            "mock-json-load",
            $"{source}: symbols={dto.Symbols?.Count ?? 0}, edges={dto.Edges?.Count ?? 0}, texts={dto.Texts?.Count ?? 0}, "
            + $"extents=({FormatNumber(extents?.X ?? 0d)},{FormatNumber(extents?.Y ?? 0d)},{FormatNumber(extents?.Width ?? 0d)},{FormatNumber(extents?.Height ?? 0d)})");
    }

    public static void LogAnalysisDocument(string source, AnalysisDocument document)
    {
        AnalysisDrawingExtents extents = document.Metadata.DrawingExtents;

        Log(
            "analysis-document",
            $"{source}: symbols={document.Symbols.Count}, edges={document.Edges.Count}, texts={document.Texts.Count}, "
            + $"firstSymbolBbox={FormatBoundingBox(document.Symbols.FirstOrDefault()?.Bbox)}, "
            + $"firstEdgePolyline={FormatPolyline(document.Edges.FirstOrDefault()?.Polyline)}, "
            + $"extents=({FormatNumber(extents.X)},{FormatNumber(extents.Y)},{FormatNumber(extents.Width)},{FormatNumber(extents.Height)})");
    }

    public static void LogDiagramScene(string source, DiagramScene scene)
    {
        (double minX, double maxX, double minY, double maxY) = ComputeSceneBounds(scene);

        Log(
            "diagram-scene",
            $"{source}: nodes={scene.Nodes.Count}, edges={scene.Edges.Count}, annotations={scene.Annotations.Count}, "
            + $"firstNodeBbox={FormatNode(scene.Nodes.FirstOrDefault())}, "
            + $"firstEdgePolyline={FormatSegments(scene.Edges.FirstOrDefault()?.Segments)}, "
            + $"sceneSize=({FormatNumber(scene.Width)},{FormatNumber(scene.Height)}), "
            + $"sceneBounds=({FormatNumber(minX)},{FormatNumber(maxX)},{FormatNumber(minY)},{FormatNumber(maxY)})");
    }

    public static void LogRendererBinding(string source, DiagramScene scene)
    {
        Log(
            "renderer-binding",
            $"{source}: nodes={scene.Nodes.Count}, edges={scene.Edges.Count}, annotations={scene.Annotations.Count}, "
            + $"sceneSize=({FormatNumber(scene.Width)},{FormatNumber(scene.Height)})");
    }

    public static void LogRendererViewport(
        string source,
        double viewportWidth,
        double viewportHeight,
        double sceneWidth,
        double sceneHeight,
        double renderWidth,
        double renderHeight,
        Rect rawContentBounds,
        Rect effectiveContentBounds,
        double fitScale,
        int nodeCount,
        int edgeCount,
        int annotationCount,
        int panelCount,
        double zoom,
        double offsetX,
        double offsetY)
    {
        Log(
            "renderer-viewport",
            $"{source}: viewport=({FormatNumber(viewportWidth)},{FormatNumber(viewportHeight)}), "
            + $"scene=({FormatNumber(sceneWidth)},{FormatNumber(sceneHeight)}), "
            + $"render=({FormatNumber(renderWidth)},{FormatNumber(renderHeight)}), "
            + $"rawBounds={FormatRect(rawContentBounds)}, effectiveBounds={FormatRect(effectiveContentBounds)}, "
            + $"fitScale={fitScale.ToString("0.####", CultureInfo.InvariantCulture)}, "
            + $"nodes={nodeCount}, edges={edgeCount}, annotations={annotationCount}, panels={panelCount}, "
            + $"camera=(zoom={zoom.ToString("0.####", CultureInfo.InvariantCulture)}, x={FormatNumber(offsetX)}, y={FormatNumber(offsetY)})");
    }

    public static void LogSceneNormalization(
        string source,
        Rect rawBounds,
        Rect effectiveBounds,
        double scale,
        int nodeCount,
        int edgeCount,
        int annotationCount,
        int panelCount)
    {
        Log(
            "scene-normalization",
            $"{source}: rawBounds={FormatRect(rawBounds)}, effectiveBounds={FormatRect(effectiveBounds)}, "
            + $"scale={scale.ToString("0.####", CultureInfo.InvariantCulture)}, "
            + $"nodes={nodeCount}, edges={edgeCount}, annotations={annotationCount}, panels={panelCount}");
    }

    public static void LogSceneWarning(string source, string message)
    {
        Log("diagram-scene-warning", $"{source}: {message}");
    }

    private static void Log(string stage, string message)
    {
        string line = $"{DateTimeOffset.Now:O} [{stage}] {message}";
        Trace.WriteLine(line);
        Debug.WriteLine(line);

        try
        {
            string? directory = Path.GetDirectoryName(LogFilePath);
            if (!string.IsNullOrWhiteSpace(directory))
            {
                Directory.CreateDirectory(directory);
            }

            lock (SyncRoot)
            {
                File.AppendAllText(LogFilePath, line + Environment.NewLine);
            }
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    private static string FormatBoundingBox(AnalysisBoundingBox? bbox)
    {
        if (bbox is null)
        {
            return "none";
        }

        return $"x={FormatNumber(bbox.XMin)}, y={FormatNumber(bbox.YMin)}, width={FormatNumber(bbox.Width)}, height={FormatNumber(bbox.Height)}";
    }

    private static string FormatNode(DiagramNode? node)
    {
        if (node is null)
        {
            return "none";
        }

        return $"x={FormatNumber(node.X)}, y={FormatNumber(node.Y)}, width={FormatNumber(node.Width)}, height={FormatNumber(node.Height)}";
    }

    private static string FormatPolyline(IReadOnlyList<IReadOnlyList<double>>? polyline)
    {
        if (polyline is null || polyline.Count == 0)
        {
            return "none";
        }

        return string.Join(
            " -> ",
            polyline
                .Where(point => point.Count >= 2)
                .Select(point => $"({FormatNumber(point[0])},{FormatNumber(point[1])})"));
    }

    private static string FormatSegments(IReadOnlyList<DiagramSegment>? segments)
    {
        if (segments is null || segments.Count == 0)
        {
            return "none";
        }

        return string.Join(
            " | ",
            segments.Select(segment =>
                $"({FormatNumber(segment.X1)},{FormatNumber(segment.Y1)})->({FormatNumber(segment.X2)},{FormatNumber(segment.Y2)})"));
    }

    private static (double minX, double maxX, double minY, double maxY) ComputeSceneBounds(DiagramScene scene)
    {
        List<double> xs = [];
        List<double> ys = [];

        foreach (DiagramNode node in scene.Nodes)
        {
            xs.Add(node.X);
            xs.Add(node.X + node.Width);
            ys.Add(node.Y);
            ys.Add(node.Y + node.Height);
        }

        foreach (DiagramEdge edge in scene.Edges)
        {
            foreach (DiagramSegment segment in edge.Segments)
            {
                xs.Add(segment.X1);
                xs.Add(segment.X2);
                ys.Add(segment.Y1);
                ys.Add(segment.Y2);
            }
        }

        foreach (DiagramAnnotation annotation in scene.Annotations)
        {
            xs.Add(annotation.X);
            xs.Add(annotation.X + annotation.Width);
            ys.Add(annotation.Y);
            ys.Add(annotation.Y + annotation.Height);
        }

        foreach (DiagramPanel panel in scene.Panels)
        {
            xs.Add(panel.X);
            xs.Add(panel.X + panel.Width);
            ys.Add(panel.Y);
            ys.Add(panel.Y + panel.Height);
        }

        return xs.Count == 0
            ? (double.NaN, double.NaN, double.NaN, double.NaN)
            : (xs.Min(), xs.Max(), ys.Min(), ys.Max());
    }

    private static string FormatRect(Rect rect)
    {
        return rect.IsEmpty
            ? "empty"
            : $"({FormatNumber(rect.X)},{FormatNumber(rect.Y)},{FormatNumber(rect.Width)},{FormatNumber(rect.Height)})";
    }

    private static string FormatNumber(double value)
    {
        return double.IsNaN(value)
            ? "NaN"
            : value.ToString("0.##", CultureInfo.InvariantCulture);
    }
}
