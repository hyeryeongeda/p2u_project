using System;
using System.Globalization;

namespace frontend.Models;

public class AnalysisElement
{
    public string Id { get; init; } = string.Empty;

    public string Name { get; init; } = string.Empty;

    public string Type { get; init; } = string.Empty;

    public double? Confidence { get; init; }

    public string Position { get; init; } = string.Empty;

    public string DisplayName => string.IsNullOrWhiteSpace(Type)
        ? Name
        : $"{Name} ({Type})";

    public string ConfidenceLabel => Confidence.HasValue
        ? Confidence.Value.ToString("P0", CultureInfo.InvariantCulture)
        : "-";

    public override string ToString()
    {
        string displayName = string.IsNullOrWhiteSpace(DisplayName) ? Id : DisplayName;

        if (string.IsNullOrWhiteSpace(Position) && !Confidence.HasValue)
        {
            return displayName;
        }

        string confidence = Confidence.HasValue
            ? $"confidence {Confidence.Value.ToString("P0", CultureInfo.InvariantCulture)}"
            : "confidence -";

        return string.IsNullOrWhiteSpace(Position)
            ? $"{displayName} ({confidence})"
            : $"{displayName} ({confidence}, position {Position})";
    }
}
