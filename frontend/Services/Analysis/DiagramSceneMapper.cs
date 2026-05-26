using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Text.Json;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;
using frontend.Services.Api;

namespace frontend.Services.Analysis;

internal static class DiagramSceneMapper
{
    internal static bool LooksLikeDiagramScene(JsonElement root)
    {
        return TryFindScenePayload(root) is not null;
    }

    public static DiagramScene? TryMap(AnalysisDocument? document)
    {
        return document is null ? null : Map(document);
    }

    public static DiagramScene Map(AnalysisDocument document)
    {
        ArgumentNullException.ThrowIfNull(document);

        AnalysisDrawingExtents extents = document.Metadata.DrawingExtents;
        double originX = extents.X;
        double originY = extents.Y;

        DiagramScene scene = new()
        {
            Width = ResolveSceneWidth(document, originX),
            Height = ResolveSceneHeight(document, originY),
            BackgroundStyle = new DiagramStyle
            {
                Background = "#10263B"
            },
            Nodes = document.Symbols.Select(symbol => MapNode(symbol, originX, originY)).ToArray(),
            Edges = document.Edges.Select(edge => MapEdge(edge, originX, originY)).ToArray(),
            Panels = Array.Empty<DiagramPanel>(),
            Annotations = document.Texts.Select(text => MapAnnotation(text, originX, originY)).ToArray()
        };

        scene = DiagramSceneNormalizer.Normalize(scene, FirstNotEmpty(document.Metadata.SourceFile, "analysis-document") ?? "analysis-document");
        RenderDiagnosticsLogger.LogDiagramScene(document.Metadata.SourceFile, scene);
        return scene;
    }

    public static DiagramScene? TryMapLegacy(DrawingResultResponseDto response)
    {
        ArgumentNullException.ThrowIfNull(response);

        JsonElement? payload = FindPayload(response.Result, response.Data, response.Drawing, response.Extra);
        return payload is null ? null : TryMapLegacy(payload.Value);
    }

    public static DiagramScene? TryMapLegacy(JsonElement payload)
    {
        JsonElement? scenePayload = TryFindScenePayload(payload);
        if (scenePayload is null)
        {
            return null;
        }

        DiagramSceneDto? dto = JsonSerializer.Deserialize<DiagramSceneDto>(scenePayload.Value.GetRawText(), ApiClient.JsonOptions);
        return dto is null ? null : MapLegacy(dto);
    }

    public static DiagramScene MapLegacy(DiagramSceneDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        DiagramViewportDto viewport = dto.Scene ?? new DiagramViewportDto { Width = 1920, Height = 1080 };
        DiagramNode[] nodes = dto.Nodes?.Select(MapLegacyNode).ToArray() ?? Array.Empty<DiagramNode>();

        DiagramScene scene = new()
        {
            Width = viewport.Width > 0 ? viewport.Width : 1920,
            Height = viewport.Height > 0 ? viewport.Height : 1080,
            BackgroundStyle = MapBackgroundStyle(dto.BackgroundStyle ?? dto.BackgroundStyleSnake),
            Nodes = nodes,
            Edges = MapLegacyEdges(dto.Edges),
            Panels = dto.Panels?.Select(MapLegacyPanel).ToArray() ?? Array.Empty<DiagramPanel>(),
            Annotations = dto.Annotations?.Select(MapLegacyAnnotation).ToArray() ?? Array.Empty<DiagramAnnotation>()
        };

        return DiagramSceneNormalizer.Normalize(scene, "legacy-diagram-scene");
    }

    private static DiagramNode MapNode(AnalysisSymbol symbol, double originX, double originY)
    {
        double width = ResolveSize(symbol.Bbox.Width, symbol.Bbox.XMax - symbol.Bbox.XMin, 96d);
        double height = ResolveSize(symbol.Bbox.Height, symbol.Bbox.YMax - symbol.Bbox.YMin, 96d);
        string?[] mappingCandidates = GetSymbolMappingCandidates(symbol).ToArray();
        bool hasAlias = DiagramSymbolAliasMapper.TryResolve(mappingCandidates, out DiagramSymbolAliasResolution alias);
        bool isOtherSymbol = DiagramSymbolVisibilityPolicy.IsOtherSymbol(mappingCandidates);

        return new DiagramNode
        {
            Id = symbol.Id,
            Type = hasAlias ? alias.NodeType : ResolveNodeType(symbol),
            TemplateKey = hasAlias ? alias.TemplateKey : ResolveTemplateKey(symbol),
            SymbolAssetKey = hasAlias ? alias.SymbolAssetKey : string.Empty,
            X = symbol.Bbox.XMin - originX,
            Y = symbol.Bbox.YMin - originY,
            Width = width,
            Height = height,
            Rotation = symbol.Rotation ?? 0d,
            ZIndex = ResolveNodeZIndex(symbol),
            Label = FirstNotEmpty(symbol.Tag, symbol.ClassFinal, symbol.ClassText, symbol.Id) ?? symbol.Id,
            Value = symbol.ClassText,
            Unit = string.Empty,
            State = NormalizeState(symbol.State),
            StateColor = ResolveStateColor(symbol),
            AlarmState = ResolveAlarmState(symbol.State),
            FillLevel = ResolveFillLevel(symbol),
            IsVisible = !isOtherSymbol,
            Style = BuildNodeStyle(symbol),
            LabelStyle = new DiagramTextStyle
            {
                Color = "#E8F6FF",
                FontWeight = "SemiBold",
                FontSize = 12d
            }
        };
    }

    private static DiagramEdge MapEdge(AnalysisEdge edge, double originX, double originY)
    {
        return new DiagramEdge
        {
            Id = edge.Id,
            From = FirstNotEmpty(edge.FromNode, edge.A) ?? string.Empty,
            To = FirstNotEmpty(edge.ToNode, edge.B) ?? string.Empty,
            Segments = BuildSegments(edge.Polyline, originX, originY),
            StrokeWidth = 3d,
            Color = ResolveEdgeColor(edge),
            ZIndex = 5,
            RouteType = edge.LineKind,
            IsVisible = true
        };
    }

    private static DiagramAnnotation MapAnnotation(AnalysisText text, double originX, double originY)
    {
        double x = text.Bbox is not null
            ? text.Bbox.XMin - originX
            : (text.Center?.X ?? 0d) - originX;

        double y = text.Bbox is not null
            ? text.Bbox.YMin - originY
            : (text.Center?.Y ?? 0d) - originY;

        double width = text.Bbox is not null
            ? Math.Max(0d, text.Bbox.XMax - text.Bbox.XMin)
            : 0d;

        double height = text.Bbox is not null
            ? Math.Max(0d, text.Bbox.YMax - text.Bbox.YMin)
            : 0d;

        return new DiagramAnnotation
        {
            Id = text.Id,
            Text = text.Content,
            X = x,
            Y = y,
            Width = width,
            Height = height,
            ZIndex = 40,
            IsVisible = true,
            Style = new DiagramTextStyle
            {
                Color = ResolveTextColor(text),
                FontWeight = ResolveTextWeight(text),
                FontSize = 13d
            }
        };
    }

    private static DiagramNode MapLegacyNode(DiagramNodeDto dto)
    {
        string type = FirstNotEmpty(dto.Type, dto.TemplateKey, dto.TemplateKeySnake, dto.SymbolAssetKey, dto.SymbolAssetKeySnake) ?? "node";
        string templateKey = ResolveLegacyTemplateKey(dto, type);
        string symbolAssetKey = FirstNotEmpty(dto.SymbolAssetKey, dto.SymbolAssetKeySnake) ?? string.Empty;
        bool isOtherSymbol = DiagramSymbolVisibilityPolicy.IsOtherSymbol(type, templateKey, symbolAssetKey, dto.Label);

        return new DiagramNode
        {
            Id = dto.Id ?? string.Empty,
            Type = type,
            TemplateKey = templateKey,
            SymbolAssetKey = symbolAssetKey,
            X = dto.X,
            Y = dto.Y,
            Width = dto.Width > 0 ? dto.Width : 96,
            Height = dto.Height > 0 ? dto.Height : 96,
            Rotation = dto.Rotation,
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake, 20),
            Label = FirstNotEmpty(dto.Label, dto.Id, type) ?? string.Empty,
            Value = dto.Value ?? string.Empty,
            Unit = dto.Unit ?? string.Empty,
            State = dto.State ?? string.Empty,
            StateColor = FirstNotEmpty(dto.StateColor, dto.StateColorSnake) ?? string.Empty,
            AlarmState = FirstNotEmpty(dto.AlarmState, dto.AlarmStateSnake) ?? string.Empty,
            FillLevel = NormalizeRatio(dto.FillLevel ?? dto.FillLevelSnake),
            IsVisible = IsVisible(dto.Visibility) && !isOtherSymbol,
            Style = MapStyle(dto.Style),
            LabelStyle = MapTextStyle(
                dto.LabelStyle ?? dto.LabelStyleSnake,
                defaultColor: "#E8F6FF",
                defaultFontWeight: "SemiBold",
                defaultFontSize: 12d)
        };
    }

    private static DiagramEdge MapLegacyEdge(DiagramEdgeDto dto)
    {
        return new DiagramEdge
        {
            Id = dto.Id ?? string.Empty,
            From = dto.From ?? string.Empty,
            To = dto.To ?? string.Empty,
            Segments = MapLegacySegments(dto),
            StrokeWidth = dto.StrokeWidth ?? dto.StrokeWidthSnake ?? 3d,
            Color = dto.Color ?? "#36D6FF",
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake, 5),
            RouteType = FirstNotEmpty(dto.RouteType, dto.RouteTypeSnake) ?? string.Empty,
            IsVisible = IsVisible(dto.Visibility)
        };
    }

    private static DiagramPanel MapLegacyPanel(DiagramPanelDto dto)
    {
        return new DiagramPanel
        {
            Id = dto.Id ?? string.Empty,
            Title = FirstNotEmpty(dto.Title, dto.Label, dto.Id) ?? string.Empty,
            Value = dto.Value ?? string.Empty,
            Unit = dto.Unit ?? string.Empty,
            PanelStyle = FirstNotEmpty(dto.PanelStyle, dto.PanelStyleSnake) ?? "metric",
            State = dto.State ?? string.Empty,
            StateColor = FirstNotEmpty(dto.StateColor, dto.StateColorSnake) ?? string.Empty,
            AlarmState = FirstNotEmpty(dto.AlarmState, dto.AlarmStateSnake) ?? string.Empty,
            X = dto.X,
            Y = dto.Y,
            Width = dto.Width > 0 ? dto.Width : 180,
            Height = dto.Height > 0 ? dto.Height : 96,
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake, 0),
            IsVisible = IsVisible(dto.Visibility),
            Style = MapStyle(dto.Style),
            LabelStyle = MapTextStyle(
                dto.LabelStyle ?? dto.LabelStyleSnake,
                defaultColor: "#E8F6FF",
                defaultFontWeight: "SemiBold",
                defaultFontSize: 12d)
        };
    }

    private static DiagramAnnotation MapLegacyAnnotation(DiagramAnnotationDto dto)
    {
        return new DiagramAnnotation
        {
            Id = dto.Id ?? string.Empty,
            Text = dto.Text ?? string.Empty,
            X = dto.X,
            Y = dto.Y,
            Width = dto.Width,
            Height = dto.Height,
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake, 0),
            IsVisible = IsVisible(dto.Visibility),
            Style = MapTextStyle(dto.Style, defaultFontSize: 12d)
        };
    }

    private static IReadOnlyList<DiagramEdge> MapLegacyEdges(IReadOnlyList<DiagramEdgeDto>? dtos)
    {
        if (dtos is null || dtos.Count == 0)
        {
            return Array.Empty<DiagramEdge>();
        }

        return dtos.Select(MapLegacyEdge).ToArray();
    }

    private static DiagramStyle BuildNodeStyle(AnalysisSymbol symbol)
    {
        return new DiagramStyle
        {
            Fill = "#17324D",
            Background = "#17324D",
            Stroke = ResolveStrokeColor(symbol),
            Foreground = "#E8F6FF",
            BorderBrush = ResolveStrokeColor(symbol),
            StrokeWidth = 2.5d,
            BorderThickness = 1.5d
        };
    }

    private static IReadOnlyList<DiagramSegment> BuildSegments(
        IReadOnlyList<IReadOnlyList<double>> polyline,
        double originX,
        double originY)
    {
        if (polyline.Count < 2)
        {
            return Array.Empty<DiagramSegment>();
        }

        List<DiagramSegment> segments = [];

        for (int index = 1; index < polyline.Count; index++)
        {
            IReadOnlyList<double> start = polyline[index - 1];
            IReadOnlyList<double> end = polyline[index];

            if (start.Count < 2 || end.Count < 2)
            {
                continue;
            }

            segments.Add(new DiagramSegment
            {
                X1 = start[0] - originX,
                Y1 = start[1] - originY,
                X2 = end[0] - originX,
                Y2 = end[1] - originY
            });
        }

        return segments;
    }

    private static IReadOnlyList<DiagramSegment> MapLegacySegments(DiagramEdgeDto dto)
    {
        IReadOnlyList<DiagramPipeSegmentDto>? pipeSegments = dto.PipeSegments ?? dto.PipeSegmentsSnake;
        if (pipeSegments is { Count: > 0 })
        {
            return pipeSegments.Select(segment => new DiagramSegment
            {
                X1 = segment.X1,
                Y1 = segment.Y1,
                X2 = segment.X2,
                Y2 = segment.Y2
            }).ToArray();
        }

        if (dto.Polyline is { Count: > 1 })
        {
            IReadOnlyList<IReadOnlyList<double>> polyline = dto.Polyline
                .Select(point => (IReadOnlyList<double>)(point ?? Array.Empty<double>()))
                .ToArray();

            return BuildSegments(polyline, 0d, 0d);
        }

        return Array.Empty<DiagramSegment>();
    }

    private static double ResolveSceneWidth(AnalysisDocument document, double originX)
    {
        double width = document.Metadata.DrawingExtents.Width;
        if (width > 0d)
        {
            return width;
        }

        double maxX = 0d;

        foreach (AnalysisSymbol symbol in document.Symbols)
        {
            maxX = Math.Max(maxX, symbol.Bbox.XMax - originX);
        }

        foreach (AnalysisEdge edge in document.Edges)
        {
            foreach (IReadOnlyList<double> point in edge.Polyline)
            {
                if (point.Count >= 2)
                {
                    maxX = Math.Max(maxX, point[0] - originX);
                }
            }
        }

        foreach (AnalysisText text in document.Texts)
        {
            if (text.Bbox is not null)
            {
                maxX = Math.Max(maxX, text.Bbox.XMax - originX);
            }
            else if (text.Center is not null)
            {
                maxX = Math.Max(maxX, text.Center.X - originX);
            }
        }

        return maxX > 0d ? maxX + 96d : 1920d;
    }

    private static double ResolveSceneHeight(AnalysisDocument document, double originY)
    {
        double height = document.Metadata.DrawingExtents.Height;
        if (height > 0d)
        {
            return height;
        }

        double maxY = 0d;

        foreach (AnalysisSymbol symbol in document.Symbols)
        {
            maxY = Math.Max(maxY, symbol.Bbox.YMax - originY);
        }

        foreach (AnalysisEdge edge in document.Edges)
        {
            foreach (IReadOnlyList<double> point in edge.Polyline)
            {
                if (point.Count >= 2)
                {
                    maxY = Math.Max(maxY, point[1] - originY);
                }
            }
        }

        foreach (AnalysisText text in document.Texts)
        {
            if (text.Bbox is not null)
            {
                maxY = Math.Max(maxY, text.Bbox.YMax - originY);
            }
            else if (text.Center is not null)
            {
                maxY = Math.Max(maxY, text.Center.Y - originY);
            }
        }

        return maxY > 0d ? maxY + 96d : 1080d;
    }

    private static string ResolveNodeType(AnalysisSymbol symbol)
    {
        return FirstNotEmpty(symbol.ClassFinal, symbol.ClassText, symbol.ClassImage, symbol.ClassHint, symbol.Category) ?? "symbol";
    }

    private static string ResolveTemplateKey(AnalysisSymbol symbol)
    {
        if (DiagramSymbolAliasMapper.TryResolve(GetSymbolMappingCandidates(symbol), out DiagramSymbolAliasResolution alias))
        {
            return alias.TemplateKey;
        }

        string key = $"{symbol.Category} {symbol.ClassFinal} {symbol.ClassText} {symbol.ClassHint} {symbol.ClassImage}".ToLowerInvariant();
        key = key.Replace("value", "valve", StringComparison.Ordinal);

        if (key.Contains("tank", StringComparison.Ordinal) || key.Contains("tk", StringComparison.Ordinal))
        {
            return "tank";
        }

        if (key.Contains("valve", StringComparison.Ordinal)
            || key.Contains(" xv", StringComparison.Ordinal)
            || key.Contains(" av", StringComparison.Ordinal)
            || key.StartsWith("av", StringComparison.Ordinal)
            || key.StartsWith("xv", StringComparison.Ordinal))
        {
            return "valve";
        }

        if (key.Contains("pump", StringComparison.Ordinal) || key.Contains(" p-", StringComparison.Ordinal))
        {
            return "pump";
        }

        return FirstNotEmpty(symbol.Category, symbol.ClassFinal, symbol.ClassHint) ?? "generic";
    }

    private static IEnumerable<string?> GetSymbolMappingCandidates(AnalysisSymbol symbol)
    {
        yield return symbol.ClassFinal;
        yield return symbol.ClassHint;
        yield return symbol.ClassImage;
        yield return symbol.ClassText;
        yield return symbol.Category;
        yield return symbol.Tag;
    }

    private static int ResolveNodeZIndex(AnalysisSymbol symbol)
    {
        return symbol.Layer.HasValue && symbol.Layer.Value > 0
            ? symbol.Layer.Value
            : 20;
    }

    private static string ResolveStateColor(AnalysisSymbol symbol)
    {
        if (string.Equals(symbol.State, "alarm", StringComparison.OrdinalIgnoreCase)
            || string.Equals(symbol.State, "critical", StringComparison.OrdinalIgnoreCase))
        {
            return "#FF5252";
        }

        if (string.Equals(symbol.State, "warning", StringComparison.OrdinalIgnoreCase))
        {
            return "#FFC857";
        }

        string templateKey = ResolveTemplateKey(symbol);
        if (templateKey.Contains("tank", StringComparison.Ordinal))
        {
            return "#2DD681";
        }

        if (templateKey.Contains("pump", StringComparison.Ordinal))
        {
            return "#FF6B5F";
        }

        return "#36D6FF";
    }

    private static string ResolveStrokeColor(AnalysisSymbol symbol)
    {
        string templateKey = ResolveTemplateKey(symbol);
        return templateKey switch
        {
            "tank" => "#A7D8F0",
            "pump" => "#8FD8F5",
            "valve" => "#B9E7F8",
            _ => "#9ACBE1"
        };
    }

    private static string ResolveAlarmState(string? state)
    {
        if (string.Equals(state, "alarm", StringComparison.OrdinalIgnoreCase)
            || string.Equals(state, "critical", StringComparison.OrdinalIgnoreCase))
        {
            return "alarm";
        }

        if (string.Equals(state, "warning", StringComparison.OrdinalIgnoreCase))
        {
            return "warning";
        }

        return string.Empty;
    }

    private static double ResolveFillLevel(AnalysisSymbol symbol)
    {
        return ResolveTemplateKey(symbol).Contains("tank", StringComparison.Ordinal)
            ? 0.45d
            : 0d;
    }

    private static string ResolveEdgeColor(AnalysisEdge edge)
    {
        if (string.Equals(edge.Fluid, "steam", StringComparison.OrdinalIgnoreCase))
        {
            return "#FFD98A";
        }

        if (string.Equals(edge.Fluid, "gas", StringComparison.OrdinalIgnoreCase))
        {
            return "#FFA94D";
        }

        return "#36D6FF";
    }

    private static string ResolveTextColor(AnalysisText text)
    {
        return string.Equals(text.TagType, "warning", StringComparison.OrdinalIgnoreCase)
            ? "#FFD98A"
            : "#D7ECF6";
    }

    private static string ResolveTextWeight(AnalysisText text)
    {
        return string.IsNullOrWhiteSpace(text.TagType) ? "Normal" : "SemiBold";
    }

    private static string NormalizeState(string? value)
    {
        return string.IsNullOrWhiteSpace(value) ? "normal" : value;
    }

    private static double ResolveSize(double primary, double fallback, double defaultValue)
    {
        if (primary > 0d)
        {
            return primary;
        }

        if (fallback > 0d)
        {
            return fallback;
        }

        return defaultValue;
    }

    private static DiagramStyle MapBackgroundStyle(DiagramStyleDto? dto)
    {
        DiagramStyle style = MapStyle(dto);
        if (!string.IsNullOrWhiteSpace(style.Background))
        {
            return style;
        }

        return new DiagramStyle
        {
            Fill = style.Fill,
            Background = "#10263B",
            Stroke = style.Stroke,
            Foreground = style.Foreground,
            BorderBrush = style.BorderBrush,
            StrokeWidth = style.StrokeWidth,
            BorderThickness = style.BorderThickness,
            FontFamily = style.FontFamily,
            FontWeight = style.FontWeight,
            FontSize = style.FontSize,
            Padding = style.Padding
        };
    }

    private static DiagramStyle MapStyle(DiagramStyleDto? dto)
    {
        if (dto is null)
        {
            return DiagramStyle.Empty;
        }

        return new DiagramStyle
        {
            Fill = dto.Fill ?? string.Empty,
            Background = dto.Background ?? string.Empty,
            Stroke = dto.Stroke ?? string.Empty,
            Foreground = dto.Foreground ?? string.Empty,
            BorderBrush = FirstNotEmpty(dto.BorderBrush, dto.BorderBrushSnake) ?? string.Empty,
            StrokeWidth = dto.StrokeWidth ?? dto.StrokeWidthSnake ?? 1d,
            BorderThickness = dto.BorderThickness ?? dto.BorderThicknessSnake ?? 1d,
            FontFamily = FirstNotEmpty(dto.FontFamily, dto.FontFamilySnake) ?? string.Empty,
            FontWeight = FirstNotEmpty(dto.FontWeight, dto.FontWeightSnake) ?? string.Empty,
            FontSize = dto.FontSize ?? dto.FontSizeSnake ?? 12d,
            Padding = dto.Padding ?? 8d
        };
    }

    private static DiagramTextStyle MapTextStyle(
        DiagramTextStyleDto? dto,
        string defaultColor = "",
        string defaultFontWeight = "",
        double defaultFontSize = 12d)
    {
        if (dto is null)
        {
            return new DiagramTextStyle
            {
                Color = defaultColor,
                FontWeight = defaultFontWeight,
                FontSize = defaultFontSize
            };
        }

        return new DiagramTextStyle
        {
            Color = dto.Color ?? defaultColor,
            FontFamily = FirstNotEmpty(dto.FontFamily, dto.FontFamilySnake) ?? string.Empty,
            FontWeight = FirstNotEmpty(dto.FontWeight, dto.FontWeightSnake) ?? defaultFontWeight,
            FontSize = dto.FontSize ?? dto.FontSizeSnake ?? defaultFontSize,
            Alignment = dto.Alignment ?? string.Empty
        };
    }

    private static JsonElement? FindPayload(params object?[] candidates)
    {
        foreach (object? candidate in candidates)
        {
            JsonElement? element = candidate switch
            {
                JsonElement jsonElement => jsonElement,
                Dictionary<string, JsonElement> extra => FindElement(extra, "data", "result", "drawing", "analysis"),
                _ => null
            };

            if (element.HasValue && element.Value.ValueKind == JsonValueKind.Object)
            {
                return Unwrap(element.Value);
            }
        }

        return null;
    }

    private static JsonElement? TryFindScenePayload(JsonElement element, int depth = 0)
    {
        if (depth > 4 || element.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        if (LooksLikeDirectDiagramScene(element))
        {
            return element;
        }

        foreach (string propertyName in new[] { "data", "result", "drawing", "analysis" })
        {
            JsonElement? nested = FindElement(element, propertyName);
            if (nested is { ValueKind: JsonValueKind.Object })
            {
                JsonElement? scenePayload = TryFindScenePayload(nested.Value, depth + 1);
                if (scenePayload is not null)
                {
                    return scenePayload;
                }
            }
        }

        return null;
    }

    private static JsonElement Unwrap(JsonElement element)
    {
        for (int index = 0; index < 4 && element.ValueKind == JsonValueKind.Object; index++)
        {
            JsonElement? nested = FindElement(element, "result", "data", "analysis", "drawing");
            if (nested is null || nested.Value.ValueKind != JsonValueKind.Object)
            {
                break;
            }

            element = nested.Value;
        }

        return element;
    }

    private static JsonElement? FindElement(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        if (extra is null)
        {
            return null;
        }

        foreach (string name in names)
        {
            foreach ((string key, JsonElement value) in extra)
            {
                if (string.Equals(key, name, StringComparison.OrdinalIgnoreCase))
                {
                    return value;
                }
            }
        }

        return null;
    }

    private static JsonElement? FindElement(JsonElement element, params string[] names)
    {
        foreach (string name in names)
        {
            foreach (JsonProperty property in element.EnumerateObject())
            {
                if (string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase))
                {
                    return property.Value;
                }
            }
        }

        return null;
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static bool LooksLikeDirectDiagramScene(JsonElement root)
    {
        // AI graph 응답(시연용 graph4/5.json 포함)도 'scene' 키를 갖기 때문에 hasScene 만으로
        // legacy 로 단정하면 DiagramSceneDto 역직렬화에서 nodes[*].x 가 전부 0 으로 떨어져
        // 심볼이 좌상단에 겹쳐 안 보이는 것처럼 된다. AI graph 시그너처가 보이면 양보한다.
        if (LooksLikeAiGraphPayload(root))
        {
            return false;
        }

        JsonElement? scene = FindElement(root, "scene");
        bool hasScene = scene is { ValueKind: JsonValueKind.Object };
        bool hasNodes = LooksLikeDiagramNodeArray(FindElement(root, "nodes"));
        bool hasEdges = LooksLikeDiagramEdgeArray(FindElement(root, "edges"));
        bool hasPanels = FindElement(root, "panels") is { ValueKind: JsonValueKind.Array };
        bool hasAnnotations = FindElement(root, "annotations") is { ValueKind: JsonValueKind.Array };

        return hasScene || hasNodes || hasEdges || hasPanels || hasAnnotations;
    }

    private static bool LooksLikeAiGraphPayload(JsonElement root)
    {
        if (FindElement(root, "image_size_px") is not { ValueKind: JsonValueKind.Array })
        {
            return false;
        }

        JsonElement? nodes = FindElement(root, "nodes");
        if (nodes is { ValueKind: JsonValueKind.Array } && ArrayItemHasNonNullProperty(nodes.Value, "bbox_px"))
        {
            return true;
        }

        JsonElement? edges = FindElement(root, "edges");
        return edges is { ValueKind: JsonValueKind.Array }
            && ArrayItemHasNonNullProperty(edges.Value, "polyline_px");
    }

    private static bool ArrayItemHasNonNullProperty(JsonElement array, string propertyName)
    {
        foreach (JsonElement item in array.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object)
            {
                continue;
            }

            JsonElement? property = FindElement(item, propertyName);
            if (property is not null && property.Value.ValueKind != JsonValueKind.Null)
            {
                return true;
            }
        }

        return false;
    }

    private static string ResolveLegacyTemplateKey(DiagramNodeDto dto, string type)
    {
        string? templateKey = FirstNotEmpty(dto.TemplateKey, dto.TemplateKeySnake);
        if (!string.IsNullOrWhiteSpace(templateKey))
        {
            return templateKey;
        }

        string normalizedType = NormalizeLegacyKey(type);
        return string.IsNullOrWhiteSpace(normalizedType) ? "generic" : normalizedType;
    }

    private static string NormalizeLegacyKey(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        StringBuilder builder = new();
        bool previousWasSeparator = false;

        foreach (char character in value.Trim())
        {
            if (char.IsLetterOrDigit(character))
            {
                builder.Append(char.ToLowerInvariant(character));
                previousWasSeparator = false;
                continue;
            }

            if (!previousWasSeparator)
            {
                builder.Append('-');
                previousWasSeparator = true;
            }
        }

        return builder.ToString().Trim('-');
    }

    private static int ResolveZIndex(int value, int? fallback, int defaultValue)
    {
        return value != 0 ? value : fallback ?? defaultValue;
    }

    private static bool IsVisible(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return true;
        }

        return !value.Equals("hidden", StringComparison.OrdinalIgnoreCase)
            && !value.Equals("collapsed", StringComparison.OrdinalIgnoreCase)
            && !value.Equals("false", StringComparison.OrdinalIgnoreCase);
    }

    private static double NormalizeRatio(double? value)
    {
        if (!value.HasValue)
        {
            return 0d;
        }

        double normalized = value.Value > 1d ? value.Value / 100d : value.Value;
        return Math.Clamp(normalized, 0d, 1d);
    }

    private static bool LooksLikeDiagramNodeArray(JsonElement? element)
    {
        if (element is not { ValueKind: JsonValueKind.Array })
        {
            return false;
        }

        foreach (JsonElement item in element.Value.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object)
            {
                continue;
            }

            if (HasAnyProperty(
                item,
                "x",
                "y",
                "width",
                "height",
                "templateKey",
                "template_key",
                "symbolAssetKey",
                "symbol_asset_key"))
            {
                return true;
            }
        }

        return false;
    }

    private static bool LooksLikeDiagramEdgeArray(JsonElement? element)
    {
        if (element is not { ValueKind: JsonValueKind.Array })
        {
            return false;
        }

        foreach (JsonElement item in element.Value.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object)
            {
                continue;
            }

            if (HasAnyProperty(
                item,
                "from",
                "to",
                "pipeSegments",
                "pipe_segments",
                "strokeWidth",
                "stroke_width",
                "routeType",
                "route_type"))
            {
                return true;
            }
        }

        return false;
    }

    private static bool HasAnyProperty(JsonElement element, params string[] names)
    {
        foreach (string name in names)
        {
            JsonElement? property = FindElement(element, name);
            if (property is not null && property.Value.ValueKind != JsonValueKind.Null)
            {
                return true;
            }
        }

        return false;
    }
}
