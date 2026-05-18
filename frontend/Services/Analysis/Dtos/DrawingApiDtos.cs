using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Analysis.Dtos;

internal sealed class DrawingUploadResponseDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("drawingId")]
    public string? DrawingId { get; init; }

    [JsonPropertyName("drawing_id")]
    public string? DrawingIdSnake { get; init; }

    [JsonPropertyName("drawing_no")]
    public string? DrawingNoSnake { get; init; }

    [JsonPropertyName("drawingNo")]
    public string? DrawingNo { get; init; }

    [JsonPropertyName("original_filename")]
    public string? OriginalFilenameSnake { get; init; }

    [JsonPropertyName("originalFilename")]
    public string? OriginalFilename { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("drawingName")]
    public string? DrawingName { get; init; }

    [JsonPropertyName("drawing_name")]
    public string? DrawingNameSnake { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("drawing")]
    public JsonElement? Drawing { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed record DrawingRunRequestDto(
    [property: JsonPropertyName("pipeline_route")] string PipelineRoute,
    [property: JsonPropertyName("engine")] string Engine);

internal sealed record DrawingUpdateRequestDto(
    [property: JsonPropertyName("title")] string Title);

internal sealed class DrawingUpdateResponseDto
{
    [JsonPropertyName("original_filename")]
    public string? OriginalFilenameSnake { get; init; }

    [JsonPropertyName("originalFilename")]
    public string? OriginalFilename { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingRunResponseDto
{
    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("progress")]
    public JsonElement? Progress { get; init; }

    [JsonPropertyName("progress_percent")]
    public JsonElement? ProgressPercentSnake { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingStatusResponseDto
{
    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("state")]
    public string? State { get; init; }

    [JsonPropertyName("analysisStatus")]
    public string? AnalysisStatus { get; init; }

    [JsonPropertyName("analysis_status")]
    public string? AnalysisStatusSnake { get; init; }

    [JsonPropertyName("progress")]
    public JsonElement? Progress { get; init; }

    [JsonPropertyName("progress_detail")]
    public DrawingProgressDetailDto? ProgressDetail { get; init; }

    [JsonPropertyName("progressDetail")]
    public DrawingProgressDetailDto? ProgressDetailCamel { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("detail")]
    public string? Detail { get; init; }

    [JsonPropertyName("error")]
    public string? Error { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("result")]
    public JsonElement? Result { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingProgressDetailDto
{
    [JsonPropertyName("step")]
    public string? Step { get; init; }

    [JsonPropertyName("stage")]
    public string? Stage { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("current")]
    public int? Current { get; init; }

    [JsonPropertyName("total")]
    public int? Total { get; init; }
}

internal sealed class DrawingResultResponseDto
{
    [JsonPropertyName("schemaVersion")]
    public string? SchemaVersion { get; init; }

    [JsonPropertyName("metadata")]
    public DrawingAnalysisMetadataDto? Metadata { get; init; }

    [JsonPropertyName("symbols")]
    public IReadOnlyList<DrawingAnalysisSymbolDto>? Symbols { get; init; }

    [JsonPropertyName("edges")]
    public IReadOnlyList<DrawingAnalysisEdgeDto>? Edges { get; init; }

    [JsonPropertyName("texts")]
    public IReadOnlyList<DrawingAnalysisTextDto>? Texts { get; init; }

    [JsonPropertyName("connections")]
    public IReadOnlyList<DrawingAnalysisConnectionDto>? Connections { get; init; }

    [JsonPropertyName("warnings")]
    public IReadOnlyList<DrawingAnalysisWarningDto>? Warnings { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonPropertyName("result")]
    public JsonElement? Result { get; init; }

    [JsonPropertyName("drawing")]
    public JsonElement? Drawing { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingElementDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("label")]
    public string? Label { get; init; }

    [JsonPropertyName("tag")]
    public string? Tag { get; init; }

    [JsonPropertyName("type")]
    public string? Type { get; init; }

    [JsonPropertyName("kind")]
    public string? Kind { get; init; }

    [JsonPropertyName("confidence")]
    public double? Confidence { get; init; }

    [JsonPropertyName("score")]
    public double? Score { get; init; }

    [JsonPropertyName("position")]
    public JsonElement? Position { get; init; }

    [JsonPropertyName("bbox")]
    public JsonElement? BoundingBox { get; init; }

    [JsonPropertyName("boundingBox")]
    public JsonElement? BoundingBoxCamel { get; init; }

    [JsonPropertyName("bounding_box")]
    public JsonElement? BoundingBoxSnake { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingIssueDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("severity")]
    public string? Severity { get; init; }

    [JsonPropertyName("description")]
    public string? Description { get; init; }

    [JsonPropertyName("message")]
    public string? Message { get; init; }

    [JsonPropertyName("confidence")]
    public double? Confidence { get; init; }

    [JsonPropertyName("position")]
    public JsonElement? Position { get; init; }

    [JsonPropertyName("bbox")]
    public JsonElement? BoundingBox { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

public sealed class DrawingSummaryDto
{
    [JsonPropertyName("id")]
    public string? Id { get; init; }

    [JsonPropertyName("uuid")]
    public string? Uuid { get; init; }

    [JsonPropertyName("drawingId")]
    public string? DrawingId { get; init; }

    [JsonPropertyName("drawing_id")]
    public string? DrawingIdSnake { get; init; }

    [JsonPropertyName("userId")]
    public string? UserId { get; init; }

    [JsonPropertyName("user_id")]
    public string? UserIdSnake { get; init; }

    [JsonPropertyName("ownerId")]
    public string? OwnerId { get; init; }

    [JsonPropertyName("owner_id")]
    public string? OwnerIdSnake { get; init; }

    [JsonPropertyName("createdBy")]
    public string? CreatedBy { get; init; }

    [JsonPropertyName("created_by")]
    public string? CreatedBySnake { get; init; }

    [JsonPropertyName("fileName")]
    public string? FileName { get; init; }

    [JsonPropertyName("file_name")]
    public string? FileNameSnake { get; init; }

    [JsonPropertyName("originalFilename")]
    public string? OriginalFilename { get; init; }

    [JsonPropertyName("original_filename")]
    public string? OriginalFilenameSnake { get; init; }

    [JsonPropertyName("drawingNo")]
    public string? DrawingNo { get; init; }

    [JsonPropertyName("drawing_no")]
    public string? DrawingNoSnake { get; init; }

    [JsonPropertyName("name")]
    public string? Name { get; init; }

    [JsonPropertyName("drawingName")]
    public string? DrawingName { get; init; }

    [JsonPropertyName("drawing_name")]
    public string? DrawingNameSnake { get; init; }

    [JsonPropertyName("title")]
    public string? Title { get; init; }

    [JsonPropertyName("sourceFile")]
    public string? SourceFile { get; init; }

    [JsonPropertyName("source_file")]
    public string? SourceFileSnake { get; init; }

    [JsonPropertyName("inputFormat")]
    public string? InputFormat { get; init; }

    [JsonPropertyName("input_format")]
    public string? InputFormatSnake { get; init; }

    [JsonPropertyName("pipelineRoute")]
    public string? PipelineRoute { get; init; }

    [JsonPropertyName("pipeline_route")]
    public string? PipelineRouteSnake { get; init; }

    [JsonPropertyName("engine")]
    public string? Engine { get; init; }

    [JsonPropertyName("analysisModel")]
    public string? AnalysisModel { get; init; }

    [JsonPropertyName("analysis_model")]
    public string? AnalysisModelSnake { get; init; }

    [JsonPropertyName("model")]
    public string? Model { get; init; }

    [JsonPropertyName("model_key")]
    public string? ModelKeySnake { get; init; }

    [JsonPropertyName("status")]
    public string? Status { get; init; }

    [JsonPropertyName("progress")]
    public JsonElement? Progress { get; init; }

    [JsonPropertyName("progress_percent")]
    public JsonElement? ProgressPercentSnake { get; init; }

    [JsonPropertyName("ownerName")]
    public string? OwnerName { get; init; }

    [JsonPropertyName("owner_name")]
    public string? OwnerNameSnake { get; init; }

    [JsonPropertyName("authorName")]
    public string? AuthorName { get; init; }

    [JsonPropertyName("author_name")]
    public string? AuthorNameSnake { get; init; }

    [JsonPropertyName("createdByName")]
    public string? CreatedByName { get; init; }

    [JsonPropertyName("created_by_name")]
    public string? CreatedByNameSnake { get; init; }

    [JsonPropertyName("userName")]
    public string? UserName { get; init; }

    [JsonPropertyName("user_name")]
    public string? UserNameSnake { get; init; }

    [JsonPropertyName("displayName")]
    public string? DisplayName { get; init; }

    [JsonPropertyName("display_name")]
    public string? DisplayNameSnake { get; init; }

    [JsonPropertyName("nickname")]
    public string? Nickname { get; init; }

    [JsonPropertyName("email")]
    public string? Email { get; init; }

    [JsonPropertyName("departmentName")]
    public string? DepartmentName { get; init; }

    [JsonPropertyName("department_name")]
    public string? DepartmentNameSnake { get; init; }

    [JsonPropertyName("scope")]
    public string? Scope { get; init; }

    [JsonPropertyName("createdAt")]
    public string? CreatedAt { get; init; }

    [JsonPropertyName("created_at")]
    public string? CreatedAtSnake { get; init; }

    [JsonPropertyName("updatedAt")]
    public string? UpdatedAt { get; init; }

    [JsonPropertyName("updated_at")]
    public string? UpdatedAtSnake { get; init; }

    [JsonPropertyName("parsedAt")]
    public string? ParsedAt { get; init; }

    [JsonPropertyName("parsed_at")]
    public string? ParsedAtSnake { get; init; }

    [JsonPropertyName("sizeBytes")]
    public long? SizeBytes { get; init; }

    [JsonPropertyName("size_bytes")]
    public long? SizeBytesSnake { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed class DrawingsListResponseDto
{
    [JsonPropertyName("drawings")]
    public IReadOnlyList<DrawingSummaryDto>? Drawings { get; init; }

    [JsonPropertyName("items")]
    public IReadOnlyList<DrawingSummaryDto>? Items { get; init; }

    [JsonPropertyName("results")]
    public IReadOnlyList<DrawingSummaryDto>? Results { get; init; }

    [JsonPropertyName("list")]
    public IReadOnlyList<DrawingSummaryDto>? List { get; init; }

    [JsonPropertyName("data")]
    public JsonElement? Data { get; init; }

    [JsonExtensionData]
    public Dictionary<string, JsonElement>? Extra { get; init; }
}

internal sealed record DrawingSummaryParseResult(
    IReadOnlyList<DrawingSummaryDto> Items,
    string WrapperPath,
    int RawItemCount);
