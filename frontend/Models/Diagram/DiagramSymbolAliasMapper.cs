using System;
using System.Collections.Generic;
using System.Linq;

namespace frontend.Models.Diagram;

internal static class DiagramSymbolAliasMapper
{
    public static bool TryResolve(IEnumerable<string?> candidates, out DiagramSymbolAliasResolution resolution)
    {
        foreach (string? candidate in candidates)
        {
            if (TryResolve(candidate, out resolution))
            {
                return true;
            }
        }

        resolution = default;
        return false;
    }

    public static bool TryResolve(string? value, out DiagramSymbolAliasResolution resolution)
    {
        string key = NormalizeAliasKey(value);
        if (string.IsNullOrWhiteSpace(key))
        {
            resolution = default;
            return false;
        }

        if (DiagramSymbolVisibilityPolicy.IsOtherSymbolAliasKey(key))
        {
            resolution = new DiagramSymbolAliasResolution("other", "other", string.Empty);
            return true;
        }

        if (key is "tank" or "tankheater")
        {
            resolution = new DiagramSymbolAliasResolution("tank", "tank", "tank");
            return true;
        }

        if (key is "heater")
        {
            resolution = new DiagramSymbolAliasResolution("heater", "heater", "Heaters/Heater_h_gray.png");
            return true;
        }

        if (key is "bellowspump")
        {
            resolution = new DiagramSymbolAliasResolution("pump", "pump", "pump");
            return true;
        }

        if (key is "normalopenairvalve" or "noairvalve" or "openairvalve")
        {
            resolution = new DiagramSymbolAliasResolution("normal-open-air-valve", "valve", "valve");
            return true;
        }

        if (key is "normalcloseairvalve" or "ncairvalve" or "closeairvalve")
        {
            resolution = new DiagramSymbolAliasResolution("normal-close-air-valve", "valve", "valve");
            return true;
        }

        if (key is "4wayvalve" or "valve4way" or "fourwayvalve")
        {
            resolution = new DiagramSymbolAliasResolution("4way_value", "valve", "Valves/Valve_4way.png");
            return true;
        }

        if (key is "3wayvalve" or "valve3way" or "threewayvalve")
        {
            resolution = new DiagramSymbolAliasResolution("3way_value", "valve", "Valves/Valve_3way.png");
            return true;
        }

        if (key is "chemicalfilter" or "filter")
        {
            resolution = new DiagramSymbolAliasResolution("chemical-filter", "filter", "Filters/Filter.png");
            return true;
        }

        if (key is "bubblecutter")
        {
            resolution = new DiagramSymbolAliasResolution("bubble-cutter", "mixer", "Mixers/BubbleCutter_h_gray.png");
            return true;
        }

        if (key is "concentrator" or "concentrationinstrument" or "concentrationgauge")
        {
            resolution = new DiagramSymbolAliasResolution("concentrator", "instrument", "Sensors/ConcentrationInstrument.png");
            return true;
        }

        if (IsPressureAlias(key))
        {
            resolution = new DiagramSymbolAliasResolution("pressure-transmitter", "instrument", "Sensors/Pressure.png");
            return true;
        }

        if (IsLevelSensorAlias(key))
        {
            resolution = new DiagramSymbolAliasResolution("level-sensor", "instrument", "Sensors/CommonSensor.png");
            return true;
        }

        if (IsValveAlias(key))
        {
            resolution = new DiagramSymbolAliasResolution("valve", "valve", "valve");
            return true;
        }

        if (IsEquipmentAlias(key))
        {
            resolution = new DiagramSymbolAliasResolution("equipment", "equipment", "Units/ExternalUnit.png");
            return true;
        }

        resolution = default;
        return false;
    }

    public static string NormalizeAliasKey(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        string text = value.Trim().ToLowerInvariant();
        text = text.Replace("value", "valve", StringComparison.Ordinal);
        text = text.Replace("vaccum", "vacuum", StringComparison.Ordinal);
        text = text.Replace("[similar]", string.Empty, StringComparison.Ordinal);
        text = text.Replace("(similar)", string.Empty, StringComparison.Ordinal);
        text = text.Replace("similar", string.Empty, StringComparison.Ordinal);

        return new string(text
            .Where(char.IsLetterOrDigit)
            .ToArray());
    }

    private static bool IsPressureAlias(string key)
    {
        return key is "pt"
            or "pressuretransmitter"
            or "pressuretransmitternoalarm"
            || key.StartsWith("pt", StringComparison.Ordinal)
            || key.Contains("pressure", StringComparison.Ordinal);
    }

    private static bool IsLevelSensorAlias(string key)
    {
        return key is "levelsensor"
            || key.StartsWith("levelsensor", StringComparison.Ordinal);
    }

    private static bool IsValveAlias(string key)
    {
        return key.Contains("valve", StringComparison.Ordinal)
            // P&ID valve prefixes are accepted only as exact aliases, not substrings.
            || key is "acv" or "fcv" or "tov" or "bv" or "xv" or "av" or "mv" or "cv" or "fv" or "lv" or "sv" or "hv";
    }

    private static bool IsEquipmentAlias(string key)
    {
        return key is "diwgun"
            or "diwgun2"
            or "orifice"
            or "damperair"
            or "leakdetector"
            or "supplysystem"
            or "vacuumgenerator";
    }
}

internal readonly record struct DiagramSymbolAliasResolution(
    string NodeType,
    string TemplateKey,
    string SymbolAssetKey);
