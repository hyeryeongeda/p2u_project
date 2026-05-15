using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Threading;
using System.Threading.Tasks;
using frontend.Services.Api;

namespace frontend.Services.Analysis;

/// <summary>
/// 서버 API(/api/v1/engines)에서 사용 가능한 분석 엔진 목록을 조회한다.
/// 조회 실패 시 예외를 throw — 호출부(UploadViewModel)가 폴백 목록으로 대체한다.
/// </summary>
public sealed class ApiAnalysisEngineCatalog : IAnalysisEngineCatalog
{
    private const string EnginesPath = "/api/v1/engines";

    private readonly ApiClient _apiClient;

    public ApiAnalysisEngineCatalog(ApiClient apiClient)
    {
        _apiClient = apiClient ?? throw new ArgumentNullException(nameof(apiClient));
    }

    public async Task<IReadOnlyList<AnalysisEngineDescriptor>> GetAnalysisEnginesAsync(
        CancellationToken cancellationToken = default)
    {
        EngineListResponseDto response =
            await _apiClient.GetAsync<EngineListResponseDto>(EnginesPath, cancellationToken);

        return response.ReadEngines()
            .Select(Map)
            .ToArray();
    }

    private static AnalysisEngineDescriptor Map(EngineItemDto dto)
    {
        string engineKey = (dto.Key ?? dto.Name ?? dto.EngineKey ?? string.Empty).Trim();

        IReadOnlyList<string> supportedInputs = dto.SupportedInputs
            ?? dto.SupportedFormats
            ?? Array.Empty<string>();

        return new AnalysisEngineDescriptor(
            EngineKey: engineKey,
            SupportedInputs: supportedInputs,
            IsDefault: dto.IsDefault ?? false,
            IsAvailable: dto.IsAvailable ?? dto.Available ?? true,
            UnavailableReason: dto.UnavailableReason ?? dto.Reason,
            IsFallback: false);
    }

    // ───────────────────────── DTOs ─────────────────────────

    private sealed class EngineListResponseDto
    {
        [JsonPropertyName("items")]
        public IReadOnlyList<EngineItemDto>? Items { get; init; }

        [JsonPropertyName("data")]
        public JsonElement? Data { get; init; }

        [JsonExtensionData]
        public Dictionary<string, JsonElement>? Extra { get; init; }

        public IReadOnlyList<EngineItemDto> ReadEngines()
        {
            if (Items is { Count: > 0 })
            {
                return Items;
            }

            // data 키 하위 배열 탐색
            JsonElement? payload = Data ?? FindExtraData();
            if (payload is { ValueKind: JsonValueKind.Array })
            {
                return Deserialize(payload.Value);
            }

            if (payload is { ValueKind: JsonValueKind.Object })
            {
                JsonElement? nested = FindNested(payload.Value, "items", "engines", "data");
                if (nested is { ValueKind: JsonValueKind.Array })
                {
                    return Deserialize(nested.Value);
                }
            }

            return Array.Empty<EngineItemDto>();
        }

        private JsonElement? FindExtraData()
        {
            if (Extra is null) return null;
            foreach ((string key, JsonElement value) in Extra)
            {
                if (string.Equals(key, "data", StringComparison.OrdinalIgnoreCase))
                    return value;
            }
            return null;
        }

        private static JsonElement? FindNested(JsonElement obj, params string[] names)
        {
            foreach (string name in names)
            {
                foreach (JsonProperty prop in obj.EnumerateObject())
                {
                    if (string.Equals(prop.Name, name, StringComparison.OrdinalIgnoreCase))
                        return prop.Value;
                }
            }
            return null;
        }

        private static IReadOnlyList<EngineItemDto> Deserialize(JsonElement array)
        {
            return array.EnumerateArray()
                .Where(e => e.ValueKind == JsonValueKind.Object)
                .Select(e => JsonSerializer.Deserialize<EngineItemDto>(e.GetRawText(), ApiClient.JsonOptions))
                .Where(e => e is not null)
                .Select(e => e!)
                .ToArray();
        }
    }

    private sealed class EngineItemDto
    {
        [JsonPropertyName("key")]
        public string? Key { get; init; }

        [JsonPropertyName("engine_key")]
        public string? EngineKey { get; init; }

        [JsonPropertyName("name")]
        public string? Name { get; init; }

        [JsonPropertyName("supported_inputs")]
        public IReadOnlyList<string>? SupportedInputs { get; init; }

        [JsonPropertyName("supported_formats")]
        public IReadOnlyList<string>? SupportedFormats { get; init; }

        [JsonPropertyName("is_default")]
        public bool? IsDefault { get; init; }

        [JsonPropertyName("is_available")]
        public bool? IsAvailable { get; init; }

        [JsonPropertyName("available")]
        public bool? Available { get; init; }

        [JsonPropertyName("unavailable_reason")]
        public string? UnavailableReason { get; init; }

        [JsonPropertyName("reason")]
        public string? Reason { get; init; }
    }
}
