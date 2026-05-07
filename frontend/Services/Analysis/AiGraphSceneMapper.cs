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
    private const string CommonSensorAssetKey = "Sensors/CommonSensor.png";
    private const string FlowMeterAssetKey = "Sensors/FlowMeter.png";
    private const string PressureAssetKey = "Sensors/Pressure.png";
    private const string TemperatureAssetKey = "Sensors/Temperature.png";
    private const string ExternalUnitAssetKey = "Units/ExternalUnit.png";
    private const string DrainBoxAssetKey = "Panels/DrainBox.png";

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
            AiGraphNodeMapping mapping = ResolveNodeMapping(node);
            string label = FirstNotEmpty(node.Tag, node.NodeId, id) ?? id;
            double x = node.BboxPx[0];
            double y = node.BboxPx[1];
            double width = ResolveNodeSize(node.BboxPx[2] - node.BboxPx[0]);
            double height = ResolveNodeSize(node.BboxPx[3] - node.BboxPx[1]);

            mappedNodes.Add(new DiagramNode
            {
                Id = id,
                Type = mapping.NodeType,
                TemplateKey = mapping.TemplateKey,
                SymbolAssetKey = mapping.SymbolAssetKey,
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
                StateColor = ResolveNodeStateColor(mapping.TemplateKey, node.Essential),
                AlarmState = string.Empty,
                FillLevel = mapping.TemplateKey == "tank" ? 0.45d : 0d,
                IsVisible = true,
                Style = BuildNodeStyle(mapping.TemplateKey),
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

    private static AiGraphNodeMapping ResolveNodeMapping(AiGraphNodeDto node)
    {
        string category = NormalizeLookupToken(node.Category);
        string type = NormalizeLookupToken(node.Type);
        string tag = NormalizeLookupToken(node.Tag);
        string tagPrefix = ExtractAlphaPrefix(tag);
        string typePrefix = ExtractAlphaPrefix(type);

        if (IsTank(category, type, tagPrefix))
        {
            return new AiGraphNodeMapping("tank", string.Empty, "tank");
        }

        if (IsValve(category, type, tagPrefix, typePrefix))
        {
            return new AiGraphNodeMapping("valve", string.Empty, "valve");
        }

        if (IsPump(category, type, tag, tagPrefix))
        {
            return new AiGraphNodeMapping("pump", string.Empty, "pump");
        }

        if (IsInstrument(category, type, tagPrefix, typePrefix))
        {
            return new AiGraphNodeMapping("instrument", ResolveInstrumentAssetKey(tagPrefix, typePrefix), "instrument");
        }

        if (IsEquipment(category, type))
        {
            return new AiGraphNodeMapping("equipment", ExternalUnitAssetKey, "equipment");
        }

        if (IsAlarm(category, type))
        {
            return new AiGraphNodeMapping("alarm", CommonSensorAssetKey, "alarm");
        }

        if (IsDrainLike(tag))
        {
            return new AiGraphNodeMapping("drain", DrainBoxAssetKey, "equipment");
        }

        if (IsFitting(category, type))
        {
            return new AiGraphNodeMapping("fitting", string.Empty, "fitting");
        }

        return new AiGraphNodeMapping("unknown", string.Empty, "unknown");
    }

    private static bool IsTank(string category, string type, string tagPrefix)
    {
        return ContainsAny(category, "TANK", "TK")
            || ContainsAny(type, "TANK")
            || tagPrefix is "TK";
    }

    private static bool IsValve(string category, string type, string tagPrefix, string typePrefix)
    {
        return ContainsAny(category, "VALVE")
            || ContainsAny(type, "VALVE")
            || IsAny(tagPrefix, "ACV", "FCV", "TOV", "BV", "XV", "AV", "MV", "CV", "FV", "LV", "SV", "HV")
            || IsAny(typePrefix, "ACV", "FCV", "TOV", "BV", "XV", "AV", "MV", "CV", "FV", "LV", "SV", "HV");
    }

    private static bool IsPump(string category, string type, string tag, string tagPrefix)
    {
        return ContainsAny(category, "PUMP")
            || ContainsAny(type, "PUMP")
            || tag is "P" or "PMP"
            || tagPrefix is "PMP";
    }

    private static bool IsInstrument(string category, string type, string tagPrefix, string typePrefix)
    {
        return ContainsAny(category, "INSTRUMENT", "INSTR")
            || ContainsAny(type, "INSTRUMENT", "INSTR")
            || IsInstrumentPrefix(tagPrefix)
            || IsInstrumentPrefix(typePrefix);
    }

    private static bool IsEquipment(string category, string type)
    {
        return ContainsAny(category, "EQUIPMENT", "EQUIP")
            || ContainsAny(type, "EQUIPMENT", "EQUIP");
    }

    private static bool IsAlarm(string category, string type)
    {
        return ContainsAny(category, "ALARM")
            || ContainsAny(type, "ALARM");
    }

    private static bool IsFitting(string category, string type)
    {
        return ContainsAny(category, "FITTING", "FITT")
            || ContainsAny(type, "FITTING", "FITT");
    }

    private static bool IsInstrumentPrefix(string prefix)
    {
        return IsAny(
            prefix,
            "PT",
            "TT",
            "TI",
            "FI",
            "FT",
            "LT",
            "LIC",
            "FIC",
            "TIC",
            "PI",
            "TE",
            "FS",
            "LS",
            "LA",
            "LI",
            "FE",
            "FIT",
            "LIT",
            "PIT",
            "AIT",
            "AT",
            "DP",
            "DR",
            "FA",
            "LKS");
    }

    private static string ResolveInstrumentAssetKey(string tagPrefix, string typePrefix)
    {
        string prefix = !string.IsNullOrWhiteSpace(tagPrefix) ? tagPrefix : typePrefix;

        if (IsAny(prefix, "PT", "PI", "PIT", "DP"))
        {
            return PressureAssetKey;
        }

        if (IsAny(prefix, "TT", "TI", "TIC", "TE"))
        {
            return TemperatureAssetKey;
        }

        if (IsAny(prefix, "FT", "FI", "FIC", "FE", "FIT", "FS", "FA"))
        {
            return FlowMeterAssetKey;
        }

        return CommonSensorAssetKey;
    }

    private static bool IsDrainLike(string value)
    {
        return ContainsAny(value, "DRAIN");
    }

    private static bool ContainsAny(string value, params string[] needles)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return false;
        }

        return needles.Any(needle => value.Contains(needle, StringComparison.Ordinal));
    }

    private static bool IsAny(string value, params string[] expected)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return false;
        }

        return expected.Contains(value, StringComparer.Ordinal);
    }

    private static string NormalizeLookupToken(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        return new string(value
            .Trim()
            .Where(char.IsLetterOrDigit)
            .Select(char.ToUpperInvariant)
            .ToArray());
    }

    private static string ExtractAlphaPrefix(string value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        return new string(value.TakeWhile(char.IsLetter).ToArray());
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
            "instrument" => "#60A5FA",
            "equipment" => "#C4B5FD",
            "alarm" => "#F9A8D4",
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
            "alarm" => "#F9A8D4",
            "fitting" => "#D8B4FE",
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

    private sealed record AiGraphNodeMapping(string TemplateKey, string SymbolAssetKey, string NodeType);
}
