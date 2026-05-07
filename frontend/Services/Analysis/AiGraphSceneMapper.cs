using System;
using System.Collections.Generic;
using System.Linq;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

internal static class AiGraphSceneMapper
{
    private const double DefaultSceneWidth = 1920d;
    private const double DefaultSceneHeight = 1080d;
    private const double MinimumNodeSize = 24d;
    private const double DefaultNodeSize = 72d;

    public static DiagramScene Map(AiGraphResultDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        DiagramScene scene = new()
        {
            Width = ResolveSceneDimension(dto.ImageSizePx, 0, DefaultSceneWidth),
            Height = ResolveSceneDimension(dto.ImageSizePx, 1, DefaultSceneHeight),
            BackgroundStyle = new DiagramStyle
            {
                Background = "#10263B"
            },
            Nodes = MapNodes(dto.Nodes),
            Edges = MapEdges(dto.Edges),
            Panels = Array.Empty<DiagramPanel>(),
            Annotations = Array.Empty<DiagramAnnotation>()
        };

        return DiagramSceneNormalizer.Normalize(scene, FirstNotEmpty(dto.ImagePath, "ai-graph") ?? "ai-graph");
    }

    private static IReadOnlyList<DiagramNode> MapNodes(IReadOnlyList<AiGraphNodeDto>? nodes)
    {
        if (nodes is null || nodes.Count == 0)
        {
            return Array.Empty<DiagramNode>();
        }

        List<DiagramNode> mappedNodes = [];
        int fallbackIndex = 0;

        foreach (AiGraphNodeDto node in nodes)
        {
            if (node.BboxPx is not { Count: >= 4 })
            {
                continue;
            }

            string id = FirstNotEmpty(node.NodeId, node.Tag, $"node-{fallbackIndex}") ?? $"node-{fallbackIndex}";
            string templateKey = NormalizeTemplateKey(FirstNotEmpty(node.Category, node.Type));
            string label = FirstNotEmpty(node.Tag, node.NodeId, id) ?? id;
            double x = node.BboxPx[0];
            double y = node.BboxPx[1];
            double width = ResolveNodeSize(node.BboxPx[2] - node.BboxPx[0]);
            double height = ResolveNodeSize(node.BboxPx[3] - node.BboxPx[1]);

            mappedNodes.Add(new DiagramNode
            {
                Id = id,
                Type = templateKey,
                TemplateKey = templateKey,
                SymbolAssetKey = string.Empty,
                X = x,
                Y = y,
                Width = width,
                Height = height,
                Rotation = 0d,
                ZIndex = 20,
                Label = label,
                Value = string.Empty,
                Unit = string.Empty,
                State = node.Essential == true ? "essential" : "normal",
                StateColor = ResolveNodeStateColor(templateKey, node.Essential),
                AlarmState = string.Empty,
                FillLevel = templateKey == "tank" ? 0.45d : 0d,
                IsVisible = true,
                Style = BuildNodeStyle(templateKey),
                LabelStyle = new DiagramTextStyle
                {
                    Color = "#E8F6FF",
                    FontWeight = "SemiBold",
                    FontSize = 12d
                }
            });

            fallbackIndex++;
        }

        return mappedNodes;
    }

    private static IReadOnlyList<DiagramEdge> MapEdges(IReadOnlyList<AiGraphEdgeDto>? edges)
    {
        if (edges is null || edges.Count == 0)
        {
            return Array.Empty<DiagramEdge>();
        }

        List<DiagramEdge> mappedEdges = [];
        int fallbackIndex = 0;

        foreach (AiGraphEdgeDto edge in edges)
        {
            string id = FirstNotEmpty(
                    edge.EdgeId,
                    ToDisplayValue(edge.LogicalGroupId),
                    ToDisplayValue(edge.PipeGroupId),
                    $"edge-{fallbackIndex}")
                ?? $"edge-{fallbackIndex}";

            mappedEdges.Add(new DiagramEdge
            {
                Id = id,
                From = edge.FromNode ?? string.Empty,
                To = edge.ToNode ?? string.Empty,
                Segments = BuildSegments(edge.PolylinePx),
                StrokeWidth = 3d,
                Color = ResolveEdgeColor(edge),
                ZIndex = 5,
                RouteType = FirstNotEmpty(edge.Type, edge.Status, edge.GroupStatus) ?? string.Empty,
                IsVisible = true
            });

            fallbackIndex++;
        }

        return mappedEdges;
    }

    private static IReadOnlyList<DiagramSegment> BuildSegments(IReadOnlyList<double[]>? polyline)
    {
        if (polyline is null || polyline.Count < 2)
        {
            return Array.Empty<DiagramSegment>();
        }

        List<DiagramSegment> segments = [];

        for (int index = 1; index < polyline.Count; index++)
        {
            double[] start = polyline[index - 1];
            double[] end = polyline[index];

            if (start.Length < 2 || end.Length < 2)
            {
                continue;
            }

            segments.Add(new DiagramSegment
            {
                X1 = start[0],
                Y1 = start[1],
                X2 = end[0],
                Y2 = end[1]
            });
        }

        return segments;
    }

    private static double ResolveSceneDimension(IReadOnlyList<double>? imageSizePx, int index, double fallback)
    {
        if (imageSizePx is { Count: > 1 } && imageSizePx[index] > 0d)
        {
            return imageSizePx[index];
        }

        return fallback;
    }

    private static double ResolveNodeSize(double value)
    {
        if (value > 0d)
        {
            return Math.Max(value, MinimumNodeSize);
        }

        return DefaultNodeSize;
    }

    private static DiagramStyle BuildNodeStyle(string templateKey)
    {
        string stroke = ResolveNodeStrokeColor(templateKey);

        return new DiagramStyle
        {
            Fill = "#17324D",
            Background = "#17324D",
            Stroke = stroke,
            Foreground = "#E8F6FF",
            BorderBrush = stroke,
            StrokeWidth = 2.5d,
            BorderThickness = 1.5d
        };
    }

    private static string NormalizeTemplateKey(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return "symbol";
        }

        // AI category/type 값을 렌더러가 지원하는 템플릿 키로 정규화한다.
        // 알 수 없는 값은 도면 렌더링이 깨지지 않도록 기본 symbol로 처리한다.
        string normalized = value.Trim().ToLowerInvariant();

        if (normalized.Contains("valve", StringComparison.Ordinal)
            || normalized is "v" or "xv" or "av")
        {
            return "valve";
        }

        if (normalized.Contains("tank", StringComparison.Ordinal)
            || normalized.StartsWith("tk", StringComparison.Ordinal))
        {
            return "tank";
        }

        if (normalized.Contains("pump", StringComparison.Ordinal)
            || normalized is "p")
        {
            return "pump";
        }

        if (normalized.Contains("equipment", StringComparison.Ordinal)
            || normalized.Contains("equip", StringComparison.Ordinal))
        {
            return "equipment";
        }

        if (normalized.Contains("instrument", StringComparison.Ordinal)
            || normalized.Contains("instr", StringComparison.Ordinal))
        {
            return "instrument";
        }

        return normalized switch
        {
            "symbol" => "symbol",
            "unknown" => "unknown",
            _ => "symbol"
        };
    }

    private static string ResolveNodeStateColor(string templateKey, bool? essential)
    {
        if (essential == true)
        {
            return "#22C55E";
        }

        return templateKey switch
        {
            "tank" => "#2DD681",
            "pump" => "#FF6B5F",
            "valve" => "#36D6FF",
            _ => "#9CA3AF"
        };
    }

    private static string ResolveNodeStrokeColor(string templateKey)
    {
        return templateKey switch
        {
            "tank" => "#A7D8F0",
            "pump" => "#8FD8F5",
            "valve" => "#B9E7F8",
            "equipment" => "#C4B5FD",
            "instrument" => "#F9A8D4",
            _ => "#9ACBE1"
        };
    }

    private static string ResolveEdgeColor(AiGraphEdgeDto edge)
    {
        string status = FirstNotEmpty(edge.GroupStatus, edge.Status)?.Trim().ToLowerInvariant() ?? string.Empty;

        return status switch
        {
            "group_full" or "full" or "connected" => "#22C55E",
            "group_partial" or "partial" => "#F59E0B",
            "group_orphan" or "orphan" => "#EF4444",
            _ => "#9CA3AF"
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static string? ToDisplayValue(System.Text.Json.JsonElement? value)
    {
        if (value is null || value.Value.ValueKind == System.Text.Json.JsonValueKind.Null)
        {
            return null;
        }

        return value.Value.ValueKind == System.Text.Json.JsonValueKind.String
            ? value.Value.GetString()
            : value.Value.ToString();
    }
}
