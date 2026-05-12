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

    public async Task<IReadOnlyList<DrawingListItem>> GetDrawingsAsync(DrawingScope scope, CancellationToken cancellationToken)
    {
        string backendScope = ToBackendScope(scope);
        IReadOnlyList<DrawingSummaryDto> summaries = await _analysisApiService.GetDrawingsAsync(backendScope, cancellationToken);

        return summaries
            .Select(value => Map(value, scope, backendScope))
            .Where(item => !string.IsNullOrWhiteSpace(item.Id))
            .ToArray();
    }

    public Task DeleteDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        return _analysisApiService.DeleteDrawingAsync(drawingId, cancellationToken);
    }

    private static DrawingListItem Map(DrawingSummaryDto value, DrawingScope requestedScope, string backendScope)
    {
        string? rawId = FirstNotEmpty(value.Id, FindString(value.Extra, "id"));
        string? rawUuid = FirstNotEmpty(value.Uuid, FindString(value.Extra, "uuid"));
        string? rawDrawingId = FirstNotEmpty(value.DrawingId, FindString(value.Extra, "drawingId"));
        string? rawDrawingIdSnake = FirstNotEmpty(value.DrawingIdSnake, FindString(value.Extra, "drawing_id"));
        string? rawDrawingNo = FirstNotEmpty(value.DrawingNo, value.DrawingNoSnake, FindString(value.Extra, "drawingNo", "drawing_no"));
        string? rawOriginalFilename = FirstNotEmpty(value.OriginalFilename, value.OriginalFilenameSnake, FindString(value.Extra, "originalFilename", "original_filename"));
        string? rawTitle = FirstNotEmpty(value.Title, value.Name, FindString(value.Extra, "title", "name"));
        string? rawStatus = FirstNotEmpty(value.Status, FindString(value.Extra, "status"));

        string id = FirstGuid(rawDrawingIdSnake, rawDrawingId, rawUuid, rawId)
            ?? FirstNotEmpty(rawDrawingIdSnake, rawDrawingId, rawUuid, rawId)
            ?? string.Empty;

        string title = FirstNotEmpty(
            rawTitle,
            Path.GetFileNameWithoutExtension(rawOriginalFilename ?? string.Empty),
            rawOriginalFilename,
            value.FileName,
            value.FileNameSnake,
            FindString(value.Extra, "title", "name", "originalFilename", "original_filename", "fileName", "file_name"),
            rawDrawingNo,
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

        string ownerName = FirstNotEmpty(
            value.OwnerName,
            value.OwnerNameSnake,
            value.AuthorName,
            value.AuthorNameSnake,
            value.CreatedByName,
            value.CreatedByNameSnake,
            FindString(value.Extra, "ownerName", "owner_name", "authorName", "author_name", "createdByName", "created_by_name"))
            ?? string.Empty;

        string ownerId = FirstNotEmpty(
            value.UserId,
            value.UserIdSnake,
            FindString(value.Extra, "userId", "user_id", "ownerId", "owner_id", "createdBy", "created_by"))
            ?? string.Empty;

        string departmentName = FirstNotEmpty(
            value.DepartmentName,
            value.DepartmentNameSnake,
            FindString(value.Extra, "departmentName", "department_name", "department"))
            ?? string.Empty;

        DrawingScope scope = ParseScope(FindScopeValue(value)) ?? requestedScope;

        DrawingListItem item = new()
        {
            Id = id,
            Title = title,
            CreatedAt = createdAt,
            ModifiedAt = modifiedAt,
            SceneFileName = string.Empty,
            SourceFile = sourceFile,
            FileName = FirstNotEmpty(
                rawOriginalFilename,
                value.FileName,
                value.FileNameSnake,
                Path.GetFileName(sourceFile),
                title) ?? title,
            InputFormat = inputFormat,
            Status = DrawingStatusMapper.NormalizeStatusValue(
                rawStatus),
            OwnerId = ownerId,
            OwnerName = ownerName,
            DepartmentName = departmentName,
            Scope = scope,
            PipelineRoute = FirstNotEmpty(
                value.PipelineRoute,
                value.PipelineRouteSnake,
                FindString(value.Extra, "pipelineRoute", "pipeline_route")) ?? string.Empty,
            Progress = Math.Clamp(
                value.Progress
                    ?? value.ProgressPercentSnake
                    ?? FindInt(value.Extra, "progress", "percent", "percentage", "progressPercent", "progress_percent")
                    ?? 0,
                0,
                100),
            FileSizeBytes = value.SizeBytes
                ?? value.SizeBytesSnake
                ?? FindLong(value.Extra, "sizeBytes", "size_bytes")
                ?? 0
        };

        RenderDiagnosticsLogger.LogDrawingListItemTrace(
            apiMode: "real-api",
            scope: backendScope,
            sourceServiceType: typeof(ApiDrawingListService).FullName ?? nameof(ApiDrawingListService),
            rawId: rawId,
            rawUuid: rawUuid,
            rawDrawingIdSnake: rawDrawingIdSnake,
            rawDrawingId: rawDrawingId,
            rawDrawingNo: rawDrawingNo,
            rawTitleOrName: FirstNotEmpty(rawTitle, rawOriginalFilename),
            rawStatus: rawStatus,
            rawUserId: ownerId,
            mappedId: item.Id,
            mappedTitle: item.Title,
            mappedStatus: item.Status,
            isVisibleCandidate: !string.IsNullOrWhiteSpace(item.Id));

        return item;
    }

    private static string ToBackendScope(DrawingScope scope)
    {
        return scope == DrawingScope.Department ? "visible" : "mine";
    }

    private static string? FindScopeValue(DrawingSummaryDto value)
    {
        return FirstNotEmpty(
            value.Scope,
            FindString(value.Extra, "scope", "drawingScope", "drawing_scope", "visibility"));
    }

    private static DrawingScope? ParseScope(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        string normalized = value.Trim();
        return normalized.Equals("department", StringComparison.OrdinalIgnoreCase)
            || normalized.Equals("dept", StringComparison.OrdinalIgnoreCase)
            || normalized.Equals("team", StringComparison.OrdinalIgnoreCase)
            || normalized.Equals("visible", StringComparison.OrdinalIgnoreCase)
            || normalized.Equals("shared", StringComparison.OrdinalIgnoreCase)
            || normalized.Equals("부서", StringComparison.OrdinalIgnoreCase)
            ? DrawingScope.Department
            : DrawingScope.Mine;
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

    private static int? FindInt(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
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

    private static string? FirstGuid(params string?[] values)
    {
        foreach (string? value in values)
        {
            string? normalized = FirstNotEmpty(value);
            if (normalized is not null && Guid.TryParse(normalized, out _))
            {
                return normalized;
            }
        }

        return null;
    }
}
