using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;
using frontend.Services.Api;

namespace frontend.Services.Analysis;

internal static class DrawingApiResultMapper
{
    private const string ParseWarningDiagnostic = "diagnostic:parse-warning";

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
                "Upload response did not contain a drawing id.");
    }

    public static string? GetUploadDrawingNo(DrawingUploadResponseDto response)
    {
        return FirstNotEmpty(
            response.DrawingNo,
            response.DrawingNoSnake,
            FindString(response.Data, "drawingNo", "drawing_no"),
            FindString(response.Drawing, "drawingNo", "drawing_no"),
            FindString(response.Extra, "drawingNo", "drawing_no"));
    }

    public static string? GetUploadOriginalFileName(DrawingUploadResponseDto response)
    {
        return FirstNotEmpty(
            response.OriginalFilename,
            response.OriginalFilenameSnake,
            FindString(response.Data, "originalFilename", "original_filename", "fileName", "file_name"),
            FindString(response.Drawing, "originalFilename", "original_filename", "fileName", "file_name"),
            FindString(response.Extra, "originalFilename", "original_filename", "fileName", "file_name"));
    }

    public static string? GetUploadTitle(DrawingUploadResponseDto response)
    {
        return FirstNotEmpty(
            response.Title,
            response.Name,
            response.DrawingName,
            response.DrawingNameSnake,
            FindString(response.Data, "title", "name", "drawingName", "drawing_name"),
            FindString(response.Drawing, "title", "name", "drawingName", "drawing_name"),
            FindString(response.Extra, "title", "name", "drawingName", "drawing_name"));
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

        return DrawingProgressNormalizer.Normalize(response.Progress)
            ?? FindProgress(payload, "progress", "percent", "percentage", "progressPercent", "progress_percent");
    }

    public static string? GetProgressStep(DrawingStatusResponseDto response)
    {
        JsonElement? progressDetail = FindProgressDetail(response);

        return AnalysisProgressStepMapper.Normalize(FirstNotEmpty(
            response.ProgressDetail?.Step,
            response.ProgressDetail?.Stage,
            response.ProgressDetailCamel?.Step,
            response.ProgressDetailCamel?.Stage,
            FindString(progressDetail, "step", "stage")));
    }

    public static string? GetProgressDetailMessage(DrawingStatusResponseDto response)
    {
        JsonElement? progressDetail = FindProgressDetail(response);

        return FirstNotEmpty(
            response.ProgressDetail?.Message,
            response.ProgressDetailCamel?.Message,
            FindString(progressDetail, "message"));
    }

    public static string? GetStatusMessage(DrawingStatusResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Data, response.Result, response.Extra);

        return FirstNotEmpty(
            FindString(payload, "message", "detail", "error", "reason"),
            response.Detail,
            response.Error,
            IsSuccessWrapperMessage(response.Message) ? null : response.Message);
    }

    private static JsonElement? FindProgressDetail(DrawingStatusResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Data, response.Result, response.Extra);
        return FindElement(payload, "progress_detail", "progressDetail")
            ?? FindElement(response.Extra, "progress_detail", "progressDetail");
    }

    public static AnalysisResult ToAnalysisResult(string drawingId, string json)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(json);

        using JsonDocument document = JsonDocument.Parse(json);
        return ToAnalysisResult(drawingId, document.RootElement);
    }

    internal static AnalysisResult ToAnalysisResult(string drawingId, JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
        {
            throw new InvalidOperationException("Analysis result payload must be a JSON object.");
        }

        DiagramScene? scenePayload = DiagramSceneMapper.TryMapLegacy(root);
        if (scenePayload is not null)
        {
            return ToDiagramSceneAnalysisResult(drawingId, scenePayload);
        }

        JsonElement payload = FindPayload(root) ?? root;
        RenderDiagnosticsLogger.LogRawResultSummary("real-api", "GET /api/v1/drawings/{drawing_id}/result?filter=true", drawingId, root, payload);

        // AI graph payloads also expose top-level edges, so detect them before the
        // broader AnalysisDocument adapter treats them as document edges.
        if (LooksLikeAiGraphResult(payload))
        {
            AiGraphResultDto aiGraphDto = JsonSerializer.Deserialize<AiGraphResultDto>(
                    payload.GetRawText(),
                    ApiClient.JsonOptions)
                ?? throw new InvalidOperationException("Failed to deserialize the payload as AiGraphResultDto.");

            DiagramScene scene = AiGraphSceneMapper.Map(aiGraphDto);
            return ToAiGraphAnalysisResult(drawingId, aiGraphDto, scene);
        }

        if (LooksLikeAnalysisDocument(payload))
        {
            DrawingAnalysisDocumentDto documentDto = JsonSerializer.Deserialize<DrawingAnalysisDocumentDto>(
                    payload.GetRawText(),
                    ApiClient.JsonOptions)
                ?? throw new InvalidOperationException("Failed to deserialize the payload as DrawingAnalysisDocumentDto.");

            return ToAnalysisResult(drawingId, documentDto);
        }

        DrawingResultResponseDto response = JsonSerializer.Deserialize<DrawingResultResponseDto>(
                root.GetRawText(),
                ApiClient.JsonOptions)
            ?? throw new InvalidOperationException("Failed to deserialize the payload as DrawingResultResponseDto.");

        return ToLegacyAnalysisResult(drawingId, response);
    }

    public static AnalysisResult ToAnalysisResult(string drawingId, DrawingResultResponseDto response)
    {
        ArgumentNullException.ThrowIfNull(response);

        string json = JsonSerializer.Serialize(response, ApiClient.JsonOptions);
        return ToAnalysisResult(drawingId, json);
    }

    public static AnalysisResult ToAnalysisResult(string drawingId, DrawingAnalysisDocumentDto documentDto)
    {
        ArgumentNullException.ThrowIfNull(documentDto);

        AnalysisDocument document = AnalysisDocumentMapper.Map(documentDto);
        RenderDiagnosticsLogger.LogAnalysisDocument(drawingId, document);
        DiagramScene? diagramScene = DiagramSceneMapper.TryMap(document);

        IReadOnlyList<AnalysisElement> allSymbols = document.Symbols
            .Select(MapSymbolElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> equipment = document.Symbols
            .Where(IsEquipmentSymbol)
            .Select(MapSymbolElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> symbols = document.Symbols
            .Where(symbol => !IsEquipmentSymbol(symbol))
            .Select(MapSymbolElement)
            .ToArray();

        if (symbols.Count == 0 && allSymbols.Count > 0)
        {
            symbols = allSymbols;
            equipment = Array.Empty<AnalysisElement>();
        }

        IReadOnlyList<AnalysisElement> pipes = document.Edges
            .Select(MapEdgeElement)
            .ToArray();

        IReadOnlyList<ReviewIssue> issues = BuildIssues(document);
        double? confidence = ComputeConfidence(document);
        IReadOnlyList<string> extractedObjects = BuildExtractedObjects(document);
        IReadOnlyList<string> connections = BuildConnections(document);

        return new AnalysisResult
        {
            DrawingId = drawingId,
            Document = document,
            Summary = BuildSummary(drawingId, document),
            DiagramScene = diagramScene,
            Symbols = symbols,
            Pipes = pipes,
            Equipment = equipment,
            ReviewIssues = issues,
            Confidence = confidence,
            ExtractedObjects = extractedObjects,
            Connections = connections,
            GeneratedDrawingSummary = BuildGeneratedDrawingSummary(document),
            ReflectedElements = BuildReflectedElements(document),
            VisualizationHint = diagramScene is null
                ? "Target schema payload loaded, but the renderer could not build a scene graph."
                : "Target schema payload mapped through the document adapter into nodes, polylines, and annotations."
        };
    }

    public static IReadOnlyList<DrawingSummaryDto> ToDrawingSummaries(DrawingsListResponseDto response)
    {
        return ToDrawingSummaryParseResult(response).Items;
    }

    public static DrawingSummaryParseResult ToDrawingSummaryParseResult(DrawingsListResponseDto response)
    {
        if (response.Drawings is not null)
        {
            return new DrawingSummaryParseResult(response.Drawings, "root.drawings", response.Drawings.Count);
        }

        if (response.Items is not null)
        {
            return new DrawingSummaryParseResult(response.Items, "root.items", response.Items.Count);
        }

        if (response.Results is not null)
        {
            return new DrawingSummaryParseResult(response.Results, "root.results", response.Results.Count);
        }

        if (response.List is not null)
        {
            return new DrawingSummaryParseResult(response.List, "root.list", response.List.Count);
        }

        if (TryReadDrawingSummaryArray(response.Data, "data", out DrawingSummaryParseResult dataResult))
        {
            return dataResult;
        }

        foreach ((string key, JsonElement value) in response.Extra ?? [])
        {
            if (TryReadDrawingSummaryArray(value, $"root.{key}", out DrawingSummaryParseResult extraResult))
            {
                return extraResult;
            }
        }

        JsonElement? payload = FindPayload(response.Data, response.Extra);
        return ReadDrawingSummaries(payload, "payload", "drawings", "items", "results", "list", "data");
    }

    internal static bool LooksLikeAnalysisDocument(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
        {
            return false;
        }

        if (DiagramSceneMapper.LooksLikeDiagramScene(root))
        {
            return false;
        }

        if (LooksLikeAiGraphResult(root))
        {
            return false;
        }

        if (HasNonNullProperty(root, "schemaVersion", "schema_version", "metadata", "texts"))
        {
            return true;
        }

        if (LooksLikeAnalysisConnectionArray(FindElement(root, "connections")))
        {
            return true;
        }

        return LooksLikeAnalysisSymbolArray(FindElement(root, "symbols"))
            || LooksLikeAnalysisEdgeArray(FindElement(root, "edges"));
    }

    internal static bool LooksLikeAiGraphResult(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object)
        {
            return false;
        }

        JsonElement? imageSizePx = FindElement(root, "image_size_px");
        JsonElement? nodes = FindElement(root, "nodes");
        JsonElement? edges = FindElement(root, "edges");

        if (imageSizePx is not { ValueKind: JsonValueKind.Array }
            || nodes is not { ValueKind: JsonValueKind.Array }
            || edges is not { ValueKind: JsonValueKind.Array })
        {
            return false;
        }

        return ArrayHasObjectProperty(nodes.Value, "bbox_px")
            || ArrayHasObjectProperty(edges.Value, "polyline_px");
    }

    private static AnalysisResult ToLegacyAnalysisResult(string drawingId, DrawingResultResponseDto response)
    {
        JsonElement? payload = FindPayload(response.Result, response.Data, response.Drawing, response.Extra);
        DiagramScene? diagramScene = DiagramSceneMapper.TryMapLegacy(response);

        IReadOnlyList<AnalysisElement> symbols = FirstElementList(
            ReadElements(payload, "symbols", "detectedSymbols", "detected_symbols"));

        IReadOnlyList<AnalysisElement> pipes = FirstElementList(
            ReadElements(payload, "pipes", "lines", "edges"));

        IReadOnlyList<AnalysisConnection> legacyConnections = ReadConnections(
            payload,
            "connections",
            "pipeConnections",
            "pipe_connections");

        IReadOnlyList<AnalysisElement> equipment = FirstElementList(
            ReadElements(payload, "equipment", "equipments", "devices", "nodes"));

        IReadOnlyList<ReviewIssue> issues = FirstIssueList(
            ReadIssues(payload, "issues", "reviewIssues", "review_issues", "warnings"));

        double? confidence = FindDouble(payload, "confidence", "score", "overallConfidence", "overall_confidence");

        string summary = FindString(payload, "summary", "description", "message")
            ?? BuildFallbackSummary(symbols, pipes, equipment);

        IReadOnlyList<string> extractedObjects = FirstStringList(
            ReadScalarStrings(payload, "extractedObjects", "extracted_objects", "objects"),
            ToDisplayStrings(symbols.Concat(equipment)));

        IReadOnlyList<string> connections = FirstStringList(
            ReadScalarStrings(payload, "connections", "pipeConnections", "pipe_connections"),
            BuildConnectionDisplayStrings(legacyConnections),
            ToDisplayStrings(pipes));

        AnalysisDocument? legacyDocument = legacyConnections.Count > 0
            ? BuildLegacyDocument(legacyConnections)
            : null;

        return new AnalysisResult
        {
            DrawingId = drawingId,
            Document = legacyDocument,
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
            ReflectedElements = BuildLegacyReflectedElements(symbols, pipes, equipment, issues, confidence, legacyConnections),
            VisualizationHint = diagramScene is null
                ? "Legacy payload loaded. No target-schema scene adapter was available."
                : "Legacy scene graph loaded through the compatibility adapter."
        };
    }

    private static AnalysisResult ToDiagramSceneAnalysisResult(string drawingId, DiagramScene scene)
    {
        RenderDiagnosticsLogger.LogDiagramScene(drawingId, scene);

        IReadOnlyList<AnalysisElement> symbols = scene.Nodes
            .Where(IsSymbolNode)
            .Select(MapSceneNodeElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> equipment = scene.Nodes
            .Where(node => !IsSymbolNode(node))
            .Select(MapSceneNodeElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> pipes = scene.Edges
            .Select(MapSceneEdgeElement)
            .ToArray();

        return new AnalysisResult
        {
            DrawingId = drawingId,
            Document = null,
            Summary = $"{drawingId}: scene contract payload mapped through DiagramSceneMapper and sent to the existing renderer path.",
            DiagramScene = scene,
            Symbols = symbols,
            Pipes = pipes,
            Equipment = equipment,
            ReviewIssues = Array.Empty<ReviewIssue>(),
            Confidence = null,
            ExtractedObjects = scene.Nodes
                .Select(DescribeSceneNode)
                .Concat(scene.Panels.Select(panel => $"Panel {panel.Title}"))
                .ToArray(),
            Connections = scene.Edges
                .Select(edge => $"{edge.From} -> {edge.To}")
                .ToArray(),
            GeneratedDrawingSummary = $"Scene contract payload produced {scene.Nodes.Count} nodes, {scene.Edges.Count} edges, {scene.Panels.Count} panels, and {scene.Annotations.Count} annotations on the live renderer path.",
            ReflectedElements =
            [
                $"nodes: {scene.Nodes.Count}",
                $"edges: {scene.Edges.Count}",
                $"panels: {scene.Panels.Count}",
                $"annotations: {scene.Annotations.Count}"
            ],
            VisualizationHint = "Nodes without symbolAssetKey fall back to templateKey/type resolution through the existing renderer path."
        };
    }

    private static AnalysisResult ToAiGraphAnalysisResult(
        string drawingId,
        AiGraphResultDto dto,
        DiagramScene scene)
    {
        RenderDiagnosticsLogger.LogDiagramScene(drawingId, scene);

        IReadOnlyList<AnalysisElement> symbols = scene.Nodes
            .Where(IsSymbolNode)
            .Select(MapSceneNodeElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> equipment = scene.Nodes
            .Where(node => !IsSymbolNode(node))
            .Select(MapSceneNodeElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> pipes = scene.Edges
            .Select(MapSceneEdgeElement)
            .ToArray();

        return new AnalysisResult
        {
            DrawingId = drawingId,
            Document = null,
            Summary = $"{drawingId}: AI graph JSON payload mapped through AiGraphSceneMapper and sent to the existing DiagramScene renderer path.",
            DiagramScene = scene,
            Symbols = symbols,
            Pipes = pipes,
            Equipment = equipment,
            ReviewIssues = Array.Empty<ReviewIssue>(),
            Confidence = null,
            ExtractedObjects = scene.Nodes
                .Select(DescribeSceneNode)
                .ToArray(),
            Connections = scene.Edges
                .Select(edge => $"{edge.From} -> {edge.To}")
                .ToArray(),
            GeneratedDrawingSummary = $"AI graph JSON produced {scene.Nodes.Count} nodes and {scene.Edges.Count} edges on a {scene.Width:0.##}x{scene.Height:0.##}px renderer scene.",
            ReflectedElements =
            [
                "source: ai graph json",
                $"image_path: {dto.ImagePath ?? string.Empty}",
                $"nodes: {scene.Nodes.Count}",
                $"edges: {scene.Edges.Count}",
                $"groups: {dto.Groups?.Count ?? 0}",
                $"segments: {scene.Edges.Sum(edge => edge.Segments.Count)}"
            ],
            VisualizationHint = "AI graph JSON was absorbed at the API boundary and converted to DiagramScene. Background image display is not part of this adapter."
        };
    }

    private static DrawingAnalysisDocumentDto? TryGetAnalysisDocument(DrawingResultResponseDto response)
    {
        if (HasDirectAnalysisDocument(response))
        {
            return new DrawingAnalysisDocumentDto
            {
                SchemaVersion = response.SchemaVersion,
                Metadata = response.Metadata,
                Symbols = response.Symbols,
                Edges = response.Edges,
                Texts = response.Texts,
                Connections = response.Connections,
                Warnings = response.Warnings
            };
        }

        JsonElement? payload = FindPayload(response.Result, response.Data, response.Drawing, response.Extra);
        if (payload is null || !LooksLikeAnalysisDocument(payload.Value))
        {
            return null;
        }

        return JsonSerializer.Deserialize<DrawingAnalysisDocumentDto>(payload.Value.GetRawText(), ApiClient.JsonOptions);
    }

    private static bool HasDirectAnalysisDocument(DrawingResultResponseDto response)
    {
        return !string.IsNullOrWhiteSpace(response.SchemaVersion)
            || response.Metadata is not null
            || response.Texts is not null
            || response.Connections is not null
            || response.Warnings is not null
            || HasDocumentLikeSymbols(response.Symbols)
            || HasDocumentLikeEdges(response.Edges);
    }

    private static AnalysisElement MapSymbolElement(AnalysisSymbol symbol)
    {
        string name = FirstNotEmpty(symbol.Tag, symbol.ClassFinal, symbol.ClassText, symbol.Id) ?? "unknown";
        string type = FirstNotEmpty(symbol.Category, symbol.ClassFinal, symbol.ClassHint, symbol.ClassImage) ?? string.Empty;

        return new AnalysisElement
        {
            Id = symbol.Id,
            Name = name,
            Type = type,
            Confidence = FirstConfidence(symbol.Confidence),
            Position = FormatBoundingBox(symbol.Bbox)
        };
    }

    private static AnalysisElement MapEdgeElement(AnalysisEdge edge)
    {
        return new AnalysisElement
        {
            Id = edge.Id,
            Name = $"{FirstNotEmpty(edge.FromNode, edge.A) ?? "?"} -> {FirstNotEmpty(edge.ToNode, edge.B) ?? "?"}",
            Type = FirstNotEmpty(edge.LineKind, edge.Fluid, edge.Direction) ?? "edge",
            Confidence = FirstConfidence(edge.Confidence),
            Position = $"{edge.Polyline.Count} point(s)"
        };
    }

    private static AnalysisElement MapSceneNodeElement(DiagramNode node)
    {
        return new AnalysisElement
        {
            Id = node.Id,
            Name = string.IsNullOrWhiteSpace(node.Label) ? node.Id : node.Label,
            Type = string.IsNullOrWhiteSpace(node.Type) ? node.TemplateKey : node.Type,
            Confidence = null,
            Position = FormattableString.Invariant($"x={node.X:0}, y={node.Y:0}")
        };
    }

    private static AnalysisElement MapSceneEdgeElement(DiagramEdge edge)
    {
        return new AnalysisElement
        {
            Id = edge.Id,
            Name = $"{edge.From} -> {edge.To}",
            Type = "edge",
            Confidence = null,
            Position = $"{edge.Segments.Count} segment(s)"
        };
    }

    private static IReadOnlyList<ReviewIssue> BuildIssues(AnalysisDocument document)
    {
        List<ReviewIssue> issues = document.Warnings
            .Select(warning => new ReviewIssue
            {
                Id = warning.Code,
                Title = FirstNotEmpty(warning.Code, warning.Message, "Warning") ?? "Warning",
                Severity = string.IsNullOrWhiteSpace(warning.Severity) ? "Unknown" : warning.Severity,
                Description = FirstNotEmpty(warning.Message, warning.Source, warning.TargetId) ?? string.Empty,
                Position = warning.TargetId
            })
            .ToList();

        if (document.Metadata.Totals.OrphanPipes > 0
            && issues.All(issue => !string.Equals(issue.Id, "ORPHAN_PIPES", StringComparison.OrdinalIgnoreCase)))
        {
            issues.Add(new ReviewIssue
            {
                Id = "ORPHAN_PIPES",
                Title = "Orphan pipes detected",
                Severity = "Medium",
                Description = $"{document.Metadata.Totals.OrphanPipes} pipe segment(s) were not attached to both endpoints.",
                Position = string.Empty
            });
        }

        return issues;
    }

    private static double? ComputeConfidence(AnalysisDocument document)
    {
        List<double> values = [];

        foreach (AnalysisSymbol symbol in document.Symbols)
        {
            AppendConfidence(values, symbol.Confidence);
        }

        foreach (AnalysisEdge edge in document.Edges)
        {
            AppendConfidence(values, edge.Confidence);
        }

        foreach (AnalysisConnection connection in document.Connections)
        {
            AppendConfidence(values, connection.Confidence);
        }

        return values.Count > 0 ? values.Average() : null;
    }

    private static IReadOnlyList<string> BuildExtractedObjects(AnalysisDocument document)
    {
        return document.Symbols
            .Select(symbol =>
            {
                string name = FirstNotEmpty(symbol.Tag, symbol.ClassFinal, symbol.Id) ?? symbol.Id;
                string category = FirstNotEmpty(symbol.Category, symbol.ClassHint, symbol.ClassImage) ?? "symbol";
                return $"{name} ({category})";
            })
            .ToArray();
    }

    private static IReadOnlyList<string> BuildConnections(AnalysisDocument document)
    {
        if (document.Connections.Count > 0)
        {
            return document.Connections
                .Select(connection => $"{FirstNotEmpty(connection.FromNode, "?")} -> {FirstNotEmpty(connection.ToNode, "?")}")
                .ToArray();
        }

        return document.Edges
            .Select(edge => $"{FirstNotEmpty(edge.FromNode, edge.A) ?? "?"} -> {FirstNotEmpty(edge.ToNode, edge.B) ?? "?"}")
            .ToArray();
    }

    private static string DescribeSceneNode(DiagramNode node)
    {
        string name = string.IsNullOrWhiteSpace(node.Label) ? node.Id : node.Label;
        string type = string.IsNullOrWhiteSpace(node.Type) ? node.TemplateKey : node.Type;
        string assetMode = string.IsNullOrWhiteSpace(node.SymbolAssetKey) ? "fallback asset" : "explicit asset";
        return $"{name} ({type}, {assetMode})";
    }

    private static IReadOnlyList<string> BuildReflectedElements(AnalysisDocument document)
    {
        List<string> values =
        [
            $"schemaVersion: {document.SchemaVersion}",
            $"symbols: {document.Symbols.Count}",
            $"edges: {document.Edges.Count}",
            $"texts: {document.Texts.Count}",
            $"connections: {document.Connections.Count}",
            $"warnings: {document.Warnings.Count}"
        ];

        if (document.Connections.Any(connection => connection.HasParsingIssue))
        {
            values.Add(ParseWarningDiagnostic);
        }

        return values;
    }

    private static string BuildSummary(string drawingId, AnalysisDocument document)
    {
        string source = string.IsNullOrWhiteSpace(document.Metadata.SourceFile)
            ? drawingId
            : document.Metadata.SourceFile;

        AnalysisTotals totals = document.Metadata.Totals;

        return $"{source}: schema {document.SchemaVersion} mapped {ResolveCount(totals.Symbols, document.Symbols.Count)} symbols, "
            + $"{ResolveCount(totals.Pipes, document.Edges.Count)} edges, "
            + $"{ResolveCount(totals.Texts, document.Texts.Count)} texts, and "
            + $"{ResolveCount(totals.Connections, document.Connections.Count)} connections.";
    }

    private static string BuildGeneratedDrawingSummary(AnalysisDocument document)
    {
        AnalysisDrawingExtents extents = document.Metadata.DrawingExtents;
        string source = string.IsNullOrWhiteSpace(document.Metadata.SourceFile)
            ? "analysis payload"
            : document.Metadata.SourceFile;

        return $"{source} produced a renderer document with {document.Symbols.Count} nodes, {document.Edges.Count} pipe paths, "
            + $"{document.Texts.Count} text annotations, and drawing extents {extents.Width:0.##}x{extents.Height:0.##}.";
    }

    private static bool IsSymbolNode(DiagramNode node)
    {
        string value = $"{node.TemplateKey} {node.Type}".ToLowerInvariant();
        return value.Contains("valve", StringComparison.Ordinal);
    }

    private static bool IsEquipmentSymbol(AnalysisSymbol symbol)
    {
        string key = $"{symbol.Category} {symbol.ClassFinal} {symbol.ClassHint} {symbol.ClassImage}".ToLowerInvariant();

        return key.Contains("tank", StringComparison.Ordinal)
            || key.Contains("pump", StringComparison.Ordinal)
            || key.Contains("compressor", StringComparison.Ordinal)
            || key.Contains("vessel", StringComparison.Ordinal)
            || key.Contains("equipment", StringComparison.Ordinal);
    }

    private static string FormatBoundingBox(AnalysisBoundingBox bbox)
    {
        return FormattableString.Invariant(
            $"xmin={bbox.XMin:0.##}, ymin={bbox.YMin:0.##}, width={bbox.Width:0.##}, height={bbox.Height:0.##}");
    }

    private static double? FirstConfidence(AnalysisConfidence? confidence)
    {
        if (confidence is null)
        {
            return null;
        }

        return confidence.Classification
            ?? confidence.Detect
            ?? confidence.Match
            ?? confidence.Geometry;
    }

    private static void AppendConfidence(List<double> values, AnalysisConfidence? confidence)
    {
        if (confidence is null)
        {
            return;
        }

        if (confidence.Detect.HasValue)
        {
            values.Add(NormalizeConfidence(confidence.Detect.Value));
        }

        if (confidence.Classification.HasValue)
        {
            values.Add(NormalizeConfidence(confidence.Classification.Value));
        }

        if (confidence.Match.HasValue)
        {
            values.Add(NormalizeConfidence(confidence.Match.Value));
        }

        if (confidence.Geometry.HasValue)
        {
            values.Add(NormalizeConfidence(confidence.Geometry.Value));
        }
    }

    private static string ResolveCount(int declared, int actual)
    {
        return declared > 0 ? declared.ToString(CultureInfo.InvariantCulture) : actual.ToString(CultureInfo.InvariantCulture);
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

    private static IReadOnlyList<string> ReadScalarStrings(JsonElement? payload, params string[] names)
    {
        JsonElement? element = FindElement(payload, names);

        if (element is null || element.Value.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<string>();
        }

        return element.Value.EnumerateArray()
            .Where(item => item.ValueKind is JsonValueKind.String or JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False)
            .Select(item => ToDisplayValue(item))
            .Where(value => !string.IsNullOrWhiteSpace(value))
            .Select(value => value!)
            .ToArray();
    }

    private static IReadOnlyList<AnalysisConnection> ReadConnections(JsonElement? payload, params string[] names)
    {
        JsonElement? element = FindElement(payload, names);
        if (element is null || element.Value.ValueKind != JsonValueKind.Array)
        {
            return Array.Empty<AnalysisConnection>();
        }

        List<AnalysisConnection> values = [];

        foreach (JsonElement item in element.Value.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object)
            {
                continue;
            }

            string fromNode = FirstNotEmpty(
                FindString(item, "from_node", "fromNode", "source", "source_id", "sourceId", "from", "start", "start_node", "startNode"),
                FindString(item, "a")) ?? string.Empty;

            string toNode = FirstNotEmpty(
                FindString(item, "to_node", "toNode", "target", "target_id", "targetId", "to", "end", "end_node", "endNode"),
                FindString(item, "b")) ?? string.Empty;

            values.Add(new AnalysisConnection
            {
                Id = FindString(item, "id") ?? string.Empty,
                FromNode = fromNode,
                ToNode = toNode,
                Via = FirstNotEmpty(
                    FindString(item, "relation", "connection_type", "pipe_type", "type", "label"),
                    "connection") ?? "connection",
                Confidence = BuildLooseConfidence(item),
                Note = BuildConnectionNote(item),
                HasParsingIssue = string.IsNullOrWhiteSpace(fromNode) && string.IsNullOrWhiteSpace(toNode)
            });
        }

        return values;
    }

    private static DrawingSummaryParseResult ReadDrawingSummaries(JsonElement? payload, string basePath, params string[] names)
    {
        if (payload is null)
        {
            return new DrawingSummaryParseResult(Array.Empty<DrawingSummaryDto>(), "none", 0);
        }

        if (payload.Value.ValueKind == JsonValueKind.Array)
        {
            IReadOnlyList<DrawingSummaryDto> items = DeserializeDrawingSummaries(payload.Value);
            return new DrawingSummaryParseResult(items, basePath, payload.Value.GetArrayLength());
        }

        foreach (string name in names)
        {
            JsonElement? element = FindElement(payload, name);
            if (element is null)
            {
                continue;
            }

            string path = $"{basePath}.{name}";
            if (element.Value.ValueKind == JsonValueKind.Array)
            {
                IReadOnlyList<DrawingSummaryDto> items = DeserializeDrawingSummaries(element.Value);
                return new DrawingSummaryParseResult(items, path, element.Value.GetArrayLength());
            }

            if (element.Value.ValueKind == JsonValueKind.Object)
            {
                DrawingSummaryParseResult nested = ReadDrawingSummaries(
                    element.Value,
                    path,
                    "drawings",
                    "items",
                    "results",
                    "list",
                    "data");
                if (nested.RawItemCount > 0 || nested.WrapperPath != "none")
                {
                    return nested;
                }
            }
        }

        return new DrawingSummaryParseResult(Array.Empty<DrawingSummaryDto>(), "none", 0);
    }

    private static bool TryReadDrawingSummaryArray(
        JsonElement? element,
        string basePath,
        out DrawingSummaryParseResult result)
    {
        result = ReadDrawingSummaries(
            element,
            basePath,
            "drawings",
            "items",
            "results",
            "list",
            "data");
        return result.WrapperPath != "none";
    }

    private static IReadOnlyList<DrawingSummaryDto> DeserializeDrawingSummaries(JsonElement element)
    {
        return element.EnumerateArray()
            .Where(item => item.ValueKind == JsonValueKind.Object)
            .Select(item => JsonSerializer.Deserialize<DrawingSummaryDto>(item.GetRawText(), ApiClient.JsonOptions))
            .Where(item => item is not null)
            .Select(item => item!)
            .ToArray();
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

    private static int? FindProgress(JsonElement? element, params string[] names)
    {
        JsonElement? value = FindElement(element, names);
        return value is null ? null : DrawingProgressNormalizer.Normalize(value.Value);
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

    private static IReadOnlyList<string> BuildConnectionDisplayStrings(IEnumerable<AnalysisConnection> values)
    {
        return values
            .Select(connection => $"{FirstNotEmpty(connection.FromNode, "?")} -> {FirstNotEmpty(connection.ToNode, "?")}")
            .ToArray();
    }

    private static IReadOnlyList<string> BuildLegacyReflectedElements(
        IReadOnlyList<AnalysisElement> symbols,
        IReadOnlyList<AnalysisElement> pipes,
        IReadOnlyList<AnalysisElement> equipment,
        IReadOnlyList<ReviewIssue> issues,
        double? confidence,
        IReadOnlyList<AnalysisConnection> connections)
    {
        List<string> values =
        [
            $"symbols: {symbols.Count}",
            $"pipes: {pipes.Count}",
            $"equipment: {equipment.Count}",
            $"issues: {issues.Count}",
            $"connections: {connections.Count}"
        ];

        if (confidence.HasValue)
        {
            values.Add($"confidence: {confidence.Value.ToString("P0", CultureInfo.InvariantCulture)}");
        }

        if (connections.Any(connection => connection.HasParsingIssue))
        {
            values.Add(ParseWarningDiagnostic);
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
        return value > 1d ? value / 100d : value;
    }

    private static bool HasDocumentLikeSymbols(IReadOnlyList<DrawingAnalysisSymbolDto>? symbols)
    {
        return symbols is { Count: > 0 } && symbols.Any(IsDocumentLikeSymbol);
    }

    private static bool HasDocumentLikeEdges(IReadOnlyList<DrawingAnalysisEdgeDto>? edges)
    {
        return edges is { Count: > 0 } && edges.Any(IsDocumentLikeEdge);
    }

    private static bool LooksLikeAnalysisSymbolArray(JsonElement? element)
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

            if (HasNonNullProperty(
                item,
                "bbox",
                "center",
                "class_image",
                "class_text",
                "class_final",
                "class_hint",
                "category",
                "tag",
                "conf"))
            {
                return true;
            }
        }

        return false;
    }

    private static bool LooksLikeAnalysisEdgeArray(JsonElement? element)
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

            if (HasNonNullProperty(
                item,
                "from_node",
                "to_node",
                "a",
                "b",
                "direction",
                "line_kind",
                "fluid",
                "polyline",
                "conf"))
            {
                return true;
            }
        }

        return false;
    }

    private static bool LooksLikeAnalysisConnectionArray(JsonElement? element)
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

            if (HasNonNullProperty(
                item,
                "from_node",
                "to_node",
                "fromNode",
                "toNode",
                "source",
                "target",
                "source_id",
                "target_id",
                "sourceId",
                "targetId",
                "from",
                "to",
                "start",
                "end",
                "start_node",
                "end_node",
                "startNode",
                "endNode",
                "relation",
                "connection_type",
                "pipe_type",
                "via",
                "conf",
                "confidence",
                "score"))
            {
                return true;
            }
        }

        return false;
    }

    private static bool ArrayHasObjectProperty(JsonElement array, string propertyName)
    {
        foreach (JsonElement item in array.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object)
            {
                continue;
            }

            if (FindElement(item, propertyName) is { ValueKind: not JsonValueKind.Null })
            {
                return true;
            }
        }

        return false;
    }

    private static bool IsDocumentLikeSymbol(DrawingAnalysisSymbolDto symbol)
    {
        return symbol.Bbox is not null
            || symbol.Center is not null
            || !string.IsNullOrWhiteSpace(symbol.ClassImage)
            || !string.IsNullOrWhiteSpace(symbol.ClassText)
            || !string.IsNullOrWhiteSpace(symbol.ClassFinal)
            || !string.IsNullOrWhiteSpace(symbol.ClassHint)
            || !string.IsNullOrWhiteSpace(symbol.Category)
            || !string.IsNullOrWhiteSpace(symbol.Tag)
            || symbol.Confidence is not null;
    }

    private static bool IsDocumentLikeEdge(DrawingAnalysisEdgeDto edge)
    {
        return !string.IsNullOrWhiteSpace(edge.FromNode)
            || !string.IsNullOrWhiteSpace(edge.ToNode)
            || !string.IsNullOrWhiteSpace(edge.A)
            || !string.IsNullOrWhiteSpace(edge.B)
            || !string.IsNullOrWhiteSpace(edge.Direction)
            || !string.IsNullOrWhiteSpace(edge.LineKind)
            || !string.IsNullOrWhiteSpace(edge.Fluid)
            || edge.Polyline is { Count: > 0 }
            || edge.Confidence is not null;
    }

    private static bool HasNonNullProperty(JsonElement element, params string[] propertyNames)
    {
        foreach (string propertyName in propertyNames)
        {
            JsonElement? value = FindElement(element, propertyName);
            if (value is not null && value.Value.ValueKind != JsonValueKind.Null)
            {
                return true;
            }
        }

        return false;
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static bool IsSuccessWrapperMessage(string? value)
    {
        return string.Equals(value?.Trim(), "OK", StringComparison.OrdinalIgnoreCase);
    }

    private static AnalysisDocument BuildLegacyDocument(IReadOnlyList<AnalysisConnection> connections)
    {
        return new AnalysisDocument
        {
            Connections = connections
        };
    }

    private static AnalysisConfidence? BuildLooseConfidence(JsonElement item)
    {
        JsonElement? conf = FindElement(item, "conf");
        if (conf is { ValueKind: JsonValueKind.Object })
        {
            DrawingAnalysisConfidenceDto? dto = JsonSerializer.Deserialize<DrawingAnalysisConfidenceDto>(
                conf.Value.GetRawText(),
                ApiClient.JsonOptions);

            if (dto is not null)
            {
                return new AnalysisConfidence
                {
                    Detect = dto.Detect,
                    Classification = dto.Classification,
                    Match = dto.Match,
                    Geometry = dto.Geometry
                };
            }
        }

        double? value = FindDouble(item, "conf", "confidence", "score");
        return value.HasValue
            ? new AnalysisConfidence { Detect = value.Value }
            : null;
    }

    private static string BuildConnectionNote(JsonElement item)
    {
        string?[] values =
        [
            FindString(item, "warning"),
            JoinArrayValues(FindElement(item, "warnings")),
            FindString(item, "issue"),
            JoinArrayValues(FindElement(item, "issues"))
        ];

        return string.Join("; ", values.Where(value => !string.IsNullOrWhiteSpace(value)));
    }

    private static string JoinArrayValues(JsonElement? element)
    {
        if (element is not { ValueKind: JsonValueKind.Array })
        {
            return string.Empty;
        }

        return string.Join(
            ", ",
            element.Value.EnumerateArray()
                .Select(item => ToDisplayValue(item))
                .Where(value => !string.IsNullOrWhiteSpace(value)));
    }
}
