using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;
using frontend.Services.Api;

namespace frontend.Services.Analysis;

internal static class MockAnalysisSceneLoader
{
    private const string MockSceneEnvironmentVariable = "PID_MOCK_SCENE";
    private const string DefaultMockSceneFileName = "Dashboard/asset-fallback-scene.json";

    public static AnalysisResult Load(DrawingFile drawingFile, string? requestedSceneName = null)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);

        string sceneFilePath = ResolveSceneFilePath(requestedSceneName);
        string sceneFileName = Path.GetFileName(sceneFilePath);
        string drawingId = Path.GetFileNameWithoutExtension(drawingFile.FileName);
        string json = File.ReadAllText(sceneFilePath);

        using JsonDocument document = JsonDocument.Parse(json);

        AnalysisResult result = DiagramSceneMapper.LooksLikeDiagramScene(document.RootElement)
            ? LoadSceneOnlyResult(drawingId, document.RootElement)
            : LoadDrawingResult(drawingId, sceneFileName, document.RootElement, json);

        return AppendMockSource(result, sceneFileName);
    }

    private static AnalysisResult LoadDrawingResult(string drawingId, string sceneFileName, JsonElement root, string json)
    {
        if (DrawingApiResultMapper.LooksLikeAnalysisDocument(root))
        {
            DrawingAnalysisDocumentDto payload = JsonSerializer.Deserialize<DrawingAnalysisDocumentDto>(json, ApiClient.JsonOptions)
                ?? throw new InvalidOperationException("Failed to deserialize the mock JSON as DrawingAnalysisDocumentDto.");

            RenderDiagnosticsLogger.LogMockDocumentDto($"{sceneFileName}:{drawingId}", payload);
        }

        return DrawingApiResultMapper.ToAnalysisResult(drawingId, json);
    }

    private static AnalysisResult LoadSceneOnlyResult(string drawingId, JsonElement root)
    {
        DiagramScene scene = DiagramSceneMapper.TryMapLegacy(root)
            ?? throw new InvalidOperationException("Failed to map the mock JSON through the scene-only adapter.");

        IReadOnlyList<AnalysisElement> symbols = scene.Nodes
            .Where(IsSymbolNode)
            .Select(MapNodeElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> equipment = scene.Nodes
            .Where(node => !IsSymbolNode(node))
            .Select(MapNodeElement)
            .ToArray();

        IReadOnlyList<AnalysisElement> pipes = scene.Edges
            .Select(MapEdgeElement)
            .ToArray();

        IReadOnlyList<string> extractedObjects = scene.Nodes
            .Select(DescribeNode)
            .Concat(scene.Panels.Select(panel => $"Panel {panel.Title}"))
            .ToArray();

        IReadOnlyList<string> connections = scene.Edges
            .Select(edge => $"{edge.From} -> {edge.To}")
            .ToArray();

        return new AnalysisResult
        {
            DrawingId = drawingId,
            Document = null,
            Summary = $"{drawingId}: the mock pipeline loaded a DiagramScene JSON file, mapped it through DiagramSceneMapper, and sent it to the existing ResultReviewView/DiagramCanvasView renderer path.",
            Confidence = 0.94d,
            DiagramScene = scene,
            Symbols = symbols,
            Pipes = pipes,
            Equipment = equipment,
            ExtractedObjects = extractedObjects,
            Connections = connections,
            ReviewIssues = BuildSceneOnlyIssues(scene),
            GeneratedDrawingSummary = $"Scene-only mock JSON produced {scene.Nodes.Count} nodes, {scene.Edges.Count} edges, {scene.Panels.Count} panels, and {scene.Annotations.Count} annotations on the live renderer path.",
            ReflectedElements =
            [
                $"nodes: {scene.Nodes.Count}",
                $"edges: {scene.Edges.Count}",
                $"panels: {scene.Panels.Count}",
                $"annotations: {scene.Annotations.Count}"
            ],
            VisualizationHint = "Explicit symbolAssetKey nodes should render packaged assets. Nodes without symbolAssetKey should fall back to templateKey/type resolution."
        };
    }

    private static IReadOnlyList<ReviewIssue> BuildSceneOnlyIssues(DiagramScene scene)
    {
        int explicitAssetCount = scene.Nodes.Count(node => !string.IsNullOrWhiteSpace(node.SymbolAssetKey));
        int fallbackCount = scene.Nodes.Count(node => string.IsNullOrWhiteSpace(node.SymbolAssetKey));

        return
        [
            new ReviewIssue
            {
                Id = "MOCK-001",
                Title = "Explicit asset nodes should resolve packaged symbol images",
                Severity = "Medium",
                Description = $"{explicitAssetCount} node(s) carry symbolAssetKey values and should render directly from Assets/DiagramSymbols."
            },
            new ReviewIssue
            {
                Id = "MOCK-002",
                Title = "Fallback nodes should resolve from templateKey/type",
                Severity = "Medium",
                Description = $"{fallbackCount} node(s) intentionally omit symbolAssetKey so the existing fallback asset resolver stays under test."
            },
            new ReviewIssue
            {
                Id = "MOCK-003",
                Title = "Panel, edge, and annotation layers must remain on the current renderer path",
                Severity = "Low",
                Description = "The mock scene keeps panels, pipe edges, and annotations in the same rendering flow used by the result screen."
            }
        ];
    }

    private static AnalysisElement MapNodeElement(DiagramNode node)
    {
        return new AnalysisElement
        {
            Id = node.Id,
            Name = string.IsNullOrWhiteSpace(node.Label) ? node.Id : node.Label,
            Type = string.IsNullOrWhiteSpace(node.Type) ? node.TemplateKey : node.Type,
            Confidence = 0.95d,
            Position = FormattableString.Invariant($"x={node.X:0}, y={node.Y:0}")
        };
    }

    private static AnalysisElement MapEdgeElement(DiagramEdge edge)
    {
        return new AnalysisElement
        {
            Id = edge.Id,
            Name = $"{edge.From} -> {edge.To}",
            Type = "edge",
            Confidence = 0.93d,
            Position = $"{edge.Segments.Count} segment(s)"
        };
    }

    private static string DescribeNode(DiagramNode node)
    {
        string name = string.IsNullOrWhiteSpace(node.Label) ? node.Id : node.Label;
        string type = string.IsNullOrWhiteSpace(node.Type) ? node.TemplateKey : node.Type;
        string assetMode = string.IsNullOrWhiteSpace(node.SymbolAssetKey) ? "fallback asset" : "explicit asset";
        return $"{name} ({type}, {assetMode})";
    }

    private static bool IsSymbolNode(DiagramNode node)
    {
        string value = $"{node.TemplateKey} {node.Type}".ToLowerInvariant();
        return value.Contains("valve", StringComparison.Ordinal);
    }

    private static AnalysisResult AppendMockSource(AnalysisResult result, string sceneFileName)
    {
        return new AnalysisResult
        {
            DrawingId = result.DrawingId,
            Document = result.Document,
            Summary = string.IsNullOrWhiteSpace(result.Summary)
                ? $"Mock scene '{sceneFileName}' loaded successfully."
                : result.Summary,
            ExtractedObjects = result.ExtractedObjects,
            Connections = result.Connections,
            Symbols = result.Symbols,
            Pipes = result.Pipes,
            Equipment = result.Equipment,
            ReviewIssues = result.ReviewIssues,
            Confidence = result.Confidence,
            DiagramScene = result.DiagramScene,
            GeneratedDrawingSummary = AppendSentence(
                result.GeneratedDrawingSummary,
                $"Mock source: {sceneFileName}."),
            ReflectedElements = AppendReflectedElement(result.ReflectedElements, $"mock source: {sceneFileName}"),
            VisualizationHint = AppendSentence(
                result.VisualizationHint,
                $"Set {MockSceneEnvironmentVariable} to another file name in Assets/MockScenes to switch mock samples without changing renderer code.")
        };
    }

    private static IReadOnlyList<string> AppendReflectedElement(IReadOnlyList<string> values, string item)
    {
        List<string> result = values.ToList();

        if (!result.Contains(item, StringComparer.OrdinalIgnoreCase))
        {
            result.Add(item);
        }

        return result;
    }

    private static string AppendSentence(string current, string addition)
    {
        if (string.IsNullOrWhiteSpace(current))
        {
            return addition;
        }

        return $"{current} {addition}";
    }

    private static string ResolveSceneFilePath(string? requestedSceneName)
    {
        string sceneDirectory = Path.Combine(AppContext.BaseDirectory, "Assets", "MockScenes");

        if (!Directory.Exists(sceneDirectory))
        {
            throw new DirectoryNotFoundException(
                $"Mock scene directory was not found at '{sceneDirectory}'. Build the WPF project so Assets/MockScenes is copied to the output folder.");
        }

        string selection = FirstNotEmpty(
                Environment.GetEnvironmentVariable(MockSceneEnvironmentVariable),
                requestedSceneName,
                DefaultMockSceneFileName)
            ?? DefaultMockSceneFileName;

        string[] sceneFiles = Directory.GetFiles(sceneDirectory, "*.json", SearchOption.AllDirectories);

        string? matchedFile = ResolveMatchedSceneFile(sceneDirectory, sceneFiles, selection);
        if (matchedFile is not null)
        {
            return matchedFile;
        }

        string availableFiles = string.Join(", ", sceneFiles
            .Select(file => ToSceneRelativePath(sceneDirectory, file))
            .OrderBy(name => name, StringComparer.OrdinalIgnoreCase));

        throw new FileNotFoundException(
            $"Mock scene '{selection}' was not found in '{sceneDirectory}'. Available files: {availableFiles}");
    }

    private static string? ResolveMatchedSceneFile(string sceneDirectory, IReadOnlyList<string> sceneFiles, string selection)
    {
        string normalizedSelection = NormalizeSceneSelection(selection);
        string normalizedSelectionWithExtension = EnsureJsonExtension(normalizedSelection);

        string? relativeMatch = sceneFiles.FirstOrDefault(file =>
            string.Equals(
                ToSceneRelativePath(sceneDirectory, file),
                normalizedSelectionWithExtension,
                StringComparison.OrdinalIgnoreCase));

        if (relativeMatch is not null)
        {
            return relativeMatch;
        }

        List<string> fileNameMatches = sceneFiles
            .Where(file => MatchesSceneFileName(file, normalizedSelection))
            .ToList();

        if (fileNameMatches.Count <= 1)
        {
            return fileNameMatches.FirstOrDefault();
        }

        string matches = string.Join(", ", fileNameMatches
            .Select(file => ToSceneRelativePath(sceneDirectory, file))
            .OrderBy(name => name, StringComparer.OrdinalIgnoreCase));

        throw new InvalidOperationException(
            $"Mock scene '{selection}' matched multiple files. Use a relative path such as Dashboard/name or Fixtures/name. Matches: {matches}");
    }

    private static bool MatchesSceneFileName(string path, string selection)
    {
        string fileName = Path.GetFileName(path);
        string baseName = Path.GetFileNameWithoutExtension(path);

        return string.Equals(fileName, selection, StringComparison.OrdinalIgnoreCase)
            || string.Equals(baseName, selection, StringComparison.OrdinalIgnoreCase);
    }

    private static string ToSceneRelativePath(string sceneDirectory, string path)
    {
        return NormalizeSceneSelection(Path.GetRelativePath(sceneDirectory, path));
    }

    private static string NormalizeSceneSelection(string selection)
    {
        return selection
            .Trim()
            .Replace('\\', '/')
            .TrimStart('/');
    }

    private static string EnsureJsonExtension(string selection)
    {
        return Path.HasExtension(selection)
            ? selection
            : $"{selection}.json";
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }
}
