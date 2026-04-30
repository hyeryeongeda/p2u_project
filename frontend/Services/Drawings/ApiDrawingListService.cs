using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Services.Analysis;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Drawings;

public sealed class ApiDrawingListService : IDrawingListService
{
    private readonly AnalysisApiService _analysisApiService;

    public ApiDrawingListService(AnalysisApiService analysisApiService)
    {
        _analysisApiService = analysisApiService ?? throw new ArgumentNullException(nameof(analysisApiService));
    }

    public async Task<IReadOnlyList<DrawingListItem>> GetDrawingsAsync(CancellationToken cancellationToken)
    {
        IReadOnlyList<DrawingSummaryDto> summaries = await _analysisApiService.GetDrawingsAsync(cancellationToken);

        return summaries
            .Select(Map)
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray();
    }

    private static DrawingListItem Map(DrawingSummaryDto value)
    {
        string id = FirstNotEmpty(
            value.Id,
            value.DrawingId,
            value.DrawingIdSnake,
            FindString(value.Extra, "id", "drawingId", "drawing_id"))
            ?? string.Empty;

        string title = FirstNotEmpty(
            value.Title,
            value.Name,
            value.DrawingNo,
            value.DrawingNoSnake,
            value.FileName,
            value.FileNameSnake,
            FindString(value.Extra, "title", "name", "drawingNo", "drawing_no", "fileName", "file_name"),
            id)
            ?? id;

        DateTime createdAt = ParseDate(
            FirstNotEmpty(
                value.CreatedAt,
                value.CreatedAtSnake,
                FindString(value.Extra, "createdAt", "created_at")),
            DateTime.Now);

        DateTime modifiedAt = ParseDate(
            FirstNotEmpty(
                value.UpdatedAt,
                value.UpdatedAtSnake,
                value.ParsedAt,
                value.ParsedAtSnake,
                FindString(value.Extra, "updatedAt", "updated_at", "parsedAt", "parsed_at")),
            createdAt);

        string sourceFile = FirstNotEmpty(
            value.SourceFile,
            value.SourceFileSnake,
            FindString(value.Extra, "sourceFile", "source_file"))
            ?? string.Empty;

        string inputFormat = FirstNotEmpty(
            value.InputFormat,
            value.InputFormatSnake,
            FindString(value.Extra, "inputFormat", "input_format"))
            ?? string.Empty;

        return new DrawingListItem
        {
            Id = id,
            Title = title,
            CreatedAt = createdAt,
            ModifiedAt = modifiedAt,
            SceneFileName = string.Empty,
            SourceFile = sourceFile,
            FileName = FirstNotEmpty(
                value.FileName,
                value.FileNameSnake,
                Path.GetFileName(sourceFile),
                title) ?? title,
            InputFormat = inputFormat,
            Status = FirstNotEmpty(value.Status, FindString(value.Extra, "status")) ?? string.Empty,
            PipelineRoute = FirstNotEmpty(
                value.PipelineRoute,
                value.PipelineRouteSnake,
                FindString(value.Extra, "pipelineRoute", "pipeline_route")) ?? string.Empty,
            FileSizeBytes = value.SizeBytes
                ?? value.SizeBytesSnake
                ?? FindLong(value.Extra, "sizeBytes", "size_bytes")
                ?? 0
        };
    }

    private static DateTime ParseDate(string? value, DateTime fallback)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return fallback;
        }

        if (DateTimeOffset.TryParse(
            value,
            CultureInfo.InvariantCulture,
            DateTimeStyles.AssumeUniversal,
            out DateTimeOffset offset))
        {
            return offset.LocalDateTime;
        }

        return DateTime.TryParse(
            value,
            CultureInfo.InvariantCulture,
            DateTimeStyles.AssumeLocal,
            out DateTime dateTime)
            ? dateTime
            : fallback;
    }

    private static string? FindString(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
        return value is null ? null : ToDisplayValue(value.Value);
    }

    private static long? FindLong(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
        if (value is null)
        {
            return null;
        }

        if (value.Value.ValueKind == JsonValueKind.Number && value.Value.TryGetInt64(out long number))
        {
            return number;
        }

        if (value.Value.ValueKind == JsonValueKind.String
            && long.TryParse(value.Value.GetString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out number))
        {
            return number;
        }

        return null;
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

    private static string? ToDisplayValue(JsonElement value)
    {
        return value.ValueKind switch
        {
            JsonValueKind.String => value.GetString(),
            JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False => value.ToString(),
            _ => null
        };
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value))?.Trim();
    }
}
