using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Api;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

internal static class DrawingApiResultMapper
{
    // TODO: Confirm the exact backend response schema. These field names are conservative
    // guesses based on common P&ID result payloads and the API contract names
    // (summary/symbols/pipes/equipment/issues/confidence/position).
    public static string GetDrawingId(DrawingUploadResponseDto response)
    {
        string? drawingId = FirstNotEmpty(
            response.Id,
            response.DrawingId,
            response.DrawingIdSnake,
            FindString(response.Data, "id", "drawingId", "drawing_id"),
            FindString(response.Drawing, "id", "drawingId", "drawing_id"),
            FindString(response.Extra, "id", "drawingId", "drawing_id"));

        return !string.IsNullOrWhiteSpace(drawingId)
            ? drawingId
            : throw new InvalidOperationException(
                "Upload response did not contain drawing id. TODO: confirm upload response id field with backend.");
    }

    public static string GetStatus(DrawingStatusResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Data, response.Result, response.Extra);

        return FirstNotEmpty(
            response.Status,
            response.State,
            response.AnalysisStatus,
            response.AnalysisStatusSnake,
            FindString(payload, "status", "state", "analysisStatus", "analysis_status", "jobStatus", "job_status"))
            ?? "unknown";
    }

    public static int? GetProgress(DrawingStatusResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Data, response.Result, response.Extra);

        return response.Progress
            ?? FindInt(payload, "progress", "percent", "percentage", "progressPercent", "progress_percent");
    }

    public static string? GetStatusMessage(DrawingStatusResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Data, response.Result, response.Extra);

        return FirstNotEmpty(
            response.Message,
            response.Detail,
            response.Error,
            FindString(payload, "message", "detail", "error", "reason"));
    }

    public static AnalysisResult ToAnalysisResult(string drawingId, DrawingResultResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Result, response.Data, response.Drawing, response.Extra);
        DiagramScene? diagramScene = DiagramSceneMapper.TryMap(response);

        IReadOnlyList<AnalysisElement> symbols = FirstElementList(
            MapElements(response.Symbols),
            MapElements(response.DetectedSymbols),
            MapElements(response.DetectedSymbolsSnake),
            ReadElements(payload, "symbols", "detectedSymbols", "detected_symbols"));

        IReadOnlyList<AnalysisElement> pipes = FirstElementList(
            MapElements(response.Pipes),
            ReadElements(payload, "pipes", "lines", "connections"));

        IReadOnlyList<AnalysisElement> equipment = FirstElementList(
            MapElements(response.Equipment),
            ReadElements(payload, "equipment", "equipments", "devices"));

        IReadOnlyList<ReviewIssue> issues = FirstIssueList(
            MapIssues(response.Issues),
            MapIssues(response.ReviewIssues),
            MapIssues(response.ReviewIssuesSnake),
            ReadIssues(payload, "issues", "reviewIssues", "review_issues", "warnings"));

        double? confidence = response.Confidence
            ?? FindDouble(payload, "confidence", "score", "overallConfidence", "overall_confidence");

        string summary = FirstNotEmpty(
            response.Summary,
            FindString(payload, "summary", "description", "message"))
            ?? BuildFallbackSummary(symbols, pipes, equipment);

        IReadOnlyList<string> extractedObjects = FirstStringList(
            ReadStrings(payload, "extractedObjects", "extracted_objects", "objects"),
            ToDisplayStrings(symbols.Concat(equipment)));

        IReadOnlyList<string> connections = FirstStringList(
            ReadStrings(payload, "connections", "pipeConnections", "pipe_connections"),
            ToDisplayStrings(pipes));

        IReadOnlyList<string> reflectedElements = BuildReflectedElements(symbols, pipes, equipment, issues, confidence);

        return new AnalysisResult
        {
            DrawingId = drawingId,
            Summary = summary,
            DiagramScene = diagramScene,
            Symbols = symbols,
            Pipes = pipes,
            Equipment = equipment,
            ReviewIssues = issues,
            Confidence = confidence,
            ExtractedObjects = extractedObjects,
            Connections = connections,
            GeneratedDrawingSummary = summary,
            ReflectedElements = reflectedElements,
            VisualizationHint = diagramScene is null
                ? "API result loaded. TODO: bind backend-provided scene graph when schema is confirmed."
                : "Scene graph loaded. The renderer can draw nodes, pipes, panels, and labels automatically."
        };
    }

    public static IReadOnlyList<DrawingSummaryDto> ToDrawingSummaries(DrawingsListResponseDto response)
    {
        if (response.Drawings is { Count: > 0 })
        {
            return response.Drawings;
        }

        if (response.Items is { Count: > 0 })
        {
            return response.Items;
        }

        JsonElement? payload = FindPayload(response.Data, response.Extra);
        return ReadDrawingSummaries(payload, "drawings", "items", "data");
    }

    private static IReadOnlyList<AnalysisElement> MapElements(IReadOnlyList<DrawingElementDto>? values)
    {
        return values is { Count: > 0 }
            ? values.Select(MapElement).ToArray()
            : Array.Empty<AnalysisElement>();
    }

    private static AnalysisElement MapElement(DrawingElementDto value)
    {
        string name = FirstNotEmpty(value.Name, value.Label, value.Tag, value.Id, value.Type, value.Kind) ?? "unknown";
        string type = FirstNotEmpty(value.Type, value.Kind) ?? string.Empty;

        return new AnalysisElement
        {
            Id = value.Id ?? string.Empty,
            Name = name,
            Type = type,
            Confidence = value.Confidence ?? value.Score,
            Position = FirstNotEmpty(
                ToDisplayValue(value.Position),
                ToDisplayValue(value.BoundingBox),
                ToDisplayValue(value.BoundingBoxCamel),
                ToDisplayValue(value.BoundingBoxSnake),
                FindString(value.Extra, "position", "bbox", "boundingBox", "bounding_box")) ?? string.Empty
        };
    }

    private static IReadOnlyList<ReviewIssue> MapIssues(IReadOnlyList<DrawingIssueDto>? values)
    {
        return values is { Count: > 0 }
            ? values.Select(MapIssue).ToArray()
            : Array.Empty<ReviewIssue>();
    }

    private static ReviewIssue MapIssue(DrawingIssueDto value)
    {
        return new ReviewIssue
        {
            Id = value.Id ?? string.Empty,
            Title = FirstNotEmpty(value.Title, value.Message, value.Description) ?? "Review required",
            Severity = value.Severity ?? "Unknown",
            Description = FirstNotEmpty(value.Description, value.Message) ?? string.Empty,
            Confidence = value.Confidence,
            Position = FirstNotEmpty(
                ToDisplayValue(value.Position),
                ToDisplayValue(value.BoundingBox),
                FindString(value.Extra, "position", "bbox", "boundingBox", "bounding_box")) ?? string.Empty
        };
    }

    private static IReadOnlyList<AnalysisElement> ReadElements(JsonElement? payload, params string[] names)
    {
        JsonElement? element = FindElement(payload, names);

        if (element is null || element.Value.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<AnalysisElement>();
        }

        List<AnalysisElement> values = [];

        foreach (JsonElement item in element.Value.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.String)
            {
                string? name = item.GetString();
                if (!string.IsNullOrWhiteSpace(name))
                {
                    values.Add(new AnalysisElement { Name = name });
                }
            }
            else if (item.ValueKind == JsonValueKind.Object)
            {
                DrawingElementDto? dto = JsonSerializer.Deserialize<DrawingElementDto>(
                    item.GetRawText(),
                    ApiClient.JsonOptions);

                if (dto is not null)
                {
                    values.Add(MapElement(dto));
                }
            }
        }

        return values;
    }

    private static IReadOnlyList<ReviewIssue> ReadIssues(JsonElement? payload, params string[] names)
    {
        JsonElement? element = FindElement(payload, names);

        if (element is null || element.Value.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<ReviewIssue>();
        }

        List<ReviewIssue> values = [];

        foreach (JsonElement item in element.Value.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.String)
            {
                string? title = item.GetString();
                if (!string.IsNullOrWhiteSpace(title))
                {
                    values.Add(new ReviewIssue { Title = title, Severity = "Unknown" });
                }
            }
            else if (item.ValueKind == JsonValueKind.Object)
            {
                DrawingIssueDto? dto = JsonSerializer.Deserialize<DrawingIssueDto>(
                    item.GetRawText(),
                    ApiClient.JsonOptions);

                if (dto is not null)
                {
                    values.Add(MapIssue(dto));
                }
            }
        }

        return values;
    }

    private static IReadOnlyList<string> ReadStrings(JsonElement? payload, params string[] names)
    {
        JsonElement? element = FindElement(payload, names);

        if (element is null || element.Value.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<string>();
        }

        return element.Value.EnumerateArray()
            .Select(item => ToDisplayValue(item))
            .Where(value => !string.IsNullOrWhiteSpace(value))
            .Select(value => value!)
            .ToArray();
    }

    private static IReadOnlyList<DrawingSummaryDto> ReadDrawingSummaries(JsonElement? payload, params string[] names)
    {
        JsonElement? element = FindElement(payload, names);

        if (element is null || element.Value.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<DrawingSummaryDto>();
        }

        return element.Value.EnumerateArray()
            .Where(item => item.ValueKind == JsonValueKind.Object)
            .Select(item => JsonSerializer.Deserialize<DrawingSummaryDto>(item.GetRawText(), ApiClient.JsonOptions))
            .Where(item => item is not null)
            .Select(item => item!)
            .ToArray();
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

    private static JsonElement? FindElement(JsonElement? element, params string[] names)
    {
        if (element is null || element.Value.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        return FindElement(element.Value, names);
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

    private static string? FindString(JsonElement? element, params string[] names)
    {
        JsonElement? value = FindElement(element, names);
        return ToDisplayValue(value);
    }

    private static string? FindString(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
        return ToDisplayValue(value);
    }

    private static int? FindInt(JsonElement? element, params string[] names)
    {
        JsonElement? value = FindElement(element, names);

        if (value is null)
        {
            return null;
        }

        if (value.Value.ValueKind == JsonValueKind.Number && value.Value.TryGetInt32(out int number))
        {
            return number;
        }

        if (value.Value.ValueKind == JsonValueKind.String
            && int.TryParse(value.Value.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out number))
        {
            return number;
        }

        return null;
    }

    private static double? FindDouble(JsonElement? element, params string[] names)
    {
        JsonElement? value = FindElement(element, names);

        if (value is null)
        {
            return null;
        }

        if (value.Value.ValueKind == JsonValueKind.Number && value.Value.TryGetDouble(out double number))
        {
            return NormalizeConfidence(number);
        }

        if (value.Value.ValueKind == JsonValueKind.String
            && double.TryParse(value.Value.GetString(), NumberStyles.Float, CultureInfo.InvariantCulture, out number))
        {
            return NormalizeConfidence(number);
        }

        return null;
    }

    private static string? ToDisplayValue(JsonElement? value)
    {
        if (value is null)
        {
            return null;
        }

        return value.Value.ValueKind switch
        {
            JsonValueKind.String => value.Value.GetString(),
            JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False => value.Value.ToString(),
            JsonValueKind.Object or JsonValueKind.Array => value.Value.GetRawText(),
            _ => null
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static IReadOnlyList<AnalysisElement> FirstElementList(params IReadOnlyList<AnalysisElement>[] values)
    {
        return values.FirstOrDefault(value => value.Count > 0) ?? Array.Empty<AnalysisElement>();
    }

    private static IReadOnlyList<ReviewIssue> FirstIssueList(params IReadOnlyList<ReviewIssue>[] values)
    {
        return values.FirstOrDefault(value => value.Count > 0) ?? Array.Empty<ReviewIssue>();
    }

    private static IReadOnlyList<string> FirstStringList(params IReadOnlyList<string>[] values)
    {
        return values.FirstOrDefault(value => value.Count > 0) ?? Array.Empty<string>();
    }

    private static IReadOnlyList<string> ToDisplayStrings(IEnumerable<AnalysisElement> values)
    {
        return values
            .Select(value => value.ToString())
            .Where(value => !string.IsNullOrWhiteSpace(value))
            .ToArray();
    }

    private static IReadOnlyList<string> BuildReflectedElements(
        IReadOnlyList<AnalysisElement> symbols,
        IReadOnlyList<AnalysisElement> pipes,
        IReadOnlyList<AnalysisElement> equipment,
        IReadOnlyList<ReviewIssue> issues,
        double? confidence)
    {
        List<string> values =
        [
            $"symbols: {symbols.Count}",
            $"pipes: {pipes.Count}",
            $"equipment: {equipment.Count}",
            $"issues: {issues.Count}"
        ];

        if (confidence.HasValue)
        {
            values.Add($"confidence: {confidence.Value.ToString("P0", CultureInfo.InvariantCulture)}");
        }

        return values;
    }

    private static string BuildFallbackSummary(
        IReadOnlyList<AnalysisElement> symbols,
        IReadOnlyList<AnalysisElement> pipes,
        IReadOnlyList<AnalysisElement> equipment)
    {
        return $"Analysis completed. symbols={symbols.Count}, pipes={pipes.Count}, equipment={equipment.Count}.";
    }

    private static double NormalizeConfidence(double value)
    {
        return value > 1 ? value / 100d : value;
    }
}
