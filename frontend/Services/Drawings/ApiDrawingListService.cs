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
using frontend.State;

namespace frontend.Services.Drawings;

public sealed class ApiDrawingListService : IDrawingListService
{
    private readonly AnalysisApiService _analysisApiService;
    private readonly AppSession? _session;

    public ApiDrawingListService(AnalysisApiService analysisApiService, AppSession? session = null)
    {
        _analysisApiService = analysisApiService ?? throw new ArgumentNullException(nameof(analysisApiService));
        _session = session;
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

    public async Task<DrawingStatusSnapshot?> GetDrawingStatusAsync(string drawingId, CancellationToken cancellationToken)
    {
        if (string.IsNullOrWhiteSpace(drawingId) || !Guid.TryParse(drawingId, out _))
        {
            return null;
        }

        return await _analysisApiService.GetDrawingStatusAsync(drawingId.Trim(), cancellationToken);
    }

    public Task DeleteDrawingAsync(string drawingId, CancellationToken cancellationToken)
    {
        return _analysisApiService.DeleteDrawingAsync(drawingId, cancellationToken);
    }

    private DrawingListItem Map(DrawingSummaryDto value, DrawingScope requestedScope, string backendScope)
    {
        string? rawId = FirstNotEmpty(value.Id, FindString(value.Extra, "id"));
        string? rawUuid = FirstNotEmpty(value.Uuid, FindString(value.Extra, "uuid"));
        string? rawDrawingId = FirstNotEmpty(value.DrawingId, FindString(value.Extra, "drawingId"));
        string? rawDrawingIdSnake = FirstNotEmpty(value.DrawingIdSnake, FindString(value.Extra, "drawing_id"));
        string? rawDrawingNo = FirstNotEmpty(value.DrawingNo, value.DrawingNoSnake, FindString(value.Extra, "drawingNo", "drawing_no"));
        string? rawOriginalFilename = FirstNotEmpty(value.OriginalFilename, value.OriginalFilenameSnake, FindString(value.Extra, "originalFilename", "original_filename"));
        string? rawDrawingName = FirstNotEmpty(value.DrawingName, value.DrawingNameSnake, FindString(value.Extra, "drawingName", "drawing_name"));
        string? rawTitle = FirstNotEmpty(value.Title, value.Name, FindString(value.Extra, "title", "name"));
        string? rawStatus = FirstNotEmpty(value.Status, FindString(value.Extra, "status"));
        int? rawProgress = DrawingProgressNormalizer.Normalize(value.Progress)
            ?? DrawingProgressNormalizer.Normalize(value.ProgressPercentSnake)
            ?? FindProgress(value.Extra, "progress", "percent", "percentage", "progressPercent", "progress_percent");

        string id = FirstGuid(rawDrawingIdSnake, rawDrawingId, rawUuid, rawId)
            ?? FirstNotEmpty(rawDrawingIdSnake, rawDrawingId, rawUuid, rawId)
            ?? string.Empty;

        string title = FirstNotEmpty(
            rawDrawingName,
            rawTitle,
            Path.GetFileNameWithoutExtension(rawOriginalFilename ?? string.Empty),
            rawOriginalFilename,
            value.FileName,
            value.FileNameSnake,
            FindString(value.Extra, "drawingName", "drawing_name", "title", "name", "originalFilename", "original_filename", "fileName", "file_name"),
            rawDrawingNo,
            "\uC774\uB984 \uC5C6\uC74C")
            ?? "\uC774\uB984 \uC5C6\uC74C";

        string? rawCreatedAt = FirstNotEmpty(
            value.CreatedAt,
            value.CreatedAtSnake,
            FindString(value.Extra, "createdAt", "created_at"));
        DateTime? parsedCreatedAt = TryParseDate(rawCreatedAt);
        DateTime createdAt = parsedCreatedAt ?? DateTime.Now;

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

        string analysisModelKey = FirstNotEmpty(
            value.Engine,
            value.AnalysisModel,
            value.AnalysisModelSnake,
            value.Model,
            value.ModelKeySnake,
            FindString(value.Extra, "engine", "analysisModel", "analysis_model", "model", "modelKey", "model_key"))
            ?? string.Empty;

        string? rawAuthorName = FirstNotEmpty(
            value.AuthorName,
            value.AuthorNameSnake,
            FindString(value.Extra, "authorName", "author_name"));
        string? rawCreatedByName = FirstNotEmpty(
            value.CreatedByName,
            value.CreatedByNameSnake,
            FindString(value.Extra, "createdByName", "created_by_name"));
        string? rawOwnerName = FirstNotEmpty(
            value.OwnerName,
            value.OwnerNameSnake,
            FindString(value.Extra, "ownerName", "owner_name"));
        string? rawUserName = FirstNotEmpty(
            value.UserName,
            value.UserNameSnake,
            FindString(value.Extra, "userName", "user_name"));
        string? rawDisplayName = FirstNotEmpty(
            value.DisplayName,
            value.DisplayNameSnake,
            FindString(value.Extra, "displayName", "display_name"));
        string? rawNickname = FirstNotEmpty(
            value.Nickname,
            FindString(value.Extra, "nickname"));
        string? rawEmail = FirstNotEmpty(
            value.Email,
            FindString(value.Extra, "email"));

        string ownerId = FirstNotEmpty(
            value.CreatedBy,
            value.CreatedBySnake,
            value.OwnerId,
            value.OwnerIdSnake,
            value.UserId,
            value.UserIdSnake,
            FindString(value.Extra, "userId", "user_id", "ownerId", "owner_id", "createdBy", "created_by"))
            ?? string.Empty;
        AuthorDisplayResolution author = ResolveAuthorDisplayName(
            ownerId,
            rawAuthorName,
            rawCreatedByName,
            rawOwnerName,
            rawUserName,
            rawDisplayName,
            rawNickname,
            rawEmail);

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
            AnalysisModelKey = analysisModelKey,
            Status = DrawingStatusMapper.NormalizeStatusValue(
                rawStatus),
            OwnerId = ownerId,
            OwnerName = author.DisplayName,
            DepartmentName = departmentName,
            Scope = scope,
            PipelineRoute = FirstNotEmpty(
                value.PipelineRoute,
                value.PipelineRouteSnake,
                FindString(value.Extra, "pipelineRoute", "pipeline_route")) ?? string.Empty,
            Progress = DrawingProgressNormalizer.NormalizeDisplayProgress(rawStatus, rawProgress),
            FileSizeBytes = value.SizeBytes
                ?? value.SizeBytesSnake
                ?? FindLong(value.Extra, "sizeBytes", "size_bytes")
                ?? 0,
            HasCreatedAtValue = parsedCreatedAt.HasValue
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
            rawTitleOrName: FirstNotEmpty(rawTitle, rawDrawingName, rawOriginalFilename),
            rawOriginalFilename: rawOriginalFilename,
            rawFileName: FirstNotEmpty(value.FileName, value.FileNameSnake, FindString(value.Extra, "fileName", "file_name")),
            rawStatus: rawStatus,
            rawUserId: ownerId,
            rawCreatedBy: FirstNotEmpty(value.CreatedBy, value.CreatedBySnake, FindString(value.Extra, "createdBy", "created_by")),
            rawOwnerId: FirstNotEmpty(value.OwnerId, value.OwnerIdSnake, FindString(value.Extra, "ownerId", "owner_id")),
            rawProgress: FirstNotEmpty(ToDisplayValue(value.Progress), FindString(value.Extra, "progress", "percent", "percentage", "progressPercent")),
            rawProgressPercent: FirstNotEmpty(ToDisplayValue(value.ProgressPercentSnake), FindString(value.Extra, "progress_percent")),
            mappedProgress: item.Progress,
            rawAuthorName: rawAuthorName,
            rawCreatedByName: rawCreatedByName,
            rawOwnerName: rawOwnerName,
            rawUserName: rawUserName,
            rawDisplayName: rawDisplayName,
            rawNickname: rawNickname,
            rawEmail: rawEmail,
            mappedAuthorDisplayName: item.OwnerName,
            uuidSuppressed: author.UuidSuppressed,
            currentUserFallbackUsed: author.CurrentUserFallbackUsed,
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
        return TryParseDate(value) ?? fallback;
    }

    private static DateTime? TryParseDate(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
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
            : null;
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

    private static int? FindProgress(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
        return value is null ? null : DrawingProgressNormalizer.Normalize(value.Value);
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

    private static string? ToDisplayValue(JsonElement? value)
    {
        return value is null ? null : ToDisplayValue(value.Value);
    }

    private AuthorDisplayResolution ResolveAuthorDisplayName(
        string? ownerId,
        string? rawAuthorName,
        string? rawCreatedByName,
        string? rawOwnerName,
        string? rawUserName,
        string? rawDisplayName,
        string? rawNickname,
        string? rawEmail)
    {
        string? displayName = FirstHumanName(rawDisplayName, rawAuthorName, rawCreatedByName, rawOwnerName, rawUserName, rawNickname);
        bool uuidSuppressed = HasSuppressedIdentifier(rawAuthorName, rawCreatedByName, rawOwnerName, rawUserName, rawDisplayName, rawNickname);

        if (displayName is not null)
        {
            return new AuthorDisplayResolution(displayName, uuidSuppressed, CurrentUserFallbackUsed: false);
        }

        string? emailDisplay = ToEmailDisplayName(rawEmail);
        if (emailDisplay is not null)
        {
            return new AuthorDisplayResolution(emailDisplay, uuidSuppressed, CurrentUserFallbackUsed: false);
        }

        string? currentUserDisplayName = ResolveCurrentUserDisplayName();
        if (!string.IsNullOrWhiteSpace(ownerId)
            && !string.IsNullOrWhiteSpace(_session?.Auth.CurrentUserId)
            && string.Equals(ownerId.Trim(), _session.Auth.CurrentUserId.Trim(), StringComparison.OrdinalIgnoreCase)
            && currentUserDisplayName is not null)
        {
            return new AuthorDisplayResolution(currentUserDisplayName, uuidSuppressed, CurrentUserFallbackUsed: true);
        }

        if (LooksLikeIdentifier(ownerId))
        {
            uuidSuppressed = true;
        }

        return new AuthorDisplayResolution(UserDisplayName.UnknownUser, uuidSuppressed, CurrentUserFallbackUsed: false);
    }

    private string? ResolveCurrentUserDisplayName()
    {
        return FirstHumanName(
            _session?.Auth.CurrentUserName,
            ToEmailDisplayName(_session?.Auth.CurrentUserIdentifier));
    }

    private static string? FirstHumanName(params string?[] values)
    {
        foreach (string? value in values)
        {
            string? normalized = FirstNotEmpty(value);
            if (normalized is null || UserDisplayName.LooksLikeIdentifier(normalized))
            {
                continue;
            }

            if (normalized.Contains('@'))
            {
                return ToEmailDisplayName(normalized);
            }

            return normalized;
        }

        return null;
    }

    private static bool HasSuppressedIdentifier(params string?[] values)
    {
        return values.Any(value => !string.IsNullOrWhiteSpace(value) && UserDisplayName.LooksLikeIdentifier(value));
    }

    private static bool LooksLikeIdentifier(string? value)
    {
        string? normalized = FirstNotEmpty(value);
        if (normalized is null)
        {
            return false;
        }

        return UserDisplayName.LooksLikeIdentifier(normalized);
    }

    private static string? ToEmailDisplayName(string? value)
    {
        string? normalized = FirstNotEmpty(value);
        if (normalized is null || !normalized.Contains('@'))
        {
            return null;
        }

        string localPart = normalized.Split('@', 2)[0].Trim();
        return string.IsNullOrWhiteSpace(localPart) || UserDisplayName.LooksLikeIdentifier(localPart)
            ? null
            : localPart;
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

    private sealed record AuthorDisplayResolution(
        string DisplayName,
        bool UuidSuppressed,
        bool CurrentUserFallbackUsed);
}
