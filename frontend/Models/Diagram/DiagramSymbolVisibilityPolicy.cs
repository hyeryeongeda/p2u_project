using System.Collections.Generic;
using System.Linq;

namespace frontend.Models.Diagram;

internal static class DiagramSymbolVisibilityPolicy
{
    public static bool ShouldRender(DiagramNode node)
    {
        return node.IsVisible
            && !IsOtherSymbol(node.Type, node.TemplateKey, node.SymbolAssetKey, node.Label)
            && !IsTextOnlySymbol(node);
    }

    public static bool IsOtherSymbol(IEnumerable<string?> candidates)
    {
        return candidates.Any(IsOtherSymbol);
    }

    public static bool IsOtherSymbol(params string?[] candidates)
    {
        return candidates.Any(IsOtherSymbol);
    }

    public static bool IsOtherSymbolAliasKey(string normalizedAliasKey)
    {
        return normalizedAliasKey is "other" or "othersymbol" or "symbolother";
    }

    public static bool IsTextOnlySymbol(DiagramNode node)
    {
        return IsTextOnlyAlias(
            node.Type,
            node.TemplateKey,
            node.SymbolAssetKey,
            node.Value,
            node.State);
    }

    public static bool IsTextOnlyAlias(params string?[] candidates)
    {
        return candidates.Any(IsTextOnlyAlias);
    }

    private static bool IsOtherSymbol(string? value)
    {
        string key = DiagramSymbolAliasMapper.NormalizeAliasKey(value);
        return IsOtherSymbolAliasKey(key);
    }

    private static bool IsTextOnlyAlias(string? value)
    {
        string key = DiagramSymbolAliasMapper.NormalizeAliasKey(value);
        return key is "text"
            or "ocr"
            or "ocrtext"
            or "symbol"
            or "generic"
            or "unknown"
            or "label"
            or "labeltext"
            or "annotation"
            or "note"
            or "textbox"
            or "textblock"
            or "textsymbol"
            or "danglingtext"
            or "danglingtextsymbol"
            or "pressuretransmitter"
            or "pressuretransmitternoalarm";
    }
}
