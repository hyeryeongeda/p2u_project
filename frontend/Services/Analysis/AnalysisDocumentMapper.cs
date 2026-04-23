using System;
using System.Globalization;
using System.Linq;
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
        return new AnalysisConnection
        {
            Id = dto.Id ?? string.Empty,
            FromNode = dto.FromNode ?? string.Empty,
            ToNode = dto.ToNode ?? string.Empty,
            Via = dto.Via ?? string.Empty,
            ViaComponent = dto.ViaComponent,
            ViaPipeCount = dto.ViaPipeCount,
            Confidence = MapConfidence(dto.Confidence)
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
}
