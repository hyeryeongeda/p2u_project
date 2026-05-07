using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using frontend.Models;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

internal static class AnalysisDocumentMapper
{
    public static AnalysisDocument Map(DrawingAnalysisDocumentDto dto)
    {
        ArgumentNullException.ThrowIfNull(dto);

        return new AnalysisDocument
        {
            SchemaVersion = dto.SchemaVersion ?? string.Empty,
            Metadata = MapMetadata(dto.Metadata),
            Symbols = dto.Symbols?.Select(MapSymbol).ToArray() ?? Array.Empty<AnalysisSymbol>(),
            Edges = dto.Edges?.Select(MapEdge).ToArray() ?? Array.Empty<AnalysisEdge>(),
            Texts = dto.Texts?.Select(MapText).ToArray() ?? Array.Empty<AnalysisText>(),
            Connections = dto.Connections?.Select(MapConnection).ToArray() ?? Array.Empty<AnalysisConnection>(),
            Warnings = dto.Warnings?.Select(MapWarning).ToArray() ?? Array.Empty<AnalysisWarning>()
        };
    }

    private static AnalysisMetadata MapMetadata(DrawingAnalysisMetadataDto? dto)
    {
        return new AnalysisMetadata
        {
            SourceFile = dto?.SourceFile ?? string.Empty,
            ParseDate = ParseDate(dto?.ParseDate),
            CoordinateSystem = dto?.CoordinateSystem ?? string.Empty,
            DrawingExtents = MapExtents(dto?.DrawingExtents),
            Totals = MapTotals(dto?.Totals)
        };
    }

    private static AnalysisDrawingExtents MapExtents(DrawingAnalysisExtentsDto? dto)
    {
        return new AnalysisDrawingExtents
        {
            X = dto?.X ?? 0d,
            Y = dto?.Y ?? 0d,
            Width = dto?.Width ?? 0d,
            Height = dto?.Height ?? 0d
        };
    }

    private static AnalysisTotals MapTotals(DrawingAnalysisTotalsDto? dto)
    {
        return new AnalysisTotals
        {
            Symbols = dto?.Symbols ?? 0,
            Pipes = dto?.Pipes ?? 0,
            Texts = dto?.Texts ?? 0,
            Connections = dto?.Connections ?? 0,
            OrphanPipes = dto?.OrphanPipes ?? 0
        };
    }

    private static AnalysisSymbol MapSymbol(DrawingAnalysisSymbolDto dto)
    {
        return new AnalysisSymbol
        {
            Id = dto.Id ?? string.Empty,
            Layer = dto.Layer,
            Bbox = MapBoundingBox(dto.Bbox),
            Center = MapPoint(dto.Center),
            ClassImage = dto.ClassImage ?? string.Empty,
            ClassText = dto.ClassText ?? string.Empty,
            ClassFinal = dto.ClassFinal ?? string.Empty,
            ClassEvidence = MapClassEvidence(dto.ClassEvidence),
            Tag = dto.Tag ?? string.Empty,
            TagParsed = MapTagParsed(dto.TagParsed),
            Category = dto.Category ?? string.Empty,
            State = dto.State ?? string.Empty,
            Rotation = dto.Rotation,
            Ports = dto.Ports?.Select(MapPort).ToArray() ?? Array.Empty<AnalysisPort>(),
            Confidence = MapConfidence(dto.Confidence),
            Source = dto.Source ?? string.Empty,
            ClassHint = dto.ClassHint ?? string.Empty
        };
    }

    private static AnalysisEdge MapEdge(DrawingAnalysisEdgeDto dto)
    {
        return new AnalysisEdge
        {
            Id = dto.Id ?? string.Empty,
            FromNode = dto.FromNode ?? string.Empty,
            ToNode = dto.ToNode ?? string.Empty,
            A = dto.A ?? string.Empty,
            B = dto.B ?? string.Empty,
            Direction = dto.Direction ?? string.Empty,
            LineKind = dto.LineKind ?? string.Empty,
            Fluid = dto.Fluid ?? string.Empty,
            Polyline = dto.Polyline?.Select(point => (IReadOnlyList<double>)(point ?? Array.Empty<double>())).ToArray()
                ?? Array.Empty<IReadOnlyList<double>>(),
            ViaComponent = dto.ViaComponent,
            ViaPipeCount = dto.ViaPipeCount,
            Confidence = MapConfidence(dto.Confidence)
        };
    }

    private static AnalysisText MapText(DrawingAnalysisTextDto dto)
    {
        return new AnalysisText
        {
            Id = dto.Id ?? string.Empty,
            Content = FirstNotEmpty(dto.Content, dto.Text) ?? string.Empty,
            Confidence = dto.Confidence,
            Bbox = dto.Bbox is null ? null : MapBoundingBox(dto.Bbox),
            Center = dto.Center is null ? null : MapPoint(dto.Center),
            TagType = dto.TagType ?? string.Empty,
            Source = dto.Source ?? string.Empty,
            MappedTo = dto.MappedTo ?? string.Empty,
            AttribTag = dto.AttribTag ?? string.Empty,
            Layer = dto.Layer ?? string.Empty
        };
    }

    private static AnalysisConnection MapConnection(DrawingAnalysisConnectionDto dto)
    {
        string fromNode = FirstNotEmpty(
            dto.FromNode,
            FindString(
                dto.Extra,
                "fromNode",
                "from_node",
                "source",
                "source_id",
                "sourceId",
                "from",
                "start",
                "start_node",
                "startNode")) ?? string.Empty;

        string toNode = FirstNotEmpty(
            dto.ToNode,
            FindString(
                dto.Extra,
                "toNode",
                "to_node",
                "target",
                "target_id",
                "targetId",
                "to",
                "end",
                "end_node",
                "endNode")) ?? string.Empty;

        string note = FindNote(dto.Extra);

        return new AnalysisConnection
        {
            Id = FirstNotEmpty(dto.Id, FindString(dto.Extra, "id")) ?? string.Empty,
            FromNode = fromNode,
            ToNode = toNode,
            Via = FirstNotEmpty(
                dto.Via,
                FindString(
                    dto.Extra,
                    "type",
                    "label",
                    "relation",
                    "connection_type",
                    "pipe_type")) ?? string.Empty,
            ViaComponent = dto.ViaComponent ?? FindInt(dto.Extra, "via_component", "viaComponent"),
            ViaPipeCount = dto.ViaPipeCount ?? FindInt(dto.Extra, "via_pipe_count", "viaPipeCount"),
            Confidence = MapConfidence(dto.Confidence) ?? MapConfidence(dto.Extra),
            Note = note,
            HasParsingIssue = string.IsNullOrWhiteSpace(fromNode)
                && string.IsNullOrWhiteSpace(toNode)
                && dto.Extra is { Count: > 0 }
        };
    }

    private static AnalysisWarning MapWarning(DrawingAnalysisWarningDto dto)
    {
        return new AnalysisWarning
        {
            Code = dto.Code ?? string.Empty,
            Severity = dto.Severity ?? string.Empty,
            Message = dto.Message ?? string.Empty,
            Source = dto.Source ?? string.Empty,
            TargetId = FirstNotEmpty(dto.TargetId, dto.TargetIdSnake) ?? string.Empty
        };
    }

    private static AnalysisBoundingBox MapBoundingBox(DrawingAnalysisBoundingBoxDto? dto)
    {
        return new AnalysisBoundingBox
        {
            XMin = dto?.XMin ?? 0d,
            YMin = dto?.YMin ?? 0d,
            XMax = dto?.XMax ?? 0d,
            YMax = dto?.YMax ?? 0d,
            Width = dto?.Width ?? 0d,
            Height = dto?.Height ?? 0d
        };
    }

    private static AnalysisPoint MapPoint(DrawingAnalysisPointDto? dto)
    {
        return new AnalysisPoint
        {
            X = dto?.X ?? 0d,
            Y = dto?.Y ?? 0d
        };
    }

    private static AnalysisClassEvidence? MapClassEvidence(DrawingAnalysisClassEvidenceDto? dto)
    {
        if (dto is null)
        {
            return null;
        }

        return new AnalysisClassEvidence
        {
            TextMatch = dto.TextMatch ?? string.Empty,
            PrefixMatch = dto.PrefixMatch,
            Rule = dto.Rule ?? string.Empty,
            DetectConfidence = dto.DetectConfidence,
            ClassConfidence = dto.ClassConfidence,
            MatchConfidence = dto.MatchConfidence
        };
    }

    private static AnalysisTagParsed? MapTagParsed(DrawingAnalysisTagParsedDto? dto)
    {
        if (dto is null)
        {
            return null;
        }

        return new AnalysisTagParsed
        {
            Prefix = dto.Prefix ?? string.Empty,
            Number = dto.Number ?? string.Empty,
            Suffix = dto.Suffix
        };
    }

    private static AnalysisPort MapPort(DrawingAnalysisPortDto dto)
    {
        return new AnalysisPort
        {
            Id = dto.Id ?? string.Empty,
            Side = dto.Side ?? string.Empty,
            Position = dto.Position ?? Array.Empty<double>()
        };
    }

    private static AnalysisConfidence? MapConfidence(DrawingAnalysisConfidenceDto? dto)
    {
        if (dto is null)
        {
            return null;
        }

        return new AnalysisConfidence
        {
            Detect = dto.Detect,
            Classification = dto.Classification,
            Match = dto.Match,
            Geometry = dto.Geometry
        };
    }

    private static AnalysisConfidence? MapConfidence(Dictionary<string, JsonElement>? extra)
    {
        if (extra is null)
        {
            return null;
        }

        double? value = FindDouble(extra, "confidence", "score");
        return value.HasValue
            ? new AnalysisConfidence { Detect = value.Value }
            : null;
    }

    private static DateTimeOffset? ParseDate(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        return DateTimeOffset.TryParse(
            value,
            CultureInfo.InvariantCulture,
            DateTimeStyles.RoundtripKind,
            out DateTimeOffset parsed)
            ? parsed
            : null;
    }

    private static string? FirstNotEmpty(params string?[] values)
    {
        return values.FirstOrDefault(value => !string.IsNullOrWhiteSpace(value));
    }

    private static string? FindString(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
        return ToDisplayValue(value);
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

    private static double? FindDouble(Dictionary<string, JsonElement>? extra, params string[] names)
    {
        JsonElement? value = FindElement(extra, names);
        if (value is null)
        {
            return null;
        }

        if (value.Value.ValueKind == JsonValueKind.Number && value.Value.TryGetDouble(out double number))
        {
            return number > 1d ? number / 100d : number;
        }

        if (value.Value.ValueKind == JsonValueKind.String
            && double.TryParse(value.Value.GetString(), NumberStyles.Float, CultureInfo.InvariantCulture, out number))
        {
            return number > 1d ? number / 100d : number;
        }

        return null;
    }

    private static string FindNote(Dictionary<string, JsonElement>? extra)
    {
        if (extra is null)
        {
            return string.Empty;
        }

        string?[] values =
        [
            ToDisplayValue(FindElement(extra, "warning")),
            JoinArrayValues(FindElement(extra, "warnings")),
            ToDisplayValue(FindElement(extra, "issue")),
            JoinArrayValues(FindElement(extra, "issues"))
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
            _ => null
        };
    }
}
