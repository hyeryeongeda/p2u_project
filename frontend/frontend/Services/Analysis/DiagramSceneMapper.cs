using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;
using frontend.Services.Api;

namespace frontend.Services.Analysis;

internal static class DiagramSceneMapper
{
    public static DiagramScene? TryMap(DrawingResultResponseDto response)
    {
        ArgumentNullException.ThrowIfNull(response);

        DiagramSceneDto? dto = CreateSceneDto(response);
        return dto is null ? null : Map(dto);
    }

    public static DiagramScene Map(DiagramSceneDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        DiagramViewportDto viewport = dto.Scene ?? new DiagramViewportDto { Width = 1920, Height = 1080 };

        return new DiagramScene
        {
            Width = viewport.Width > 0 ? viewport.Width : 1920,
            Height = viewport.Height > 0 ? viewport.Height : 1080,
            BackgroundStyle = MapStyle(dto.BackgroundStyle ?? dto.BackgroundStyleSnake),
            Nodes = dto.Nodes?.Select(MapNode).ToArray() ?? Array.Empty<DiagramNode>(),
            Edges = dto.Edges?.Select(MapEdge).ToArray() ?? Array.Empty<DiagramEdge>(),
            Panels = dto.Panels?.Select(MapPanel).ToArray() ?? Array.Empty<DiagramPanel>(),
            Annotations = dto.Annotations?.Select(MapAnnotation).ToArray() ?? Array.Empty<DiagramAnnotation>()
        };
    }

    private static DiagramSceneDto? CreateSceneDto(DrawingResultResponseDto response)
    {
        bool hasDirectScene =
            response.Scene is not null
            || response.Nodes is { Count: > 0 }
            || response.Edges is { Count: > 0 }
            || response.Panels is { Count: > 0 }
            || response.Annotations is { Count: > 0 };

        if (hasDirectScene)
        {
            return new DiagramSceneDto
            {
                Scene = response.Scene,
                Nodes = response.Nodes,
                Edges = response.Edges,
                Panels = response.Panels,
                Annotations = response.Annotations,
                BackgroundStyle = response.BackgroundStyle,
                BackgroundStyleSnake = response.BackgroundStyleSnake
            };
        }

        JsonElement? payload = FindPayload(response.Result, response.Data, response.Drawing, response.Extra);
        if (payload is null || payload.Value.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        bool hasScenePayload =
            FindElement(payload.Value, "scene") is not null
            || FindElement(payload.Value, "nodes") is not null
            || FindElement(payload.Value, "edges") is not null
            || FindElement(payload.Value, "panels") is not null;

        if (!hasScenePayload)
        {
            return null;
        }

        return JsonSerializer.Deserialize<DiagramSceneDto>(payload.Value.GetRawText(), ApiClient.JsonOptions);
    }

    private static DiagramNode MapNode(DiagramNodeDto dto)
    {
        return new DiagramNode
        {
            Id = dto.Id ?? string.Empty,
            Type = FirstNotEmpty(dto.Type, dto.TemplateKey, dto.TemplateKeySnake, dto.SymbolAssetKey, dto.SymbolAssetKeySnake) ?? "node",
            TemplateKey = FirstNotEmpty(dto.TemplateKey, dto.TemplateKeySnake, dto.Type) ?? "generic",
            SymbolAssetKey = FirstNotEmpty(dto.SymbolAssetKey, dto.SymbolAssetKeySnake) ?? string.Empty,
            X = dto.X,
            Y = dto.Y,
            Width = dto.Width > 0 ? dto.Width : 96,
            Height = dto.Height > 0 ? dto.Height : 96,
            Rotation = dto.Rotation,
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake),
            Label = FirstNotEmpty(dto.Label, dto.Id) ?? string.Empty,
            Value = dto.Value ?? string.Empty,
            Unit = dto.Unit ?? string.Empty,
            State = dto.State ?? string.Empty,
            StateColor = FirstNotEmpty(dto.StateColor, dto.StateColorSnake) ?? string.Empty,
            AlarmState = FirstNotEmpty(dto.AlarmState, dto.AlarmStateSnake) ?? string.Empty,
            FillLevel = NormalizeRatio(dto.FillLevel ?? dto.FillLevelSnake),
            IsVisible = IsVisible(dto.Visibility),
            Style = MapStyle(dto.Style),
            LabelStyle = MapTextStyle(dto.LabelStyle ?? dto.LabelStyleSnake)
        };
    }

    private static DiagramEdge MapEdge(DiagramEdgeDto dto)
    {
        IReadOnlyList<DiagramSegment> segments =
            (dto.PipeSegments ?? dto.PipeSegmentsSnake)?.Select(segment => new DiagramSegment
            {
                X1 = segment.X1,
                Y1 = segment.Y1,
                X2 = segment.X2,
                Y2 = segment.Y2
            }).ToArray()
            ?? Array.Empty<DiagramSegment>();

        return new DiagramEdge
        {
            Id = dto.Id ?? string.Empty,
            From = dto.From ?? string.Empty,
            To = dto.To ?? string.Empty,
            Segments = segments,
            StrokeWidth = dto.StrokeWidth ?? dto.StrokeWidthSnake ?? 3d,
            Color = dto.Color ?? "#36D6FF",
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake),
            RouteType = FirstNotEmpty(dto.RouteType, dto.RouteTypeSnake) ?? string.Empty,
            IsVisible = IsVisible(dto.Visibility)
        };
    }

    private static DiagramPanel MapPanel(DiagramPanelDto dto)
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
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake),
            IsVisible = IsVisible(dto.Visibility),
            Style = MapStyle(dto.Style),
            LabelStyle = MapTextStyle(dto.LabelStyle ?? dto.LabelStyleSnake)
        };
    }

    private static DiagramAnnotation MapAnnotation(DiagramAnnotationDto dto)
    {
        return new DiagramAnnotation
        {
            Id = dto.Id ?? string.Empty,
            Text = dto.Text ?? string.Empty,
            X = dto.X,
            Y = dto.Y,
            ZIndex = ResolveZIndex(dto.ZIndex, dto.ZIndexSnake),
            IsVisible = IsVisible(dto.Visibility),
            Style = MapTextStyle(dto.Style)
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

    private static DiagramTextStyle MapTextStyle(DiagramTextStyleDto? dto)
    {
        if (dto is null)
        {
            return DiagramTextStyle.Empty;
        }

        return new DiagramTextStyle
        {
            Color = dto.Color ?? string.Empty,
            FontFamily = FirstNotEmpty(dto.FontFamily, dto.FontFamilySnake) ?? string.Empty,
            FontWeight = FirstNotEmpty(dto.FontWeight, dto.FontWeightSnake) ?? string.Empty,
            FontSize = dto.FontSize ?? dto.FontSizeSnake ?? 12d,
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

    private static int ResolveZIndex(int value, int? fallback)
    {
        return value != 0 ? value : fallback ?? 0;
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
}
